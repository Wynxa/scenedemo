from __future__ import annotations
from collections import Counter, defaultdict
from pathlib import Path
import math
import numpy as np
from scipy.optimize import linear_sum_assignment
from .common import jsonlines, sha256, finite

def iou(a,b):
    intersection=max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
    union=max(0,a[2]-a[0])*max(0,a[3]-a[1])+max(0,b[2]-b[0])*max(0,b[3]-b[1])-intersection
    return intersection/union if union>0 else 0.0

def match_boxes(gt,pred,threshold=.5):
    """Maximum cardinality first, then maximum IoU; stable input ordering breaks ties."""
    if not gt or not pred:return {},{}
    matrix=np.array([[iou(g['bbox'],p['bbox']) for p in pred] for g in gt])
    score=np.where(matrix>=threshold,min(len(gt),len(pred))+1+matrix,0.0)
    r,c=linear_sum_assignment(score,maximize=True)
    pairs={int(a):int(b) for a,b in zip(r,c) if matrix[a,b]>=threshold}
    return pairs,{a:float(matrix[a,b]) for a,b in pairs.items()}

def make_ground_truth(dataset,reviewed=None,reference_only=False):
    if not reviewed and not reference_only:
        raise ValueError('Accuracy needs --reviewed completed human-review JSONL, or explicit --reference-only for diagnostic scoring')
    ref_by_object={(r['image_id'],r['annotation_object_id']):r for r in dataset.refs}
    by_sample={r['sample_id']:r for r in dataset.refs}
    all_gt={};sample_to_key={}
    for image_id,graph in dataset.graphs.items():
        all_gt[image_id]=[]
        for ob in sorted(graph['objects'],key=lambda x:x['object_id']):
            if ob['label']!='worker':continue
            key=(image_id,ob['object_id']);ref=ref_by_object.get(key)
            sample=ref['sample_id'] if ref else f"unlabeled__{image_id}_object_{ob['object_id']}"
            item={'image_id':image_id,'object_id':ob['object_id'],'sample_id':sample,'bbox':ob['bbox_xyxy'],
                  'risk':ref['risk_level'] if ref else None,'label':ref['major_label'] if ref else None,'ignore':not bool(ref)}
            sample_to_key[sample]=(image_id,len(all_gt[image_id]));all_gt[image_id].append(item)
    if reviewed:
        rows=list(jsonlines(reviewed));review_ids=[r['sample_id'] for r in rows]
        if len(review_ids)!=len(set(review_ids)) or set(review_ids)!=set(sample_to_key):
            raise ValueError('Review file must contain all 2010 unique sample IDs, including explicit exclusions for unlabeled workers')
        for row in rows:
            image_id,index=sample_to_key[row['sample_id']];target=all_gt[image_id][index]
            if row.get('image_id')!=image_id or row.get('worker_bbox_xyxy')!=target['bbox']:raise ValueError('Review geometry/identity mismatch')
            if not str(row.get('reviewer') or '').strip():raise ValueError('Every review row needs a reviewer')
            decision=row.get('decision')
            if decision=='exclude':
                if not str(row.get('exclude_reason') or '').strip():raise ValueError('Excluded rows need a reason')
                target.update(ignore=True,risk=None,label=None)
            elif decision=='confirm':
                if target['ignore']:raise ValueError('Cannot confirm a worker that has no original risk label; correct or exclude it')
                for key,field in [('risk','reviewed_risk_level'),('label','reviewed_major_label')]:
                    if row.get(field) is not None and row[field]!=target[key]:raise ValueError('Use decision=correct for changed labels')
            elif decision=='correct':
                risk=row.get('reviewed_risk_level');label=row.get('reviewed_major_label')
                if risk not in {'safe','unsafe'} or label not in dataset.labels or (risk=='safe')!=(label=='safe'):
                    raise ValueError('Invalid corrected risk/major label')
                target.update(ignore=False,risk=risk,label=label)
            else:raise ValueError('Every row needs decision confirm/correct/exclude; unfinished templates cannot count as human reviewed')
    return all_gt,{'reference_scope':'human_reviewed' if reviewed else 'policy_reference_diagnostic',
        'review_sha256':sha256(reviewed) if reviewed else None,'human_reviewed':bool(reviewed),
        'weights_training_exposure_independence':'not certified by this tool'}

