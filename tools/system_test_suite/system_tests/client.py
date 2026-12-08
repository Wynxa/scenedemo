from __future__ import annotations
import hashlib
import json
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse
import requests
from .common import dump, read, now

class ApiError(RuntimeError):
    def __init__(self,msg,http=None,code=None):
        super().__init__(msg);self.http=http;self.code=code

def unpack(response):
    try:body=response.json()
    except (ValueError,requests.JSONDecodeError):raise ApiError(f'Non-JSON response: HTTP {response.status_code}',response.status_code)
    if not isinstance(body,dict):raise ApiError('Expected a JSON object',response.status_code)
    if not response.ok or body.get('code')!=200:
        raise ApiError(str(body.get('msg') or 'API failure'),response.status_code,body.get('code'))
    return body

class Client:
    def __init__(self,base_url,token=None,timeout=30,poll=.1,task_timeout=900):
        parsed=urlparse(base_url)
        if parsed.scheme not in {'http','https'} or not parsed.hostname or parsed.username:raise ValueError('Use an http(s) base URL without credentials')
        if parsed.path.rstrip('/').endswith('/api'):raise ValueError('--base-url must be site root, without /api suffix')
        self.base=base_url.rstrip('/');self.token=token;self.timeout=timeout;self.poll=poll;self.task_timeout=task_timeout
        self.local=threading.local();self.map_lock=threading.Lock();self.mapping={};self.map_path=None
        self.events=None
    def session(self):
        if not hasattr(self.local,'session'):self.local.session=requests.Session()
        return self.local.session
    def raw(self,method,path,auth=True,**kwargs):
        if path.startswith(('http://','https://')):raise ValueError('Expected a relative API path')
        headers=kwargs.pop('headers',{})
        if auth and self.token:headers={**headers,'Authorization':'Bearer '+self.token}
        return self.session().request(method,self.base+'/'+path.lstrip('/'),headers=headers,timeout=self.timeout,**kwargs)
    def call(self,method,path,**kwargs):return unpack(self.raw(method,path,**kwargs))
    def login(self,username,password):
        body=self.call('POST','/api/auth/login',auth=False,json={'username':username,'password':password})
        token=body.get('data',{}).get('token')
        if not isinstance(token,str) or not token:raise ApiError('Login did not return a token')
        self.token=token
    def health(self):
        r=self.raw('GET','/api/health',auth=False)
        r.raise_for_status();body=r.json()
        if body.get('status')!='ok':raise ApiError('Backend health not ok',r.status_code)
        return body
    def load_map(self,path):
        self.map_path=Path(path)
        if self.map_path.exists():
            saved=read(self.map_path)
            if saved.get('base_url')!=self.base:raise ValueError('Image map belongs to a different base URL')
            self.mapping=saved['images']
    def upload(self,dataset,image_id):
        with self.map_lock:
            cached=self.mapping.get(image_id)
            if cached:
                try:
                    item=self.call('GET',f"/api/image/{cached['server_image_id']}")['data']
                    if item.get('md5')==cached['md5'] and item.get('fileName')==dataset.images[image_id]['file_name']:
                        return cached['server_image_id']
                except ApiError as exc:
                    if exc.http not in {404,410} and exc.code not in {404,410}:raise
            path=dataset.image_path(image_id)
            with path.open('rb') as f:
                data=self.call('POST','/api/image/upload',files={'file':(path.name,f,'image/jpeg')})['data']
            expected=hashlib.md5(path.read_bytes()).hexdigest()
            row=dataset.images[image_id]
            if data.get('width')!=row['width'] or data.get('height')!=row['height'] or data.get('md5')!=expected:
                raise ApiError('Uploaded image dimensions/content do not match source')
            self.mapping[image_id]={'server_image_id':data['id'],'md5':expected,'sha256':row['sha256'],'file_name':path.name}
            if self.map_path:dump(self.map_path,{'base_url':self.base,'images':self.mapping})
            return data['id']
    def prepare(self,dataset,ids):
        ids=list(dict.fromkeys(ids))
        for n,image_id in enumerate(ids):
            self.upload(dataset,image_id)
            if (n+1)%50==0:print(f'Uploaded/verified {n+1}/{len(ids)} images',flush=True)
    def snapshot(self,task_id):return self.call('GET',f'/api/infer/task/{task_id}')['data']
    def predictions(self,task_id):
        objects=self.call('GET',f'/api/infer/task/{task_id}/objects')['data']
        scene=self.call('GET',f'/api/infer/task/{task_id}/scene-graph')['data']
        hazards=self.call('GET',f'/api/infer/task/{task_id}/hazards')['data']
        return {'objects':objects,'relationships':scene['relationships'],'hazards':hazards}
    def run_task(self,image_id,server_id,tag,timeout=None):
        start=time.perf_counter();row={'request_id':uuid.uuid4().hex,'image_id':image_id,'tag':tag,
            'submitted_at':now(),'submit_monotonic_s':start,'http_status':None,'business_code':None,
            'task_id':None,'status':'client_error','task_status':None,'error_type':None,'error':None,
            'poll_interval_s':self.poll,'poll_count':0,'queue_s':None,'stage_timings_s':None,'instrumentation':False}
        deadline=start+(timeout or self.task_timeout)
        row['task_name']=(tag+'-'+row['request_id'][:12])[:128]
        if self.events:self.events.append({'event':'submit_started',**row})
        snapshot=None;transient=[]
        try:
            response=self.raw('POST','/api/infer/pipeline/run',json={'imageId':server_id,'taskName':row['task_name']})
            row['http_status']=response.status_code
            try:row['business_code']=response.json().get('code')
            except (ValueError,AttributeError):pass
            body=unpack(response);task=body['data']['task'];row['task_id']=task['id']
            row['ack_latency_s']=time.perf_counter()-start
            if self.events:self.events.append({'event':'accepted',**row})
            last_notice=time.perf_counter()
            while True:
                row['poll_count']+=1
                try:
                    snapshot=self.snapshot(task['id']);state=snapshot['task']['status'];row['task_status']=state
                    if state in {'completed','failed','cancelled'}:
                        row['status']='completed' if state=='completed' else 'failed'
                        row['error']=snapshot['task'].get('errorMessage')
                        profile=snapshot['task'].get('resultSummaryJson',{}).get('_system_test_profile')
                        if profile:
                            row['instrumentation']=True;row['queue_s']=profile.get('queue_s');row['stage_timings_s']=profile.get('stage_timings_s')
                            row['server_total_s']=profile.get('server_total_s')
                            row['server_runtime_devices']=profile.get('runtime_devices')
                            row['server_gpu_synchronized']=profile.get('gpu_synchronized')
                        break
                except (requests.RequestException,ApiError) as exc:
                    if isinstance(exc,ApiError) and (exc.http in {401,403,404} or exc.code in {401,403,404}):raise
                    transient.append(type(exc).__name__)
                if time.perf_counter()>=deadline:
                    row['status']='client_timeout';row['error_type']='task_visibility_timeout';break
                if time.perf_counter()-last_notice>=30:
                    print(f"Waiting task {task['id']}: {row.get('task_status')} ({time.perf_counter()-start:.0f}s)",flush=True);last_notice=time.perf_counter()
                time.sleep(min(self.poll,max(0,deadline-time.perf_counter())))
        except ApiError as exc:
            row.update(status='rejected' if exc.code==429 or exc.http==429 else 'api_error',http_status=exc.http,
                business_code=exc.code,error_type='ApiError',error=str(exc))
        except requests.RequestException as exc:
            row.update(status='network_error',error_type=type(exc).__name__,error='Network request failed; reconcile task IDs before retrying')
        except (KeyError,TypeError,ValueError) as exc:
            row.update(status='protocol_error',error_type=type(exc).__name__,error=str(exc))
        row['result_visible_monotonic_s']=time.perf_counter();row['latency_s']=row['result_visible_monotonic_s']-start
        row['transient_poll_errors']=transient
        if self.events:self.events.append({'event':'finished',**row})
        return row,snapshot
    def reconcile(self,records,timeout=120):
        unknown={r['task_name']:r for r in records if not r.get('task_id') and r.get('task_name') and
            (r.get('status') in {'network_error','protocol_error','client_error'} or
             r.get('status')=='api_error' and (r.get('business_code') is None or r.get('business_code',0)>=500))}
        if unknown:
            try:
                for page in range(1,51):
                    body=self.call('GET','/api/infer/task/list',params={'pageNum':page,'pageSize':100})
                    for task in body.get('rows',[]):
                        name=task.get('taskName')
                        if name in unknown:unknown.pop(name)['task_id']=task['id']
                    if not unknown or page*100>=body.get('total',0):break
            except (requests.RequestException,ApiError):pass
        ids={r['task_id'] for r in records if r.get('task_id') and r.get('task_status') not in {'completed','failed','cancelled'}}
        deadline=time.perf_counter()+timeout;states={}
        while ids:
            for task_id in list(ids):
                try:
                    state=self.snapshot(task_id)['task']['status'];states[str(task_id)]=state
                    if state in {'completed','failed','cancelled'}:ids.remove(task_id)
                except (requests.RequestException,ApiError):pass
            if not ids or time.perf_counter()>=deadline:break
            time.sleep(max(.1,self.poll))
        return {'terminal':not ids and not unknown,'unresolved_task_ids':sorted(ids),'last_states':states,
            'unresolved_submission_names':sorted(unknown),'lookup_note':'unknown POST outcomes searched in at most 5000 recent tasks'}
