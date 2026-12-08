#!/usr/bin/env python3
"""SceneDemo real HTTP tests. Run --help; no deployment is performed."""
from __future__ import annotations
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import sys
import uuid
from urllib.parse import urlparse
from system_tests import __version__
from system_tests.common import Dataset,Journal,dump,read,environment,sha256,now,jsonlines
from system_tests.client import Client

def parser():
    main=argparse.ArgumentParser(description=__doc__)
    sub=main.add_subparsers(dest='command',required=True)
    common=argparse.ArgumentParser(add_help=False)
    common.add_argument('--dataset',type=Path,required=True,help='Extracted scenedemo_testset_522 root')
    common.add_argument('--base-url',default=os.environ.get('SCENE_TEST_URL','http://127.0.0.1:8080'))
    common.add_argument('--username',default=os.environ.get('SCENE_TEST_USERNAME','admin'))
    common.add_argument('--output',type=Path,help='New run directory; never the dataset directory')
    common.add_argument('--project',type=Path,help='Local source project that actually serves this URL')
    common.add_argument('--no-weight-hash',action='store_true',help='Debug only; omit costly checkpoint hashing')
    common.add_argument('--skip-dataset-hash',action='store_true',help='Debug only; record that file integrity was not verified')
    common.add_argument('--poll',type=float,default=.1)
    common.add_argument('--http-timeout',type=float,default=30)
    common.add_argument('--task-timeout',type=float,default=900)
    common.add_argument('--limit',type=int,help='Debug subset only, never a full 522-image paper result')
    common.add_argument('--non-interactive',action='store_true',help='Require SCENE_TEST_PASSWORD or SCENE_TEST_TOKEN')
    pf=sub.add_parser('preflight',parents=[common]);pf.add_argument('--offline',action='store_true')
    fn=sub.add_parser('functional',parents=[common]);fn.add_argument('--cases',nargs='+',default=[f'F{i:02}' for i in range(1,13)])
    fn.add_argument('--overload-requests',type=int,default=16)
    ac=sub.add_parser('accuracy',parents=[common]);ac.add_argument('--reviewed',type=Path)
    ac.add_argument('--reference-only',action='store_true');ac.add_argument('--iou',type=float,default=.5)
    ac.add_argument('--resume',action='store_true');ac.add_argument('--retry-failed',action='store_true')
    ac.add_argument('--image-ids',nargs='+',help='Explicit diagnostic subset IDs; no duplicate IDs')
    for name in ['performance','stability','cold-start']:
        p=sub.add_parser(name,parents=[common]);p.add_argument('--allow-cpu',action='store_true',help='CPU validation only; mark output debug/partial')
        p.add_argument('--gpu-index',type=int,default=0)
        if name in {'performance','stability'}:
            p.add_argument('--backend-pid',type=int,action='append',default=[])
            p.add_argument('--ner-pid',type=int,action='append',default=[])
            p.add_argument('--sample-interval',type=float,default=1)
            p.add_argument('--warmup',type=int,default=30)
            p.add_argument('--database-fixture-id',default='not_declared')
        if name=='performance':p.add_argument('--concurrency',nargs='+',type=int,default=[1,2,4,8]);p.add_argument('--rounds',type=int,default=3)
        if name=='stability':p.add_argument('--duration',type=float,default=1800);p.add_argument('--max-requests',type=int)
        if name=='cold-start':
            p.add_argument('--restart-command',required=True,help='Explicit one-command restart of YOUR test instance; no shell chaining')
            p.add_argument('--restart-timeout',type=float,default=300);p.add_argument('--cold-rounds',type=int,default=3)
    rc=sub.add_parser('reconcile',parents=[common]);rc.add_argument('--run',type=Path,required=True)
    pl=sub.add_parser('plot');pl.add_argument('--performance-run',type=Path);pl.add_argument('--stability-run',type=Path);pl.add_argument('--output',type=Path,required=True)
    return main

