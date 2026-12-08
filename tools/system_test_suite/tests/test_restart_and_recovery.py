from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch
from system_tests.client import Client
from system_tests.cold import run
from system_tests.common import Journal
from system_tests.benchmark import stability

class RecoveryTests(unittest.TestCase):
    def test_unknown_post_is_found_by_unique_name_without_retry(self):
        client=Client('http://127.0.0.1:1');records=[{'task_name':'unique-request','status':'network_error','task_id':None,'task_status':None}]
        with patch.object(client,'call',return_value={'rows':[{'id':17,'taskName':'unique-request'}],'total':1}) as lookup,patch.object(client,'snapshot',return_value={'task':{'status':'completed'}}):
            report=client.reconcile(records,timeout=.1)
        self.assertTrue(report['terminal']);self.assertEqual(records[0]['task_id'],17)
        self.assertEqual(lookup.call_args.args[0],'GET')
    def test_unresolved_unknown_post_is_not_assumed_absent(self):
        client=Client('http://127.0.0.1:1');records=[{'task_name':'unknown','status':'network_error','task_id':None}]
        with patch.object(client,'call',return_value={'rows':[],'total':0}):report=client.reconcile(records,timeout=.01)
        self.assertFalse(report['terminal']);self.assertEqual(report['unresolved_submission_names'],['unknown'])
    def test_explicit_restart_repeats_and_never_uses_shell(self):
        class C:
            base='http://127.0.0.1:1';task_timeout=1
            def upload(self,*a):return 1
            def health(self):return {'status':'ok'}
            def run_task(self,*a):return {'status':'completed','task_id':1,'latency_s':.2},{}
            def reconcile(self,*a,**kw):return {'terminal':True}
        class D:
            def order(self,*a):return ['x']
        args=SimpleNamespace(restart_command='systemctl restart my-test-backend',cold_rounds=3,restart_timeout=2,run_tag='cold',allow_cpu=True)
        with tempfile.TemporaryDirectory() as d,patch('system_tests.cold.subprocess.run') as command:
            result=run(C(),D(),Path(d),args)
        self.assertEqual(command.call_count,3)
        self.assertFalse(any(call.kwargs.get('shell',False) for call in command.call_args_list))
        self.assertFalse(result['completed_protocol'])
    def test_remote_target_cannot_restart_local_services(self):
        class C:base='https://example.test'
        with tempfile.TemporaryDirectory() as d,patch('system_tests.cold.subprocess.run') as command:
            with self.assertRaises(ValueError):run(C(),None,Path(d),SimpleNamespace())
        command.assert_not_called()
    def test_stability_stops_when_post_outcome_has_no_task_id(self):
        class C:
            task_timeout=.01
            mapping={'x':{'server_image_id':1}}
            submissions=0
            def prepare(self,*a):pass
            def run_task(self,*a):
                self.submissions+=1
                return {'image_id':'x','status':'network_error','task_status':None,'task_id':None,
                    'submit_monotonic_s':0,'result_visible_monotonic_s':1},{}
            def reconcile(self,*a,**kw):return {'terminal':False,'unresolved_submission_names':['unknown']}
        class D:
            batch_by_image={'x':1}
            def order(self,*a):return ['x']
        class Sampler:
            def __init__(self,*a,**kw):pass
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def summary(self,*a):return {'gpu_samples':0,'backend_rss_samples':0,'ner_rss_samples':0}
        args=SimpleNamespace(limit=1,warmup=0,run_tag='stable',duration=10,max_requests=3,gpu_index=0,
            sample_interval=1,allow_cpu=True)
        client=C()
        with tempfile.TemporaryDirectory() as d,patch('system_tests.benchmark.ResourceSampler',Sampler),patch('system_tests.benchmark.run_round',return_value=([],{'completed':0,'reconciliation':{'terminal':True}})):
            result=stability(client,D(),Path(d),args,([],[]))
        self.assertEqual(client.submissions,1)
        self.assertIn('Unresolved',result['abort_reason'])
        self.assertFalse(result['all_tasks_completed'])

if __name__=='__main__':unittest.main()
