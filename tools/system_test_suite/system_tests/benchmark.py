from __future__ import annotations
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import statistics
import time
from .common import Journal, dump, csv_rows, percentile, now, jsonlines
from .resources import ResourceSampler

def summarize(records,wall_end=None):
    completed=[r for r in records if r['status']=='completed'];values=[r['latency_s'] for r in completed]
    start=min((r['submit_monotonic_s'] for r in records),default=None)
    end=max((r['result_visible_monotonic_s'] for r in records),default=None)
    if end is not None and wall_end is not None:end=max(end,wall_end)
    span=end-start if start is not None else 0
    counts=dict(Counter(r['status'] for r in records))
    return {'submissions':len(records),'completed':len(completed),'statuses':counts,
        'mean_s':statistics.mean(values) if values else None,'median_s':statistics.median(values) if values else None,
        'p95_s':percentile(values,.95),'wall_s':span,'throughput_images_s':len(completed)/span if span>0 else None,
        'rejected':counts.get('rejected',0),'failed':sum(n for key,n in counts.items() if key not in {'completed','rejected'}),
        'server_failed':counts.get('failed',0),'client_timeouts':counts.get('client_timeout',0),
        'network_errors':counts.get('network_error',0),'api_errors':counts.get('api_error',0),'protocol_errors':counts.get('protocol_error',0),
        'profiled_successes':sum(r.get('instrumentation',False) for r in completed)}

def run_round(client,dataset,ids,concurrency,tag,journal,phase,round_number=0):
    iterator=iter(ids);records=[];progress=[0]
    import threading
    stop=threading.Event()
    def worker(slot):
        local=[]
        while True:
            if stop.is_set():return local
            # next() on the shared iterator is protected explicitly for alternative Python runtimes.
            with iterator_lock:
                try:image_id=next(iterator)
                except StopIteration:return local
            server_id=client.mapping[image_id]['server_image_id']
            row,_=client.run_task(image_id,server_id,tag)
            row.update(phase=phase,round=round_number,concurrency=concurrency,client_slot=slot,batch=dataset.batch_by_image[image_id])
            if row['status'] not in {'completed','failed','rejected'}:
                row['post_timeout_reconciliation']=client.reconcile([row],timeout=client.task_timeout)
                if not row['post_timeout_reconciliation']['terminal']:stop.set()
            journal.append(row);local.append(row)
            with iterator_lock:
                progress[0]+=1
                if progress[0]%10==0 or progress[0]==len(ids):print(f'{phase} {progress[0]}/{len(ids)} C={concurrency}',flush=True)
    iterator_lock=threading.Lock()
    with ThreadPoolExecutor(max_workers=concurrency,thread_name_prefix='test-load') as pool:
        futures=[pool.submit(worker,i) for i in range(concurrency)]
        for future in as_completed(futures):records.extend(future.result())
    records.sort(key=lambda x:x['submit_monotonic_s'])
    reconciliation=client.reconcile(records,timeout=client.task_timeout)
    return records,{**summarize(records,time.perf_counter()),'reconciliation':reconciliation}

