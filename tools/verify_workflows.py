"""Exercise real models and HTTP handlers using a disposable database and rules."""
from pathlib import Path
import argparse
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import traceback

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--resume-video',action='store_true',help='Resume the video check after other checks have passed')
    args=parser.parse_args()
    work=args.output_dir.resolve();work.mkdir(parents=True,exist_ok=True)
    os.environ.update(DATABASE_URL='sqlite:///'+(work/'integration.sqlite').as_posix(),
        AUTO_SYNC_DB_COLUMNS='false', RULES_ROOT=str(work/'rules'))
    from app.services.algorithm_runtime import load_algorithm_runtime_config
    runtime=load_algorithm_runtime_config().raw
    rules=work/'rules'
    shutil.copytree(ROOT/'backend/resources/hazard_reasoning/rules',rules,dirs_exist_ok=True)
    runtime['hazard_reasoning']['runtime_config']['paths']['context_policy']=str(rules/'active/hazard_context_policies.json')
    runtime_path=work/'runtime.json';runtime_path.write_text(json.dumps(runtime),encoding='utf-8')
    os.environ.update(DATABASE_URL='sqlite:///'+(work/'integration.sqlite').as_posix(),
        AUTO_SYNC_DB_COLUMNS='false', ALGORITHM_RUNTIME_CONFIG=str(runtime_path), RULES_ROOT=str(rules))
    with socket.socket() as probe:
        probe.bind(('127.0.0.1',0));ner_port=probe.getsockname()[1]
    os.environ['RULE_EXTRACTION_URL']=f'http://127.0.0.1:{ner_port}'
    env=os.environ.copy();env.update(RULE_EXTRACTION_PORT=str(ner_port),OMP_NUM_THREADS='2',MKL_NUM_THREADS='2',PYTHONIOENCODING='utf-8')
    print('LOADING_TORCH',flush=True)
    import torch
    torch.set_num_threads(4)
    print('TORCH_READY',flush=True)
    ner = None
    ner_log = None
    if not args.resume_video:
        ner_log=(work/'ner.log').open('w',encoding='utf-8')
        entry="import runpy; runpy.run_module('app.api',run_name='__main__')"
        ner=subprocess.Popen([sys.executable,'-u','-c',entry],cwd=ROOT/'backend/algorithms/rule_extraction_service',
            env=env,stdout=ner_log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    prior=work/'results.json'
    results=json.loads(prior.read_text(encoding='utf-8')) if args.resume_video and prior.exists() else {}
    for key in ['ok','error','traceback']:results.pop(key,None)
    try:
        if not args.resume_video:
            import requests
            deadline=time.monotonic()+600
            next_status=time.monotonic()+30
            while True:
                if ner.poll() is not None:raise RuntimeError('NER service exited; see ner.log')
                try:
                    state=requests.get(os.environ['RULE_EXTRACTION_URL']+'/health',timeout=3).json()
                    if state['status']=='error':raise RuntimeError('NER load: '+str(state['error']))
                    if state['model_loaded']:break
                except requests.RequestException:pass
                if time.monotonic()>deadline:raise TimeoutError('NER model startup timed out')
                if time.monotonic()>next_status:
                    print('NER_LOADING (see ner.log)',flush=True);next_status=time.monotonic()+30
                time.sleep(1)
            results['ner_startup']=state
            print('NER_READY',flush=True)
        import torch
        torch.set_num_threads(4)
        from app import create_app
        app=create_app();app.config.update(TESTING=True,VIDEO_MIN_FRAMES=2,VIDEO_MAX_FRAMES=2)
        client=app.test_client()
        headers={}

        def call(method,path,**kwargs):
            response=getattr(client,method)(path,headers=headers,**kwargs)
            payload=response.get_json()
            assert response.status_code<400,(path,response.status_code)
            assert payload and payload.get('code',200)==200,(path,payload)
            return payload

        call('post','/api/auth/register',json={'username':'workflow_'+str(time.time_ns()),'password':'Workflow-Test-Only','realName':'Runtime verification'})
        # Use a seeded account only in this disposable database.
        login=call('post','/api/auth/login',json={'username':'admin','password':'admin123'})
        headers['Authorization']='Bearer '+login['data']['token']
        for path in ['/api/health','/api/auth/userinfo','/api/image/list','/api/model/list','/api/rule/list',
                     '/api/dashboard/stats','/api/dashboard/charts/behavior-dist','/api/dashboard/charts/entity-dist']:
            call('get',path)
        results['authentication_and_lists']=True
        print('AUTH_AND_LISTS_PASS',flush=True)

        if not args.resume_video:
            clause='进入施工现场必须正确佩戴安全帽。'
            entities=call('post','/api/rule-source/ner',json={'text':clause})['data']['entities']
            assert entities and all(clause[e['start']:e['end']+1]==e['text'] for e in entities)
            document='6.1.1 '+clause+'\n6.1.2 作业人员必须穿戴反光背心。'
            upload=call('post','/api/rule-source/upload-document',data={'file':(io.BytesIO(document.encode('utf-8')),'clauses.txt')},content_type='multipart/form-data')['data']
            batch=call('post','/api/rule-source/ner-batch',json={'sessionId':upload['sessionId']})['data']
            assert batch['errorCount']==0 and batch['total']>0,batch
            composed=call('post','/api/rule-source/compose-batch',json={'sessionId':upload['sessionId']})['data']
            policy=composed['policy']
            validated=call('post','/api/rule-source/validate',json={'policy':policy})['data']
            assert validated['valid'],validated
            publish=call('post','/api/rule-source/publish',json={'policy':policy,'note':'isolated workflow verification'})['data']
            assert publish.get('published'),publish
            from app.services import rule_publish_service
            versions=rule_publish_service.list_versions();assert versions
            rule_publish_service.rollback(versions[0]['name'])
            results['rules']={'entities':entities,'clauses':batch['total'],'compiled':composed['compiledCount'],'publish':publish,'rollback':True}
            print('RULE_DOCUMENT_NER_COMPILE_PUBLISH_ROLLBACK_PASS',flush=True)

            with args.image.open('rb') as stream:
                image=call('post','/api/image/upload',data={'file':(stream,args.image.name)},content_type='multipart/form-data')['data']

            def wait_task(task_id):
                deadline=time.monotonic()+300
                while time.monotonic()<deadline:
                    data=call('get',f'/api/infer/task/{task_id}')['data']
                    task=data.get('task',data)
                    if task['status']=='completed':return data
                    if task['status']=='failed':raise AssertionError(task)
                    time.sleep(.5)
                raise TimeoutError('Inference task timed out')

            full=call('post','/api/infer/pipeline/run',json={'imageId':image['id']})['data']['task']
            wait_task(full['id'])
            for suffix in ['objects','scene-graph','hazards']:
                call('get',f"/api/infer/task/{full['id']}/{suffix}")
            results['full_image_pipeline']={'task_id':full['id'],'completed':True}
            from app.services.algorithm_adapters import get_algorithm_adapters
            adapter=get_algorithm_adapters()
            load=adapter._scene_graph_runner.describe_runtime()
            results['r3_loading']={key:load[key] for key in ['predictor','geometry_enabled','backbone_load_summary','relation_head_load_summary']}
            # Verify that publication invalidates the actual hazard module's policy cache.
            from services.hazard_reasoning_service.app.modules.context_config import load_context_config
            load_context_config(str(rules/'active/hazard_context_policies.json'))
            cleared=rule_publish_service.publish(rule_publish_service.get_active(),note='cache verification')['cache_cleared']
            assert any('hazard_reasoning_service' in name for name in cleared),cleared
            results['rule_cache_invalidation']=cleared

            results['partial_pipelines']={}
            for mode in ['detector_only','scene_graph_only','reasoning_only']:
                task=call('post','/api/detection/task',json={'imageId':image['id'],'pipelineType':mode,'runNow':True})['data']
                wait_task(task['id']);results['partial_pipelines'][mode]=True
            for objects in [[],[{'object_id':0,'label_id':11,'label':'worker','bbox':[0,0,100,100],'score':1.0}]]:
                scene=adapter.run_scene_graph(str(args.image), 'empty_contract',objects)
                assert not scene['relationships']
                adapter.run_hazard_reasoning(scene)
            results['empty_and_single_object']=True
            with args.image.open('rb') as stream:
                call('post','/api/detection/single',data={'file':(stream,args.image.name)},content_type='multipart/form-data')
            report=call('post','/api/report/generate',json={'taskId':full['id']})['data']
            assert client.get(f"/api/report/{report['id']}/download",headers=headers).status_code==200
            results['report_download']=True
            print('IMAGE_PARTIAL_STAGES_QUICK_DETECTION_REPORT_PASS',flush=True)

        import cv2
        frame=cv2.imread(str(args.image));frame=cv2.resize(frame,(800,600))
        video_path=work/'sample.avi'
        writer=cv2.VideoWriter(str(video_path),cv2.VideoWriter_fourcc(*'MJPG'),1.0,(800,600))
        assert writer.isOpened()
        writer.write(frame);writer.write(frame);writer.release()
        with video_path.open('rb') as stream:
            video=call('post','/api/video/upload',data={'file':(stream,'sample.avi')},content_type='multipart/form-data')['data']
        vid=video['id'];call('post',f'/api/video/{vid}/extract',json={'sampleFps':1})
        deadline=time.monotonic()+300
        while time.monotonic()<deadline:
            row=call('get',f'/api/video/{vid}')['data']['video']
            if row['status']=='failed':raise AssertionError(row)
            if row.get('extractedCount',0)==2 and row['status']=='extracted':break
            time.sleep(.5)
        else:raise TimeoutError('Video extraction timed out')
        from app.services import video_pipeline_service
        from app.api.video import _video_progress
        from app.models.video import VideoAsset
        from app.extensions import db
        with app.app_context():
            asset=db.session.get(VideoAsset,vid)
            lock=video_pipeline_service._lock_for(vid)
            lock.acquire()
            try:
                asset.status='inferring';db.session.commit()
                assert _video_progress(asset)['video']['status']=='inferring'
            finally:
                asset.status='extracted';db.session.commit();lock.release()
        frames=call('get',f'/api/video/{vid}/frames')['data']['frames']
        assert len(frames)==2
        for index,selected in enumerate(frames):
            call('post',f'/api/video/{vid}/infer',json={'frameIds':[selected['id']]})
            deadline=time.monotonic()+300
            while time.monotonic()<deadline:
                current=call('get',f'/api/video/{vid}/frames')['data']
                states={row['id']:row for row in current['frames']}
                if states[selected['id']]['taskStatus']=='failed':raise AssertionError(current)
                if states[selected['id']]['taskStatus']=='completed' and not video_pipeline_service.is_busy(vid):break
                time.sleep(.5)
            else:raise TimeoutError('Selected video frame inference timed out')
            if index==0:
                assert states[frames[1]['id']]['inferenceTaskId'] is None
                assert current['video']['status']=='extracted'
        assert call('get',f'/api/video/{vid}')['data']['video']['status']=='completed'
        call('get',f'/api/video/{vid}/worker-report')
        results['video']={'id':vid,'completed':True,'frames':2,'frame_selection_respected':True,'resume':True,'busy_state_preserved':True}
        print('VIDEO_FRAME_PIPELINE_PASS',flush=True)
        results['ok']=True
    except Exception as exc:
        results.update(ok=False,error=str(exc),traceback=traceback.format_exc())
        print('WORKFLOW_FAILURE',type(exc).__name__,str(exc)[:600],flush=True)
    finally:
        if ner is not None:
            ner.terminate()
            try:ner.wait(timeout=10)
            except subprocess.TimeoutExpired:ner.kill();ner.wait()
        if ner_log is not None:ner_log.close()
        (work/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    return 0 if results.get('ok') else 1


if __name__=='__main__':raise SystemExit(main())
