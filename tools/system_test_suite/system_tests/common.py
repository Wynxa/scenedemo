from __future__ import annotations
import csv
import hashlib
import importlib.metadata
import json
import math
import os
import platform
import sys
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

def now():
    try:return datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='milliseconds')
    except ZoneInfoNotFoundError:return datetime.now().astimezone().isoformat(timespec='milliseconds')

def dump(path, value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+'.tmp')
    temp.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    os.replace(temp,path)

def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def jsonlines(path):
    with Path(path).open(encoding='utf-8') as f:
        for line in f:
            if line.strip():yield json.loads(line)

def sha256(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for data in iter(lambda:f.read(4*1024*1024),b''):h.update(data)
    return h.hexdigest()

class Journal:
    def __init__(self,path):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        self.lock=threading.Lock()
    def append(self,row):
        with self.lock,self.path.open('a',encoding='utf-8') as f:
            f.write(json.dumps(row,ensure_ascii=False,allow_nan=False)+'\n');f.flush()

def csv_rows(path, rows):
    rows=list(rows);path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    if not rows:return
    fields=list(dict.fromkeys(k for row in rows for k in row))
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
        for row in rows:writer.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in row.items()})

def percentile(values,q):
    values=sorted(values)
    if not values:return None
    p=(len(values)-1)*q;i=int(p);j=min(i+1,len(values)-1)
    return values[i]+(values[j]-values[i])*(p-i)

def environment(project=None,hash_weights=True):
    versions={}
    for name in ['requests','numpy','scipy','psutil','matplotlib','torch','torchvision','transformers','ultralytics','Flask','gunicorn']:
        try:versions[name]=importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:versions[name]=None
    result={'captured_at':now(),'hostname':platform.node(),'platform':platform.platform(),'python':sys.version,'client_packages':versions}
    if project:
        project=Path(project).resolve();cfg=project/'backend/instance/algorithm_runtime.json'
        if not cfg.is_file():raise ValueError(f'No runtime config at {cfg}')
        raw=read(cfg);result['local_runtime_config']=raw;result['runtime_sha256']=sha256(cfg)
        result['local_project']=str(project)
        def resolve(s):return Path(s.replace('__PROJECT_ROOT__',str(project)).replace('__BACKEND_ROOT__',str(project/'backend')))
        files=[]
        for item in raw['detector']['runtime_config']['models'].values():files.append(item['weight_path'])
        files += [raw['scene_graph']['runtime_config']['paths']['weight_file'],raw['hazard_reasoning']['runtime_config']['paths']['checkpoint']]
        result['model_files']=[]
        for value in files:
            p=resolve(value);row={'path':str(p),'exists':p.is_file(),'bytes':p.stat().st_size if p.is_file() else None}
            if hash_weights and p.is_file():row['sha256']=sha256(p)
            result['model_files'].append(row)
        result['provenance_scope']='local files only; verify this is the project serving the tested URL'
    else:result['provenance_scope']='server weights and config not independently captured; supply --project on server host'
    return result

def finite(value):return isinstance(value,(int,float)) and math.isfinite(value)

class Dataset:
    def __init__(self,root):
        self.root=Path(root).resolve();self.manifest=read(self.root/'DATASET_MANIFEST.json')
        self.images={r['image_id']:r for r in self.manifest['images']}
        if len(self.images)!=522:raise ValueError('Expected the frozen 522-image dataset')
        self.graphs={r['image_id']:r for r in jsonlines(self.root/'annotations/objects_relations.jsonl')}
        self.refs=list(jsonlines(self.root/'annotations/worker_reference.jsonl'))
        self.ignored=list(jsonlines(self.root/'annotations/risk_ignored_workers.jsonl'))
        self.labels=read(self.root/'annotations/class_map.json')['risk_labels']
        self.specs=read(self.root/'functional/case_specs.json')
        self.batches=read(self.root/'splits/batches.json')['groups']
        self.batch_by_image={i['image_id']:b['batch'] for b in self.batches for i in b['images']}
    def path(self,relative):
        p=(self.root/relative).resolve()
        if not p.is_relative_to(self.root):raise ValueError('Dataset path escapes root')
        return p
    def image_path(self,image_id):return self.path(self.images[image_id]['path'])
    def image_id(self,path):
        name=Path(path).name
        matches=[r['image_id'] for r in self.images.values() if r['file_name']==name]
        if len(matches)!=1:raise ValueError(f'Unknown image {path}')
        return matches[0]
    def order(self,seed,limit=None):
        names=(self.root/f'performance/order_seed_{seed}.txt').read_text().splitlines()
        ids=[self.image_id(n) for n in names]
        if len(ids)!=522 or len(set(ids))!=522:raise ValueError('Invalid performance order')
        return ids[:limit] if limit else ids
    def check_hashes(self):
        count=0
        for line in (self.root/'SHA256SUMS').read_text(encoding='utf-8').splitlines():
            expected,name=line.split('  ',1);p=self.path(name)
            if not p.is_file() or sha256(p)!=expected:raise ValueError(f'Dataset checksum mismatch: {name}')
            count+=1
        if len(self.refs)!=1963 or len(self.ignored)!=47:raise ValueError('Unexpected reference scope')
        return {'ok':True,'verified_files':count,'images':522,'reference_workers':1963,'ignored_workers':47}