def validate(args):
    for name in ['poll','http_timeout','task_timeout','sample_interval','duration','restart_timeout']:
        if hasattr(args,name) and getattr(args,name)<=0:raise ValueError(name+' must be positive')
    for name in ['limit','rounds','cold_rounds','max_requests']:
        if getattr(args,name,None) is not None and getattr(args,name)<=0:raise ValueError(name+' must be positive')
    if getattr(args,'limit',None) and args.limit>522:raise ValueError('limit cannot exceed 522')
    if hasattr(args,'warmup') and args.warmup<0:raise ValueError('warmup must be nonnegative')
    if hasattr(args,'concurrency') and (len(set(args.concurrency))!=len(args.concurrency) or any(c<=0 for c in args.concurrency)):raise ValueError('Use unique positive concurrency values')
    if hasattr(args,'iou') and not 0<args.iou<=1:raise ValueError('IoU must be in (0,1]')
    if hasattr(args,'overload_requests') and not 2<=args.overload_requests<=128:raise ValueError('overload requests must be 2-128')
    if hasattr(args,'cases') and any(c not in {f'F{i:02}' for i in range(1,13)} for c in args.cases):raise ValueError('Unknown functional case ID')
    if getattr(args,'reference_only',False) and getattr(args,'reviewed',None):raise ValueError('Choose --reference-only or --reviewed, not both')
    if getattr(args,'retry_failed',False) and not args.resume:raise ValueError('--retry-failed requires --resume')
    if getattr(args,'limit',None) and args.command not in {'accuracy','performance','stability'}:raise ValueError('--limit applies to accuracy/performance/stability; select functional IDs with --cases')
    if getattr(args,'image_ids',None) and (getattr(args,'limit',None) or len(args.image_ids)!=len(set(args.image_ids))):raise ValueError('Use unique --image-ids, without --limit')

