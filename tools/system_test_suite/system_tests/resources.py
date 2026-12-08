from __future__ import annotations
import csv
import io
import shutil
import subprocess
import threading
import time
from pathlib import Path
import psutil
from .common import Journal, now

def gpu_info(index=0):
    exe=shutil.which('nvidia-smi')
    if not exe:return {'available':False,'error':'nvidia-smi not found'}
    try:
        p=subprocess.run([exe,f'--id={index}','--query-gpu=name,uuid,memory.total,driver_version','--format=csv,noheader,nounits'],
            capture_output=True,text=True,timeout=8,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        rows=list(csv.reader(io.StringIO(p.stdout)))
        if len(rows)!=1:raise ValueError('Expected exactly one selected GPU')
        name,uuid,total,driver=[x.strip() for x in rows[0]]
        return {'available':True,'index':index,'name':name,'uuid':uuid,'total_memory_mib':float(total),'driver':driver,'sampling_host':psutil.Process().name()}
    except (OSError,ValueError,subprocess.SubprocessError) as exc:return {'available':False,'error':str(exc)}

def discover_workers(project,role):
    if not project:return []
    project=Path(project).resolve()
    expected=project/('backend' if role=='backend' else 'backend/algorithms/rule_extraction_service')
    found=[]
    for process in psutil.process_iter(['pid','cwd','cmdline']):
        try:
            if not process.info['cwd'] or Path(process.info['cwd']).resolve()!=expected:continue
            cmd=' '.join(process.info['cmdline'] or [])
            if 'gunicorn' in cmd and 'master' not in cmd:found.append(process.pid)
        except (psutil.Error,OSError):pass
    # A Gunicorn master and its one worker can share cwd; keep leaves only.
    result=[]
    for pid in found:
        try:
            if not set(c.pid for c in psutil.Process(pid).children()) & set(found):result.append(pid)
        except psutil.Error:pass
    return sorted(set(result))

class ResourceSampler:
    def __init__(self,path,backend_pids=None,ner_pids=None,gpu_index=0,interval=1):
        self.journal=Journal(path);self.backend_pids=backend_pids or [];self.ner_pids=ner_pids or []
        self.gpu_index=gpu_index;self.interval=interval;self.stop_event=threading.Event();self.samples=[]
        self.processes={}
        for pid in set(self.backend_pids+self.ner_pids):
            try:
                p=psutil.Process(pid);p.cpu_percent();self.processes[pid]=p
            except psutil.Error:pass
        self.start_time=None;self.thread=None;self.errors=[]
    def __enter__(self):
        self.start_time=time.perf_counter();self.thread=threading.Thread(target=self.loop,daemon=True);self.thread.start();return self
    def __exit__(self,*args):
        self.stop_event.set();self.thread.join(timeout=12)
        if self.thread.is_alive():self.errors.append('resource thread did not stop within 12s')
    def process_sample(self,pids):
        if not pids:return None,None,[]
        rss=0;cpu=0;missing=[]
        for pid in pids:
            try:
                p=self.processes[pid]
                if not p.is_running():raise psutil.NoSuchProcess(pid)
                rss+=p.memory_info().rss;cpu+=p.cpu_percent()
            except (KeyError,psutil.Error):missing.append(pid)
        return (rss if not missing else None),(cpu if not missing else None),missing
    def sample(self):
        stamp=time.perf_counter();row={'timestamp':now(),'elapsed_s':stamp-self.start_time,
            'gpu_util_percent':None,'gpu_memory_used_mib':None,'gpu_memory_total_mib':None,'gpu_error':None}
        exe=shutil.which('nvidia-smi')
        if exe:
            try:
                p=subprocess.run([exe,f'--id={self.gpu_index}','--query-gpu=utilization.gpu,memory.used,memory.total',
                    '--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=5,check=True,
                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                values=next(csv.reader(io.StringIO(p.stdout)))
                a,b,c=map(float,[v.strip() for v in values]);row.update(gpu_util_percent=a,gpu_memory_used_mib=b,gpu_memory_total_mib=c)
            except (OSError,ValueError,StopIteration,subprocess.SubprocessError) as exc:row['gpu_error']=type(exc).__name__
        else:row['gpu_error']='nvidia-smi unavailable'
        row['backend_rss_bytes'],row['backend_cpu_percent'],row['backend_missing_pids']=self.process_sample(self.backend_pids)
        row['ner_rss_bytes'],row['ner_cpu_percent'],row['ner_missing_pids']=self.process_sample(self.ner_pids)
        row['sample_collection_s']=time.perf_counter()-stamp
        self.samples.append(row);self.journal.append(row)
    def loop(self):
        target=time.perf_counter()
        while not self.stop_event.is_set():
            try:self.sample()
            except Exception as exc:self.errors.append(type(exc).__name__+': '+str(exc))
            target+=self.interval
            # If collection exceeded the interval, do not spin to "catch up" with fabricated 1s samples.
            if target<time.perf_counter():target=time.perf_counter()
            self.stop_event.wait(max(0,target-time.perf_counter()))
    def summary(self,window_s=None):
        samples=[r for r in self.samples if window_s is None or r['elapsed_s']<=window_s]
        peaks={}
        for key in ['gpu_memory_used_mib','backend_rss_bytes','ner_rss_bytes','gpu_util_percent']:
            values=[r[key] for r in samples if r.get(key) is not None];peaks[key]=max(values) if values else None
        return {'samples':len(samples),'window_s':window_s,'requested_interval_s':self.interval,'peaks':peaks,
            'backend_pids':self.backend_pids,'ner_pids':self.ner_pids,'errors':self.errors,
            'gpu_samples':sum(r['gpu_util_percent'] is not None for r in samples),
            'backend_rss_samples':sum(r['backend_rss_bytes'] is not None for r in samples),
            'ner_rss_samples':sum(r['ner_rss_bytes'] is not None for r in samples),
            'rss_note':'sum of configured PIDs; RSS can include shared pages; CPU percent may exceed 100 on multicore'}
