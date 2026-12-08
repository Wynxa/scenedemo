from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import math
import time
import zipfile
import requests
from .client import ApiError, unpack
from .common import dump, Journal, finite, now, csv_rows

class Blocked(RuntimeError):pass

class FunctionalSuite:
    def __init__(self,client,dataset,out,args):
        self.client=client;self.data=dataset;self.out=out;self.args=args
        self.specs={r['id']:r for r in dataset.specs};self.cache={};self.video=None;self.first_tasks={}
        self.records=Journal(out/'requests.jsonl');self.details={}
        self.unresolved=False
    def image_ids(self,case):return [self.data.image_id(s) for s in self.specs[case].get('images',[])]
    def pipeline(self,image_id):
        if image_id not in self.cache:
            server_id=self.client.upload(self.data,image_id)
            row,snapshot=self.client.run_task(image_id,server_id,self.args.run_tag+'-fn')
            row.update(phase='functional',batch=self.data.batch_by_image[image_id]);self.records.append(row)
            if row['status']!='completed':
                if row['task_status'] not in {'failed','cancelled'} and row['status']!='rejected':
                    status=self.client.reconcile([row],timeout=self.client.task_timeout)
                    self.unresolved=not status['terminal'];dump(self.out/'unresolved.json',status)
                raise AssertionError(f"Task {row.get('task_id')} did not complete: {row['status']} {row.get('error')}")
            result={'request':row,'snapshot':snapshot,'prediction':self.client.predictions(row['task_id'])}
            dump(self.out/'predictions'/f'{image_id}.json',result);self.cache[image_id]=result
        return self.cache[image_id]
    def wait_video(self,video_id,predicate):
        deadline=time.perf_counter()+self.client.task_timeout
        while True:
            data=self.client.call('GET',f'/api/video/{video_id}')['data']
            if data['video']['status']=='failed' or data.get('failed',0):raise AssertionError('Video processing failed: '+str(data))
            if predicate(data):return data
            if time.perf_counter()>=deadline:raise TimeoutError('Video task timed out')
            time.sleep(max(.1,self.client.poll))
    def frames(self):return self.client.call('GET',f"/api/video/{self.video['id']}/frames")['data']['frames']
    def F01(self):
        path=self.data.image_path(self.image_ids('F01')[0])
        with path.open('rb') as f:r=self.client.raw('POST','/api/image/upload',auth=False,files={'file':(path.name,f,'image/jpeg')})
        try:unpack(r)
        except ApiError as exc:
            assert exc.code in {401,403} or exc.http in {401,403};return {'http_status':r.status_code,'business_code':exc.code}
        raise AssertionError('Unauthenticated upload was accepted')
    def F02(self):
        image_id=self.image_ids('F02')[0];server_id=self.client.upload(self.data,image_id)
        item=self.client.call('GET',f'/api/image/{server_id}')['data']
        response=self.client.raw('GET',item['fileUrl']);response.raise_for_status()
        assert hashlib.sha256(response.content).hexdigest()==self.data.images[image_id]['sha256']
        return {'image_id':image_id,'server_image_id':server_id,'download_sha256_match':True}
    def F03(self):
        tasks=[]
        for image_id in self.image_ids('F03'):
            result=self.pipeline(image_id);snapshot=result['snapshot']
            assert snapshot['task']['status']=='completed'
            stages={r['stageName']:r['status'] for r in snapshot['stageRuns']}
            assert all(stages.get(k)=='completed' for k in ['detector','scene_graph','reasoning']),stages
            tasks.append(result['request']['task_id'])
        return {'completed_task_ids':tasks,'ground_truth_was_not_supplied':True}
    def F04(self):
        result=self.pipeline(self.image_ids('F04')[0]);objects=result['prediction']['objects']
        if not objects:raise Blocked('Detector returned no objects; box-contract checks could not be exercised')
        source=self.data.images[self.image_ids('F04')[0]]
        for o in objects:
            assert o['labelName'] and len(o['bbox'])==4 and all(finite(v) for v in o['bbox'])
            x1,y1,x2,y2=o['bbox'];assert x2>x1 and y2>y1 and min(x1,y1)>=-1
            assert x2<=source['width']+1 and y2<=source['height']+1
            assert finite(o['score']) and 0<=o['score']<=1
        return {'object_count':len(objects)}
    def F05(self):
        observed=[]
        for image_id in self.image_ids('F05'):
            result=self.pipeline(image_id);pred=result['prediction'];ids={o['id'] for o in pred['objects']}
            for rel in pred['relationships']:
                assert rel['subjectObjectId'] in ids and rel['objectObjectId'] in ids
                assert rel['subjectObjectId']!=rel['objectObjectId'] and finite(rel['score'])
            stage=next(r for r in result['snapshot']['stageRuns'] if r['stageName']=='scene_graph')
            meta=stage['outputJson'].get('meta',{})
            if meta.get('status')=='insufficient_objects':continue
            assert meta.get('geometry_enabled') is True,meta
            assert meta.get('predictor')=='PENET_HTCL_GEOMETRY',meta
            observed.append({'image_id':image_id,'meta':meta})
        if not observed:raise Blocked('All selected predictions had fewer than two objects; geometry execution not observable')
        return {'geometry_observations':observed}
    def F06(self):
        count=0;predicted_labels=set()
        for image_id in self.image_ids('F06'):
            pred=self.pipeline(image_id)['prediction'];workers={o['id'] for o in pred['objects'] if o['labelName'] in {'worker','person'}}
            rows=pred['hazards']['workerResults'];returned=[h['workerObjectId'] for h in rows]
            assert len(set(returned))==len(returned) and set(returned)==workers,('Missing/duplicate hazard output',image_id)
            for h in rows:
                assert h['predMajorLabel'] in self.data.labels and finite(h['predScore'])
                predicted_labels.add(h['predMajorLabel']);count+=1
            summary=pred['hazards']['imageLevelResult']
            unsafe=sum(h['predMajorLabel']!='safe' for h in rows)
            assert summary is not None and summary['unsafeWorkerCount']==unsafe
            assert bool(summary['hasUnsafeBehavior'])==bool(unsafe)
        if not count:raise Blocked('No worker prediction was produced; risk-output contract cannot be observed')
        return {'worker_outputs_checked':count,'observed_labels':sorted(predicted_labels),
            'note':'Six reference categories are inputs, not an assertion that the model predicts all six correctly; accuracy is scored separately'}
    def F07(self):
        result=self.pipeline(self.image_ids('F07')[0]);task_id=result['request']['task_id'];pred=result['prediction']
        report=self.client.call('POST','/api/report/generate',json={'taskId':task_id})['data']
        data=self.client.call('GET',f"/api/report/{report['id']}")['data']
        assert data['task']['id']==task_id
        assert {r['id'] for r in data['objects']}=={r['id'] for r in pred['objects']}
        assert {r['id'] for r in data['relations']}=={r['id'] for r in pred['relationships']}
        assert {r['id'] for r in data['hazards']}=={r['id'] for r in pred['hazards']['workerResults']}
        response=self.client.raw('GET',f"/api/report/{report['id']}/download");response.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(response.content)) as z:assert 'xl/workbook.xml' in z.namelist()
        from openpyxl import load_workbook
        book=load_workbook(io.BytesIO(response.content),read_only=True,data_only=True)
        sheet=book['检测报告'];content=data['report']['content']
        assert content['summary']['totalWorkersDetected']==len(pred['hazards']['workerResults'])
        assert content['summary']['unsafeBehaviorCount']==pred['hazards']['imageLevelResult']['unsafeWorkerCount'],'Report alarm count differs from the pipeline image summary'
        assert sheet['B3'].value==content['meta']['taskName']
        assert sheet['B5'].value==content['summary']['totalWorkersDetected']
        assert sheet['B6'].value==content['summary']['unsafeBehaviorCount']
        book.close()
        path=self.out/'evidence'/f"report_{report['id']}.xlsx";path.parent.mkdir(exist_ok=True);path.write_bytes(response.content)
        return {'report_id':report['id'],'task_id':task_id,'xlsx':str(path)}
    def F08(self):
        if self.video:return {'video_id':self.video['id'],'reused_within_suite':True}
        path=self.data.path(self.specs['F08']['video'])
        with path.open('rb') as f:self.video=self.client.call('POST','/api/video/upload',files={'file':(path.name,f,'video/x-msvideo')})['data']
        assert self.video['totalFrameCount']==20 and self.video['fps']==1
        self.client.call('POST',f"/api/video/{self.video['id']}/extract",json={'sampleFps':1})
        final=self.wait_video(self.video['id'],lambda d:d['video']['extractedCount']==20 and d['video']['status']=='extracted')
        frames=self.frames();assert len(frames)==20
        assert len({f['frameIndex'] for f in frames})==20
        dump(self.out/'evidence/video_map.json',{'source_mapping':'functional/video_frames.json','video':final,'frames':frames})
        return {'video_id':self.video['id'],'extracted':20}
    def F09(self):
        self.F08()
        if self.first_tasks:return {'already_selected':True}
        frames=sorted(self.frames(),key=lambda f:f['frameIndex']);chosen=[f['id'] for f in frames[:3]]
        self.client.call('POST',f"/api/video/{self.video['id']}/infer",json={'frameIds':chosen})
        self.wait_video(self.video['id'],lambda d:d['completed']==3 and d['video']['status']=='extracted')
        current=self.frames()
        for f in current:
            if f['id'] in chosen:
                assert f['frameStatus']=='completed' and f['inferenceTaskId'];self.first_tasks[f['id']]=f['inferenceTaskId']
            else:assert f['frameStatus']!='completed' and not f['inferenceTaskId']
        return {'selected_frame_ids':chosen,'unselected_untouched':17}
    def F10(self):
        self.F09();frames=self.frames();remaining=[f['id'] for f in frames if f['id'] not in self.first_tasks]
        assert len(remaining)==17
        self.client.call('POST',f"/api/video/{self.video['id']}/infer",json={'frameIds':remaining})
        observed_busy=False
        for _ in range(3):
            state=self.client.call('GET',f"/api/video/{self.video['id']}")['data']
            if state['video']['status']=='inferring':observed_busy=True
            if state.get('running') and state['video']['status']!='inferring':raise AssertionError('GET reset active inferring status')
        rejected_busy=False
        if observed_busy:
            try:self.client.call('POST',f"/api/video/{self.video['id']}/infer",json={'frameIds':remaining})
            except ApiError as exc:assert exc.code==409 or exc.http==409;rejected_busy=True
            else:raise AssertionError('Duplicate active video batch was not rejected')
        final=self.wait_video(self.video['id'],lambda d:d['completed']==20 and d['video']['status']=='completed')
        for f in self.frames():
            if f['id'] in self.first_tasks:assert f['inferenceTaskId']==self.first_tasks[f['id']]
        if not observed_busy:raise Blocked('Resume completed but the batch finished before busy-state sampling; retry this subcheck with more load')
        return {'completed':20,'original_first_task_ids_preserved':True,'busy_rejection_observed':rejected_busy}
    def F11(self):
        details=[];defects=[]
        for name in self.specs['F11']['files']:
            path=self.data.path(name)
            with path.open('rb') as f:response=self.client.raw('POST','/api/image/upload',files={'file':(path.name,f,'application/octet-stream')})
            try:body=unpack(response)
            except ApiError as exc:
                assert exc.code in {400,415,422} or exc.http in {400,415,422}
                details.append({'file':name,'rejected':True,'business_code':exc.code});continue
            defects.append({'file':name,'defect':'invalid file upload accepted','width':body.get('data',{}).get('width')})
            if path.suffix=='.jpg':
                row,_=self.client.run_task('derived_truncated',body['data']['id'],self.args.run_tag+'-invalid',timeout=self.client.task_timeout)
                row.update(phase='negative_fixture');self.records.append(row)
                details.append({'file':name,'task':row});assert row['task_status']=='failed','Corrupt image did not reach traceable failed status'
        dump(self.out/'evidence/F11.json',{'details':details,'defects':defects})
        assert not defects,str(defects)
        return {'invalid_inputs':details}
    def F12(self):
        image_id=self.image_ids('F12')[0];server_id=self.client.upload(self.data,image_id)
        prefix=self.args.run_tag+'-overload';attempts=[]
        def submit(number):
            name=f'{prefix}-{number}'
            r=self.client.raw('POST','/api/infer/pipeline/run',json={'imageId':server_id,'taskName':name})
            try:body=unpack(r);return {'name':name,'accepted':True,'task_id':body['data']['task']['id']}
            except ApiError as exc:return {'name':name,'accepted':False,'business_code':exc.code,'http_status':exc.http}
        with ThreadPoolExecutor(max_workers=self.args.overload_requests) as pool:attempts=list(pool.map(submit,range(self.args.overload_requests)))
        accepted=[{'task_id':r['task_id'],'task_status':'pending'} for r in attempts if r['accepted']]
        reconciled=self.client.reconcile(accepted,timeout=self.client.task_timeout)
        assert reconciled['terminal'],'Accepted overload tasks did not drain'
        rows=self.client.call('GET','/api/infer/task/list',params={'pageNum':1,'pageSize':100})['rows']
        rejected_names={r['name'] for r in attempts if not r['accepted']}
        orphan=[r for r in rows if r.get('taskName') in rejected_names and r['status']=='pending']
        dump(self.out/'evidence/F12.json',{'attempts':attempts,'reconciliation':reconciled,'rejected_pending_tasks':orphan})
        assert not orphan,f'Queue rejected {len(rejected_names)} calls but left {len(orphan)} pending database tasks'
        if not rejected_names:raise Blocked('No queue rejection observed; increase --overload-requests on the isolated test service')
        assert all(r.get('business_code')==429 or r.get('http_status')==429 for r in attempts if not r['accepted'])
        return {'accepted':len(accepted),'rejected':len(rejected_names),'orphan_pending_tasks':0}
    def run(self,cases):
        rows=[]
        for case in cases:
            started=time.perf_counter();row={'case_id':case,'name':self.specs[case]['name'],'started_at':now()}
            print(f'FUNCTIONAL {case} {row["name"]}',flush=True)
            try:
                if self.unresolved:raise Blocked('Earlier task is still unresolved; no new workload submitted')
                row.update(status='passed',details=getattr(self,case)())
            except Blocked as exc:row.update(status='blocked',error=str(exc))
            except Exception as exc:row.update(status='failed',error=type(exc).__name__+': '+str(exc))
            row['elapsed_s']=time.perf_counter()-started;rows.append(row)
            dump(self.out/'functional_results.json',{'cases':rows,'complete':False})
            print(f'{case}: {row["status"]}',flush=True)
        result={'command':'functional','complete':len(cases)==12,'cases':rows,
            'passed':sum(r['status']=='passed' for r in rows),'failed':sum(r['status']=='failed' for r in rows),
            'blocked':sum(r['status']=='blocked' for r in rows),'ok':all(r['status']=='passed' for r in rows)}
        dump(self.out/'functional_results.json',result);dump(self.out/'summary.json',result)
        csv_rows(self.out/'functional_cases.csv',[{k:r.get(k) for k in ['case_id','name','status','elapsed_s','error']} for r in rows])
        lines=['# 功能用例执行结果','',f"通过{result['passed']}项，失败{result['failed']}项，条件不足{result['blocked']}项。",'',
            '| 编号 | 用例 | 结果 | 耗时/s | 失败或阻塞原因 |','| --- | --- | --- | --- | --- |']
        for r in rows:
            error=str(r.get('error') or '').replace('|','\\|').replace('\n',' ')
            lines.append(f"| {r['case_id']} | {r['name']} | {r['status']} | {r['elapsed_s']:.2f} | {error} |")
        (self.out/'functional_cases.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
        return result
