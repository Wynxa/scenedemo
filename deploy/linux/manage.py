"""Start/stop/status for the single-host Linux deployment (no sudo needed)."""
import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parents[2]
VAR=ROOT/'var'

def owned(pid):
    try:
        command=Path(f'/proc/{pid}/cmdline').read_bytes()
        if str(ROOT).encode() in command:return True
        # setproctitle may replace Gunicorn's command line with the WSGI app name.
        cwd=Path(f'/proc/{pid}/cwd').resolve()
        return b'gunicorn' in command and cwd in {ROOT/'backend',ROOT/'backend/algorithms/rule_extraction_service'}
    except (OSError,ValueError):return False

def pidfile(role):return VAR/(role+'.pid')

def read_pid(role):
    try:return int(pidfile(role).read_text().strip())
    except (OSError,ValueError):return 0

def spawn(role,cmd):
    if owned(read_pid(role)):
        print(role,'already running');return
    with (VAR/(role+'.log')).open('ab') as log:
        proc=subprocess.Popen(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
    pidfile(role).write_text(str(proc.pid))
    print(role,'started, pid',proc.pid,flush=True)

def wait_http(url,role,timeout=90):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if not owned(read_pid(role)):raise RuntimeError(f'{role} exited; inspect var/{role}.log')
        try:
            with urlopen(url,timeout=3) as response:
                if response.status==200:return
        except OSError:pass
        time.sleep(1)
    raise TimeoutError(f'{role} has not opened {url}; inspect its log')

def nginx_config():
    host=os.environ.get('FRONTEND_HOST','0.0.0.0')
    port=int(os.environ.get('FRONTEND_PORT','8080'))
    if host not in {'0.0.0.0','127.0.0.1'}:raise ValueError('FRONTEND_HOST must be 0.0.0.0 or 127.0.0.1')
    if not 1024<=port<=65535:raise ValueError('Use an unprivileged frontend port 1024-65535')
    # Nginx inherits the current account, allowing deployment under a home directory.
    def quote(path):return '"'+str(path).replace('\\','/').replace('"','\\"')+'"'
    for n in ['client_temp','proxy_temp']:(VAR/n).mkdir(exist_ok=True)
    common='''proxy_http_version 1.1;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_read_timeout 900s; proxy_send_timeout 900s;'''
    config=f'''worker_processes 1;
pid {quote(VAR/'nginx.pid')};
error_log {quote(VAR/'nginx.error.log')};
events {{ worker_connections 1024; }}
http {{
    include /etc/nginx/mime.types;
    default_type application/octet-stream;
    access_log {quote(VAR/'nginx.access.log')};
    client_body_temp_path {quote(VAR/'client_temp')};
    proxy_temp_path {quote(VAR/'proxy_temp')};
    map $http_upgrade $connection_upgrade {{ default upgrade; '' close; }}
    server {{
        listen {host}:{port};
        client_max_body_size 200m;
        charset utf-8;
        root {quote(ROOT/'frontend/dist')};
        index index.html;
        location / {{ try_files $uri $uri/ /index.html; }}
        location /api/ {{ proxy_pass http://127.0.0.1:5000; {common} }}
        location /uploads/ {{ proxy_pass http://127.0.0.1:5000; {common} }}
        location /socket.io/ {{ proxy_pass http://127.0.0.1:5000; {common}
            proxy_buffering off;
            proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection $connection_upgrade; }}
        location /ws/ {{ proxy_pass http://127.0.0.1:5000; {common}
            proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection $connection_upgrade; }}
    }}
}}
'''
    path=VAR/'nginx.conf';path.write_text(config,encoding='utf-8');return path,port

def stop():
    stopped=[]
    for role in ['nginx','backend','ner']:
        pid=read_pid(role)
        if owned(pid):
            os.kill(pid,signal.SIGQUIT if role=='nginx' else signal.SIGTERM)
            stopped.append((role,pid))
            print('Stopping',role,pid)
        elif pid:print(role,'PID stale/unrelated; no signal sent')
    deadline=time.monotonic()+35
    while any(owned(pid) for _,pid in stopped) and time.monotonic()<deadline:
        time.sleep(.2)
    for role,pid in stopped:
        if owned(pid):
            print(role,'is still shutting down; inspect its log before restarting')
        else:
            pidfile(role).unlink(missing_ok=True)

def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=['start','stop','status']);args=p.parse_args()
    if sys.platform!='linux':raise SystemExit('manage.py requires Linux')
    from dotenv import load_dotenv
    load_dotenv(ROOT/'backend/.env',override=False)
    VAR.mkdir(exist_ok=True)
    if args.action=='stop':stop();return
    if args.action=='status':
        for role in ['ner','backend','nginx']:
            pid=read_pid(role);print(role,'running' if owned(pid) else 'stopped',pid)
        return
    if not (ROOT/'backend/.env').exists():raise SystemExit('Run deploy/linux/configure.py first')
    nginx=shutil.which('nginx') or ('/usr/sbin/nginx' if Path('/usr/sbin/nginx').exists() else None)
    if nginx is None:raise SystemExit('Install nginx: sudo apt install nginx')
    if not (ROOT/'frontend/dist/index.html').is_file():raise SystemExit('frontend/dist is missing')
    config,port=nginx_config()
    subprocess.run([nginx,'-t','-c',str(config),'-p',str(ROOT)],check=True)
    for role in ['ner','backend']:
        spawn(role,[sys.executable,str(ROOT/'deploy/linux/run_service.py'),role])
        wait_http('http://127.0.0.1:'+('5100/health' if role=='ner' else '5000/api/health'),role)
    spawn('nginx',[nginx,'-c',str(config),'-p',str(ROOT),'-g','daemon off;'])
    wait_http(f'http://127.0.0.1:{port}/','nginx')
    print(f'Open http://localhost:{port}/ (or the server IP).')
    print('NER preloads in background; curl http://127.0.0.1:5100/health until model_loaded is true.')

if __name__=='__main__':main()
