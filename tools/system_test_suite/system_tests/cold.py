import hashlib
import shlex
import subprocess
import time
from urllib.parse import urlparse
from .common import dump,Journal,now

def run(client,dataset,out,args):
    if urlparse(client.base).hostname not in {'127.0.0.1','localhost','::1'}:raise ValueError('Cold restart commands only support a local test server')
    command=shlex.split(args.restart_command)
    if not command or any(s in {';','&&','||','|','>','<'} for s in command):raise ValueError('Provide one executable command, not a shell script or command chain')
    image_id=dataset.order(42)[0];server_id=client.upload(dataset,image_id);rows=[];journal=Journal(out/'requests.jsonl')
    for number in range(1,args.cold_rounds+1):
        print(f'Cold restart {number}/{args.cold_rounds}',flush=True);start=time.perf_counter()
        subprocess.run(command,check=True,timeout=args.restart_timeout)
        deadline=start+args.restart_timeout
        while True:
            try:client.health();break
            except Exception:
                if time.perf_counter()>=deadline:raise TimeoutError('Backend did not become healthy after explicit restart command')
                time.sleep(.5)
        ready=time.perf_counter()-start
        row,_=client.run_task(image_id,server_id,args.run_tag+'-cold');row.update(phase='cold',round=number);journal.append(row)
        reconciled=client.reconcile([row],timeout=client.task_timeout)
        rows.append({'round':number,'restart_to_health_s':ready,'first_task_latency_s':row['latency_s'],
            'server_runtime_devices':row.get('server_runtime_devices'),
            'status':row['status'],'task_id':row['task_id'],'reconciliation':reconciled})
        dump(out/'summary.json',{'command':'cold-start','rounds':rows,'completed_protocol':False})
        if row['status']!='completed' or not reconciled['terminal']:raise RuntimeError('Cold request did not complete; no further restart attempted')
    cuda_observed=bool(rows) and all(all(str((r.get('server_runtime_devices') or {}).get(k,'')).startswith('cuda') for k in ['detector','scene_graph','hazard_reasoning']) for r in rows)
    result={'command':'cold-start','rounds':rows,'completed_protocol':args.cold_rounds==3 and not args.allow_cpu and cuda_observed,
        'server_cuda_observed':cuda_observed,
        'restart_executable':command[0],'restart_argv_sha256':hashlib.sha256(args.restart_command.encode()).hexdigest(),
        'note':'Explicit user-supplied restart command only. Service health and first full-task latency measured separately; no database reset or model download.',
        'finished_at':now()}
    dump(out/'summary.json',result);return result
