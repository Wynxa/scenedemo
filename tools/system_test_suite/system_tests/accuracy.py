from __future__ import annotations
from collections import Counter, defaultdict
from .common import dump, read, csv_rows, Journal, now
from .scoring import make_ground_truth, normalize_predictions, score_image, metrics, classification_metrics

def run(client,dataset,out,args):
    truth,scope=make_ground_truth(dataset,args.reviewed,args.reference_only)
    ids=args.image_ids or dataset.order(42,args.limit);client.prepare(dataset,ids)
    attempts=Journal(out/'requests.jsonl');matches=Journal(out/'worker_matches.jsonl')
    # Recompute scoring files from frozen prediction caches on resume; no duplicate match rows.
    if matches.path.exists():matches.path.unlink()
    total=Counter();batches=defaultdict(Counter);batch_images=Counter();counts_images=0;failures=[];all_pairs=[];issues=[]
    for index,image_id in enumerate(ids):
        cache=out/'predictions'/f'{image_id}.json';saved=read(cache) if args.resume and cache.exists() else None
        if saved and saved['request']['status']!='completed' and saved['request'].get('task_id'):
            check=client.reconcile([saved['request']],timeout=client.task_timeout)
            saved['reconciliation']=check
            if not check['terminal']:raise RuntimeError('Previous accuracy task is still unresolved; not submitting additional load')
            terminal=client.snapshot(saved['request']['task_id'])
            if terminal['task']['status']=='completed':
                saved['late_recovered']=True;saved['snapshot']=terminal
                saved['prediction']=client.predictions(saved['request']['task_id']);dump(cache,saved)
        if saved and saved['request']['status']!='completed' and not saved.get('late_recovered') and args.retry_failed:saved=None
        if not saved:
            row,snapshot=client.run_task(image_id,client.mapping[image_id]['server_image_id'],args.run_tag+'-acc')
            row.update(phase='accuracy',batch=dataset.batch_by_image[image_id]);attempts.append(row)
            saved={'request':row,'snapshot':snapshot,'prediction':None}
            if row['status'] not in {'completed','failed','rejected'}:
                check=client.reconcile([row],timeout=client.task_timeout);saved['reconciliation']=check
                if not check['terminal']:
                    dump(cache,saved);raise RuntimeError('Accuracy task remains unresolved; further submission stopped')
                if row.get('task_id'):
                    terminal=client.snapshot(row['task_id'])
                    if terminal['task']['status']=='completed':saved['late_recovered']=True
            if row['status']=='completed' or saved.get('late_recovered'):
                try:saved['prediction']=client.predictions(row['task_id'])
                except Exception as exc:saved['fetch_error']=type(exc).__name__+': '+str(exc)
            dump(cache,saved)
        elif saved['request']['status']=='completed' and not saved.get('prediction'):
            # An earlier download can fail after inference completion. Re-fetch the same task, not re-infer.
            try:saved['prediction']=client.predictions(saved['request']['task_id']);saved.pop('fetch_error',None);dump(cache,saved)
            except Exception as exc:saved['fetch_error']=str(exc)
        row=saved['request']
        if row['status']!='completed' and not saved.get('late_recovered') or not saved.get('prediction'):
            failures.append({'image_id':image_id,'request':row,'fetch_error':saved.get('fetch_error')});continue
        try:
            predictions,contract_issues=normalize_predictions(saved['prediction'],dataset.labels)
            image_counts,worker_rows,pairs=score_image(image_id,truth[image_id],predictions,args.iou)
        except (ValueError,KeyError,TypeError) as exc:
            failures.append({'image_id':image_id,'scoring_error':str(exc)});continue
        for item in contract_issues:issues.append({'image_id':image_id,**item})
        for match in worker_rows:matches.append(match)
        total.update(image_counts);batches[dataset.batch_by_image[image_id]].update(image_counts)
        batch_images[dataset.batch_by_image[image_id]]+=1;all_pairs+=pairs;counts_images+=1
        if (index+1)%10==0 or index==0:print(f'Accuracy images scored {counts_images}/{len(ids)}',flush=True)
    batch_rows=[]
    for number in range(1,11):batch_rows.append({'batch':number,'images_scored':batch_images[number],**metrics(batches[number])})
    aggregate={'batch':'total','images_scored':counts_images,**metrics(total)}
    rows=batch_rows+[aggregate];csv_rows(out/'batch_metrics.csv',rows)
    result={'command':'accuracy','completed_images':counts_images,'requested_images':len(ids),'requested_image_ids':ids,'dataset_images':522,
        'scope':scope,'iou_threshold':args.iou,'matching':'maximum valid cardinality, then maximum total IoU, stable sorted input order',
        'aggregate':aggregate,'batches':batch_rows,'failed_images':failures,'prediction_contract_issues':issues,
        'matched_only_classification':classification_metrics(all_pairs,dataset.labels),
        'full_dataset_scored':counts_images==522,'full_human_reviewed_counts_ready':counts_images==522 and scope['human_reviewed'] and not issues and not failures,
        'independent_generalization_verified':False,
        'independent_new_split_generalization_claim':'not certified; training exposure and checkpoint provenance require separate verification',
        'definition':'unsafe alarm means predMajorLabel != safe; no extra report-only confidence threshold applied',
        'finished_at':now()}
    dump(out/'summary.json',result)
    lines=['# 危险报警统计','',f"标签范围：{scope['reference_scope']}。已评分 {counts_images}/522 张。",'',
        '| 批次 | 图像数 | TP | FP | FN | 精确率/% | 漏检率/% |','| --- | --- | --- | --- | --- | --- | --- |']
    def cell(v):return 'NA' if v is None else (f'{v:.2f}' if isinstance(v,float) else str(v))
    for r in rows:lines.append('| '+' | '.join(cell(r.get(k,0)) for k in ['batch','images_scored','TP','FP','FN','precision_percent','miss_rate_percent'])+' |')
    lines+=['','合计先汇总计数再计算；未标注风险工人按忽略规则排除。漏检危险工人计入FN。',
        '该表是否可用于正式论文取决于全量完成、人工复核、模型版本与训练暴露审计；诊断参考标签不能冒充独立安全真值。']
    (out/'accuracy_table.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return result
