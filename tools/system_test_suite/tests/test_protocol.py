from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import requests
from system_tests.client import Client,ApiError,unpack
from system_tests.common import Journal
from system_tests.benchmark import run_round
from system_tests.resources import ResourceSampler

class Handler(BaseHTTPRequestHandler):
    lock=threading.Lock();tasks={};next_id=0;active=0;maximum_active=0
    def log_message(self,*args):pass
    def send(self,data):
        payload=json.dumps(data).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(payload)));self.end_headers();self.wfile.write(payload)
    def do_POST(self):
        length=int(self.headers.get('Content-Length','0'));body=json.loads(self.rfile.read(length) or '{}')
        with Handler.lock:
            if Handler.active>=2:self.send({'code':429,'msg':'queue full'});return
            Handler.next_id+=1;tid=Handler.next_id;Handler.active+=1;Handler.maximum_active=max(Handler.maximum_active,Handler.active)
            Handler.tasks[tid]={'id':tid,'status':'pending','taskName':body['taskName']}
        def complete():
            time.sleep(.08)
            with Handler.lock:Handler.tasks[tid]['status']='completed';Handler.active-=1
        threading.Thread(target=complete,daemon=True).start()
        self.send({'code':200,'data':{'task':{'id':tid,'status':'pending'}}})
    def do_GET(self):
        tid=int(self.path.rsplit('/',1)[1])
        with Handler.lock:task=dict(Handler.tasks[tid])
        self.send({'code':200,'data':{'task':task,'stageRuns':[]}})

class ProtocolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.url=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):cls.server.shutdown();cls.server.server_close();cls.thread.join()
    def setUp(self):
        Handler.active=0;Handler.tasks={};Handler.next_id=0;Handler.maximum_active=0
    def test_http_200_with_business_429_is_failure(self):
        r=requests.Response();r.status_code=200;r._content=b'{"code":429,"msg":"full"}'
        with self.assertRaises(ApiError) as cm:unpack(r)
        self.assertEqual(cm.exception.code,429);self.assertEqual(cm.exception.http,200)
    def test_completion_wait_is_longer_than_enqueue_ack(self):
        c=Client(self.url,poll=.005,task_timeout=3)
        row,_=c.run_task('x',1,'test')
        self.assertEqual(row['status'],'completed');self.assertGreaterEqual(row['latency_s'],.07)
        self.assertGreater(row['latency_s'],row['ack_latency_s'])
    def test_closed_loop_respects_inflight_limit(self):
        c=Client(self.url,poll=.005,task_timeout=3)
        ids=['a','b','c','d'];c.mapping={i:{'server_image_id':n+1} for n,i in enumerate(ids)}
        class D:batch_by_image={i:1 for i in ids}
        with tempfile.TemporaryDirectory() as tmp:
            rows,summary=run_round(c,D(),ids,2,'test',Journal(Path(tmp)/'requests.jsonl'),'measure')
        self.assertEqual(summary['completed'],4);self.assertEqual(summary['rejected'],0);self.assertLessEqual(Handler.maximum_active,2)
        self.assertTrue(summary['reconciliation']['terminal'])
    def test_overload_is_not_counted_as_completed(self):
        c=Client(self.url,poll=.005,task_timeout=3)
        with ThreadPoolExecutor(max_workers=5) as pool:rows=list(pool.map(lambda n:c.run_task(str(n),1,'overload')[0],range(5)))
        self.assertEqual(sum(r['status']=='completed' for r in rows),2)
        self.assertEqual(sum(r['status']=='rejected' for r in rows),3)
    def test_missing_gpu_is_null_not_zero(self):
        with tempfile.TemporaryDirectory() as tmp,patch('system_tests.resources.shutil.which',return_value=None):
            sampler=ResourceSampler(Path(tmp)/'resources.jsonl',[os.getpid()]);sampler.start_time=time.perf_counter();sampler.sample()
            self.assertIsNone(sampler.samples[0]['gpu_util_percent']);self.assertIsNone(sampler.samples[0]['gpu_memory_used_mib'])
            self.assertGreater(sampler.samples[0]['backend_rss_bytes'],0)

if __name__=='__main__':unittest.main()