def main():
    args=parser().parse_args();validate(args)
    if args.command=='plot':
        if not args.performance_run and not args.stability_run:raise ValueError('Supply at least one measured run')
        from system_tests.plotting import generate
        generate(args.output,args.performance_run,args.stability_run);print(args.output);return 0
    dataset=Dataset(args.dataset)
    if getattr(args,'image_ids',None) and not set(args.image_ids)<=set(dataset.images):raise ValueError('Image ID is outside the frozen test set')
    if args.command=='accuracy':
        from system_tests.scoring import make_ground_truth
        make_ground_truth(dataset,args.reviewed,args.reference_only) # fail before authentication or uploading
    args.run_tag='st-'+args.command+'-'+uuid.uuid4().hex[:8]
    out=(args.output or Path('test_runs')/(now().replace(':','').replace('+','_')+'-'+args.run_tag)).resolve()
    if out==dataset.root or out.is_relative_to(dataset.root):raise ValueError('Write results outside the frozen dataset')
    existing=out.exists() and any(out.iterdir())
    if existing and not getattr(args,'resume',False):raise ValueError('Output directory is not empty; use a new run directory (accuracy supports --resume)')
    out.mkdir(parents=True,exist_ok=True)
    dataset_check=dataset.check_hashes() if not args.skip_dataset_hash else {'ok':None,'note':'explicit debug skip'}
    signature={'dataset_manifest_sha256':sha256(dataset.root/'DATASET_MANIFEST.json'),'base_url':args.base_url.rstrip('/'),
        'command':args.command,'iou':getattr(args,'iou',None),'review_sha256':sha256(args.reviewed) if getattr(args,'reviewed',None) else None,
        'reference_only':getattr(args,'reference_only',None)}
    if args.project:signature['runtime_sha256']=sha256(args.project/'backend/instance/algorithm_runtime.json')
    meta_path=out/'run.json'
    if existing:
        previous=read(meta_path)
        if previous['signature']!=signature:raise ValueError('Resume signature mismatch: dataset, server, runtime or labels changed')
        if args.project and not args.no_weight_hash:
            current=environment(args.project,True)
            if current.get('model_files')!=previous['environment'].get('model_files'):raise ValueError('Checkpoint hashes changed; cannot resume this accuracy run')
        args.run_tag=previous['run_tag']
    else:
        env=environment(args.project,not args.no_weight_hash)
        settings={k:str(v) if isinstance(v,Path) else v for k,v in vars(args).items()}
        dump(meta_path,{'suite_version':__version__,'run_tag':args.run_tag,'created_at':now(),'signature':signature,
            'settings':settings,'dataset_integrity':dataset_check,'environment':env,'credentials':'never stored'})
    client=Client(args.base_url,token=os.environ.get('SCENE_TEST_TOKEN'),timeout=args.http_timeout,poll=args.poll,task_timeout=args.task_timeout)
    client.events=Journal(out/'events.jsonl');client.load_map(out/'image_map.json')
    if args.command=='preflight' and args.offline:
        from system_tests.resources import gpu_info
        dump(out/'summary.json',{'command':'preflight','offline':True,'dataset':dataset_check,'gpu':gpu_info(),'server_not_contacted':True});print(out);return 0
    client.health()
    if not client.token:
        password=os.environ.get('SCENE_TEST_PASSWORD')
        if not password:
            if args.non_interactive:raise ValueError('Set SCENE_TEST_PASSWORD or SCENE_TEST_TOKEN; credentials are not read from project .env')
            password=getpass.getpass('SceneDemo password: ')
        client.login(args.username,password)
    if args.command=='preflight':
        from system_tests.resources import gpu_info
        dump(out/'summary.json',{'command':'preflight','dataset':dataset_check,'backend_health':client.health(),'authenticated':True,'gpu':gpu_info()});print(out);return 0
    if args.command=='reconcile':
        last={}
        for r in jsonlines(args.run/'events.jsonl'):last[r['request_id']]=r
        result=client.reconcile(list(last.values()),timeout=client.task_timeout)
        dump(out/'reconciliation.json',result);print(json.dumps(result));return 0 if result['terminal'] else 1
    if args.command in {'performance','stability','cold-start'}:
        from system_tests.resources import gpu_info,discover_workers
        gpu=gpu_info(args.gpu_index);dump(out/'gpu.json',gpu)
        if not args.allow_cpu:
            if urlparse(client.base).hostname not in {'127.0.0.1','localhost','::1'} or not args.project:
                raise ValueError('Run GPU benchmarks on the server host with a loopback URL and --project pointing at the serving project')
            if not gpu['available']:raise ValueError('GPU telemetry unavailable; use --allow-cpu only for debug')
            runtime=read(args.project/'backend/instance/algorithm_runtime.json')
            if any(not str(runtime[k]['runtime_config'].get('device')).startswith('cuda') for k in ['detector','scene_graph','hazard_reasoning']):
                raise ValueError('Local visual runtime is not fully configured for CUDA')
        if args.command=='cold-start':
            from system_tests.cold import run
            result=run(client,dataset,out,args)
        else:
            pids=(args.backend_pid or discover_workers(args.project,'backend'),args.ner_pid or discover_workers(args.project,'ner'))
            from system_tests.benchmark import performance,stability
            result=(performance if args.command=='performance' else stability)(client,dataset,out,args,pids)
    elif args.command=='functional':
        from system_tests.functional import FunctionalSuite
        result=FunctionalSuite(client,dataset,out,args).run(args.cases)
    else:
        from system_tests.accuracy import run
        result=run(client,dataset,out,args)
    print('RESULTS',out,flush=True)
    if args.command=='functional':return 0 if result['ok'] else 1
    if args.command=='accuracy':return 0 if not result['failed_images'] and not result['prediction_contract_issues'] else 1
    return 0 if result.get('all_tasks_completed',True) else 1

if __name__=='__main__':
    try:raise SystemExit(main())
    except KeyboardInterrupt:print('Interrupted. Server tasks may still be running. Use reconcile before another benchmark.',file=sys.stderr);raise SystemExit(130)
    except Exception as exc:print(f'ERROR: {type(exc).__name__}: {exc}',file=sys.stderr);raise SystemExit(2)
