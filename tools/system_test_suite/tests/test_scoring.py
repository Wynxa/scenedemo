import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from system_tests.scoring import score_image,metrics,normalize_predictions,make_ground_truth

def gt(n,box,risk='unsafe',ignore=False):return {'object_id':n,'sample_id':str(n),'bbox':box,'risk':None if ignore else risk,'label':None if ignore else ('safe' if risk=='safe' else 'work_unsafe'),'ignore':ignore}
def pred(n,box,risk='unsafe'):return {'object_id':n,'bbox':box,'risk':risk,'label':'safe' if risk=='safe' else 'work_unsafe'}

class ScoringTests(unittest.TestCase):
    def test_global_matching_avoids_greedy_false_miss(self):
        truth=[gt(1,[0,0,10,10]),gt(2,[4,0,14,10])]
        predictions=[pred(11,[1,0,11,10]),pred(12,[-1,0,9,10])]
        counts,rows,_=score_image('x',truth,predictions)
        self.assertEqual((counts['TP'],counts['FP'],counts['FN']),(2,0,0))
    def test_unlabeled_worker_and_duplicate_overlap_are_ignored(self):
        truth=[gt(1,[0,0,10,10]),gt(2,[20,0,30,10],ignore=True)]
        predictions=[pred(11,[0,0,10,10]),pred(12,[20,0,30,10]),pred(13,[20.1,0,30.1,10])]
        counts,rows,_=score_image('x',truth,predictions)
        self.assertEqual((counts['TP'],counts['FP'],counts['FN']),(1,0,0))
        self.assertEqual({r['outcome'] for r in rows},{'TP','IGNORE','IGNORE_PREDICTION'})
    def test_missed_unsafe_is_fn_and_missed_safe_is_not_fake_tn(self):
        counts,rows,_=score_image('x',[gt(1,[0,0,10,10]),gt(2,[20,0,30,10],'safe')],[])
        self.assertEqual(counts['FN'],1)
        self.assertIn('SAFE_WORKER_MISSED',[r['outcome'] for r in rows]);self.assertNotIn('TN',[r['outcome'] for r in rows])
        self.assertIsNone(metrics(counts)['precision_percent']);self.assertEqual(metrics(counts)['miss_rate_percent'],100)
    def test_spurious_and_safe_worker_alarms_both_count(self):
        counts,_,_=score_image('x',[gt(1,[0,0,10,10],'safe')],[pred(11,[0,0,10,10]),pred(12,[30,30,40,40])])
        self.assertEqual(counts['FP'],2);self.assertEqual(counts['spurious_alarm_FP'],1)
    def test_unreported_hazard_is_not_silently_safe(self):
        p={'objects':[{'id':1,'objectIndex':0,'labelName':'worker','bbox':[0,0,10,10]}],'hazards':{'workerResults':[]}}
        predictions,issues=normalize_predictions(p,['safe','work_unsafe'])
        self.assertIsNone(predictions[0]['risk']);self.assertEqual(len(issues),1)
        counts,_,_=score_image('x',[gt(1,[0,0,10,10])],predictions);self.assertEqual(counts['FN'],1)
    def test_pooled_counts_not_mean_of_percentages(self):
        self.assertAlmostEqual(metrics({'TP':9+1,'FP':1+9,'FN':2})['precision_percent'],50)
    def review_fixture(self):
        return SimpleNamespace(refs=[{'image_id':'x','annotation_object_id':1,'sample_id':'s1','risk_level':'unsafe','major_label':'work_unsafe'}],
            graphs={'x':{'objects':[{'object_id':1,'label':'worker','bbox_xyxy':[0,0,10,10]}, {'object_id':2,'label':'worker','bbox_xyxy':[20,0,30,10]}]}},labels={'work_unsafe':0,'safe':1})
    def test_accuracy_requires_explicit_diagnostic_or_complete_review(self):
        with self.assertRaises(ValueError):make_ground_truth(self.review_fixture())
        truth,scope=make_ground_truth(self.review_fixture(),reference_only=True)
        self.assertFalse(scope['human_reviewed']);self.assertTrue(truth['x'][1]['ignore'])
    def test_unfinished_review_and_unknown_confirmation_are_rejected(self):
        ds=self.review_fixture();rows=[{'sample_id':'s1','image_id':'x','worker_bbox_xyxy':[0,0,10,10],'reviewer':'A','decision':'confirm'},
            {'sample_id':'unlabeled__x_object_2','image_id':'x','worker_bbox_xyxy':[20,0,30,10],'reviewer':'A','decision':'confirm'}]
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'review.jsonl';p.write_text('\n'.join(json.dumps(r) for r in rows))
            with self.assertRaises(ValueError):make_ground_truth(ds,p)
            rows[1].update(decision='exclude',exclude_reason='no reliable visual evidence');p.write_text('\n'.join(json.dumps(r) for r in rows))
            truth,scope=make_ground_truth(ds,p);self.assertTrue(scope['human_reviewed']);self.assertTrue(truth['x'][1]['ignore'])

if __name__=='__main__':unittest.main()