def performance(client,dataset,out,args,pids):
    all_ids=list(dict.fromkeys(i for seed in [42,43,44] for i in dataset.order(seed,args.limit)))
    warmup=[dataset.image_id(s) for s in (dataset.root/'performance/warmup_30.txt').read_text().splitlines()]
    warmup=(warmup*((args.warmup+len(warmup)-1)//len(warmup)))[:args.warmup]
    client.prepare(dataset,all_ids+warmup)
    journal=Journal(out/'requests.jsonl');rounds=[]
    summary={'command':'performance','completed_protocol':False,'started_at':now(),'rounds':rounds,
        'expected_images_per_round':522,'requested_concurrency':args.concurrency,'requested_rounds':args.rounds,
        'warmup_per_condition':args.warmup,'database_fixture_id':args.database_fixture_id,
        'notes':['No database reset is performed. Task counts are recorded; use matching independent DB snapshots for strict cross-condition comparisons.',
                 'HTTP enqueue acknowledgement is not inference completion. Every attempt is logged; no hidden retry.',
                 'P95 is interpolated within each round; error bars are min/max across round statistics.']}
    dump(out/'summary.json',summary)
    with ResourceSampler(out/'resources.jsonl',*pids,gpu_index=args.gpu_index,interval=args.sample_interval) as sampler:
        for concurrency in args.concurrency:
            print(f'Warmup C={concurrency}, requests={len(warmup)}',flush=True)
            warm,stats=run_round(client,dataset,warmup,1,args.run_tag+'-warm',journal,'warmup')
            if stats['completed']!=len(warmup) or not stats['reconciliation']['terminal']:
                summary.update(abort_reason='Warmup did not fully complete',warmup_result=stats);dump(out/'summary.json',summary)
                raise RuntimeError('Warmup failed; inspect request records before continuing')
            for number in range(1,args.rounds+1):
                seed=[42,43,44][(number-1)%3];ids=dataset.order(seed,args.limit)
                before=client.call('GET','/api/infer/task/list',params={'pageSize':1,'pageNum':1}).get('total')
                print(f'Measure C={concurrency}, round={number}, images={len(ids)}',flush=True)
                records,result=run_round(client,dataset,ids,concurrency,f'{args.run_tag}-c{concurrency}-r{number}',journal,'measure',number)
                result.update(concurrency=concurrency,round=number,seed=seed,database_task_count_before=before)
                rounds.append(result);dump(out/'summary.json',summary)
                print(f"Completed={result['completed']}, P95={result['p95_s']}, throughput={result['throughput_images_s']}",flush=True)
                if not result['reconciliation']['terminal']:
                    summary['abort_reason']='Unresolved in-flight task(s); later conditions were not started';dump(out/'summary.json',summary)
                    raise RuntimeError(summary['abort_reason'])
    summary['resources']=sampler.summary()
    observed=[r for r in jsonlines(out/'requests.jsonl') if r.get('phase')=='measure' and r['status']=='completed']
    summary['server_cuda_observed']=bool(observed) and all(all(str((r.get('server_runtime_devices') or {}).get(k,'')).startswith('cuda') for k in ['detector','scene_graph','hazard_reasoning']) for r in observed)
    summary['completed_protocol']=(not args.allow_cpu and summary['server_cuda_observed'] and not args.limit and args.rounds==3 and args.concurrency==[1,2,4,8] and args.warmup==30
        and len(rounds)==12 and all(r['submissions']==522 and r['reconciliation']['terminal'] for r in rounds))
    summary['all_tasks_completed']=all(r['completed']==r['submissions'] for r in rounds)
    summary['finished_at']=now();dump(out/'summary.json',summary);csv_rows(out/'round_summary.csv',rounds)
    return summary

def stability(client,dataset,out,args,pids):
    ids=dataset.order(42,args.limit);warm=ids[:min(len(ids),30)]
    warm=(warm*((args.warmup+len(warm)-1)//len(warm)))[:args.warmup]
    client.prepare(dataset,ids+warm);journal=Journal(out/'requests.jsonl')
    print(f'Stability warmup: {len(warm)} requests',flush=True)
    _,warm_stats=run_round(client,dataset,warm,1,args.run_tag+'-warm',journal,'warmup')
    if warm_stats['completed']!=len(warm) or not warm_stats['reconciliation']['terminal']:raise RuntimeError('Warmup failed')
    records=[];started=time.perf_counter();deadline=started+args.duration
    summary={'command':'stability','completed_protocol':False,'target_duration_s':args.duration,'started_at':now()}
    dump(out/'summary.json',summary)
    with ResourceSampler(out/'resources.jsonl',*pids,gpu_index=args.gpu_index,interval=args.sample_interval) as sampler:
        index=0;notice=started
        while time.perf_counter()<deadline and (not args.max_requests or index<args.max_requests):
            image_id=ids[index%len(ids)]
            row,_=client.run_task(image_id,client.mapping[image_id]['server_image_id'],args.run_tag+'-stable')
            row.update(phase='measure',concurrency=1,cycle=index//len(ids)+1,sequence=index,batch=dataset.batch_by_image[image_id])
            records.append(row);journal.append(row);index+=1
            if row['status'] not in {'completed','failed','rejected'}:
                reconciled=client.reconcile([row],timeout=client.task_timeout)
                if not reconciled['terminal']:
                    summary['abort_reason']='Unresolved in-flight task; no additional load was submitted';break
            if time.perf_counter()-notice>=20:
                print(f'Stability elapsed={time.perf_counter()-started:.0f}s, submissions={index}',flush=True);notice=time.perf_counter()
        reconciliation=client.reconcile(records,timeout=client.task_timeout)
    elapsed=time.perf_counter()-started
    summary.update(summarize(records,time.perf_counter()));summary.update(finished_at=now(),actual_elapsed_s=elapsed,resources=sampler.summary(args.duration),
        resources_including_drain=sampler.summary(),
        reconciliation=reconciliation,drain_over_target_s=max(0,elapsed-args.duration),
        unique_images_seen=len({r['image_id'] for r in records}),cycles_started=(len(records)-1)//len(ids)+1 if records else 0)
    summary['completed_protocol']=(not args.allow_cpu and args.duration>=1800 and not args.max_requests and not args.limit and args.warmup==30
        and args.sample_interval==1 and elapsed>=1800 and reconciliation['terminal'])
    summary['resource_coverage_complete']=all(summary['resources'][k]>0 for k in ['gpu_samples','backend_rss_samples','ner_rss_samples'])
    summary['all_tasks_completed']=summary['completed']==summary['submissions']
    completed=[r for r in records if r['status']=='completed']
    summary['server_cuda_observed']=bool(completed) and all(all(str((r.get('server_runtime_devices') or {}).get(k,'')).startswith('cuda') for k in ['detector','scene_graph','hazard_reasoning']) for r in completed)
    summary['completed_protocol']=summary['completed_protocol'] and summary['server_cuda_observed']
    dump(out/'summary.json',summary);return summary