def normalize_predictions(payload,labels):
    hazards=payload['hazards']['workerResults'];by_worker={};issues=[]
    for h in hazards:
        key=h['workerObjectId']
        if key in by_worker:raise ValueError('Multiple hazard rows for the same predicted worker')
        by_worker[key]=h
    pred=[]
    worker_ids=set()
    for ob in sorted(payload['objects'],key=lambda x:(x['objectIndex'],x['id'])):
        if ob['labelName'] not in {'worker','person'}:continue
        worker_ids.add(ob['id']);box=ob['bbox']
        if len(box)!=4 or not all(finite(v) for v in box) or box[2]<=box[0] or box[3]<=box[1]:raise ValueError('Invalid predicted worker box')
        h=by_worker.get(ob['id']);label=h.get('predMajorLabel') if h else None
        if label not in labels:
            issues.append({'object_id':ob['id'],'issue':'missing_or_invalid_hazard_label'});label=None
        pred.append({'object_id':ob['id'],'object_index':ob['objectIndex'],'bbox':box,'label':label,
            'risk':None if label is None else ('safe' if label=='safe' else 'unsafe')})
    if set(by_worker)-worker_ids:raise ValueError('Hazard references a nonexistent/non-worker detected object')
    return pred,issues

def score_image(image_id,gt,pred,threshold=.5):
    pairs,overlaps=match_boxes(gt,pred,threshold);used=set(pairs.values());rows=[]
    counts=Counter({'TP':0,'FP':0,'FN':0,'eligible_workers':0,'all_worker_boxes':len(gt),'ignored_workers':0,
        'matched_all_workers':len(pairs),'matched_eligible_workers':0,'spurious_alarm_FP':0})
    classified=[]
    for gi,g in enumerate(gt):
        pi=pairs.get(gi);p=pred[pi] if pi is not None else None
        row={'image_id':image_id,'gt_sample_id':g['sample_id'],'gt_object_id':g['object_id'],
            'gt_risk':g['risk'],'gt_major_label':g['label'],'pred_object_id':p['object_id'] if p else None,
            'pred_risk':p['risk'] if p else None,'pred_major_label':p['label'] if p else None,'iou':overlaps.get(gi)}
        if g['ignore']:outcome='IGNORE';counts['ignored_workers']+=1
        else:
            counts['eligible_workers']+=1
            if p:counts['matched_eligible_workers']+=1
            if g['risk']=='unsafe':outcome='TP' if p and p['risk']=='unsafe' else 'FN'
            elif p and p['risk']=='unsafe':outcome='FP'
            elif not p:outcome='SAFE_WORKER_MISSED'
            elif p['risk'] is None:outcome='SAFE_RISK_OUTPUT_MISSING'
            else:outcome='SAFE_CORRECT'
            if p and p['label'] is not None:classified.append((g['label'],p['label']))
        row['outcome']=outcome;rows.append(row)
        if outcome in {'TP','FP','FN'}:counts[outcome]+=1
    ignored_boxes=[g['bbox'] for g in gt if g['ignore']]
    for pi,p in enumerate(pred):
        if pi in used:continue
        ignored=any(iou(p['bbox'],box)>=threshold for box in ignored_boxes)
        outcome='IGNORE_PREDICTION' if ignored else ('FP_SPURIOUS_ALARM' if p['risk']=='unsafe' else 'UNMATCHED_NO_ALARM')
        if outcome=='FP_SPURIOUS_ALARM':counts['FP']+=1;counts['spurious_alarm_FP']+=1
        rows.append({'image_id':image_id,'gt_sample_id':None,'gt_object_id':None,'gt_risk':None,
            'gt_major_label':None,'pred_object_id':p['object_id'],'pred_risk':p['risk'],
            'pred_major_label':p['label'],'iou':None,'outcome':outcome})
    return dict(counts),rows,classified

def metrics(counts):
    result=dict(counts);tp=counts.get('TP',0);fp=counts.get('FP',0);fn=counts.get('FN',0)
    result['precision_percent']=100*tp/(tp+fp) if tp+fp else None
    result['miss_rate_percent']=100*fn/(tp+fn) if tp+fn else None
    result['all_worker_detection_coverage_percent']=100*counts.get('matched_all_workers',0)/counts['all_worker_boxes'] if counts.get('all_worker_boxes') else None
    result['risk_worker_detection_coverage_percent']=100*counts.get('matched_eligible_workers',0)/counts['eligible_workers'] if counts.get('eligible_workers') else None
    return result

def classification_metrics(pairs,labels):
    names=list(labels);matrix=[[0]*len(names) for _ in names];index={v:i for i,v in enumerate(names)}
    for a,b in pairs:matrix[index[a]][index[b]]+=1
    f1=[]
    for i in range(len(names)):
        tp=matrix[i][i];fp=sum(row[i] for row in matrix)-tp;fn=sum(matrix[i])-tp
        f1.append(2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else 0)
    return {'scope':'valid classified one-to-one matched risk-reference workers only; not end-to-end accuracy',
        'labels':names,'confusion_matrix':matrix,'classified_matches':len(pairs),
        'matched_only_accuracy_percent':100*sum(matrix[i][i] for i in range(len(names)))/len(pairs) if pairs else None,
        'matched_only_macro_f1_percent':100*sum(f1)/len(names),'per_class_f1_percent':dict(zip(names,[100*x for x in f1]))}
