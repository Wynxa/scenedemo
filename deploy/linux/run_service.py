"""Gunicorn launcher; one worker keeps model instances and task queues consistent."""
import os
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]

def main():
    if sys.platform!='linux':raise SystemExit('This launcher requires Linux; use existing run.py for Windows.')
    from dotenv import load_dotenv
    load_dotenv(ROOT/'backend/.env',override=False)
    os.environ.setdefault('HF_HUB_OFFLINE','1')
    os.environ.setdefault('TRANSFORMERS_OFFLINE','1')
    role=sys.argv[1]
    if role=='backend':
        wd=ROOT/'backend';bind='127.0.0.1:5000';app='wsgi:app';threads='8'
    elif role=='ner':
        wd=ROOT/'backend/algorithms/rule_extraction_service';bind='127.0.0.1:5100';app='app.api:app';threads='2'
    else:raise SystemExit('Role must be backend or ner')
    os.chdir(wd)
    args=[sys.executable,'-m','gunicorn','--workers','1','--worker-class','gthread','--threads',threads,
          '--bind',bind,'--timeout','900','--graceful-timeout','30','--access-logfile','-',
          '--error-logfile','-','--capture-output','--chdir',str(wd)]
    if role=='ner':args+=['--config',str(ROOT/'deploy/linux/ner_gunicorn.py')]
    os.execv(sys.executable,args+[app])

if __name__=='__main__':main()
