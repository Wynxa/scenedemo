"""Optional post-fork test profiling; no endpoint, dataset injection or model replacement."""
from functools import wraps
import json
import threading
import time

def install():
    from app.services.algorithm_adapters import AlgorithmServiceAdapters
    from app.services.inference_queue import inference_queue
    from app.services.inference_service import InferenceOrchestrator
    if getattr(AlgorithmServiceAdapters,'_system_test_profile_installed',False):return
    state=threading.local();submitted={};lock=threading.Lock()
    original_submit=inference_queue.submit
    @wraps(original_submit)
    def submit(app,task_id):
        with lock:submitted[task_id]=time.perf_counter()
        try:accepted=original_submit(app,task_id)
        except BaseException:
            with lock:submitted.pop(task_id,None)
            raise
        if not accepted:
            with lock:submitted.pop(task_id,None)
        return accepted
    inference_queue.submit=submit
    original_execute=InferenceOrchestrator.execute_full_pipeline
    @wraps(original_execute)
    def execute(task):
        start=time.perf_counter()
        with lock:queued=submitted.pop(task.id,None)
        state.context={'started':start,'submitted':queued,'stages':{},'gpu_synchronized':{},'devices':{}}
        try:return original_execute(task)
        finally:state.context=None
    InferenceOrchestrator.execute_full_pipeline=staticmethod(execute)
    for name,section in [('run_detector','detector'),('run_scene_graph','scene_graph'),('run_hazard_reasoning','hazard_reasoning')]:
        original=getattr(AlgorithmServiceAdapters,name)
        def factory(old,key):
            @wraps(old)
            def timed(adapter,*args,**kwargs):
                import torch
                runtime=getattr(adapter.runtime,key)['runtime_config'];device=runtime.get('device','cpu')
                sync=str(device).startswith('cuda') and torch.cuda.is_available()
                if sync:torch.cuda.synchronize(device)
                start=time.perf_counter()
                try:return old(adapter,*args,**kwargs)
                finally:
                    if sync:torch.cuda.synchronize(device)
                    context=getattr(state,'context',None)
                    if context is not None:
                        context['stages'][key]=time.perf_counter()-start;context['gpu_synchronized'][key]=sync
                        context['devices'][key]=str(device)
            return timed
        setattr(AlgorithmServiceAdapters,name,factory(original,section))
    original_update=InferenceOrchestrator.update_task_status
    @wraps(original_update)
    def update(task,**kwargs):
        context=getattr(state,'context',None)
        if kwargs.get('status')=='completed' and context:
            end=time.perf_counter();queued=context['submitted']
            payload=json.loads(task.result_summary_json or '{}')
            payload['_system_test_profile']={'queue_s':context['started']-queued if queued is not None else None,
                'server_total_s':end-queued if queued is not None else None,'execute_s_before_final_commit':end-context['started'],
                'stage_timings_s':context['stages'],'gpu_synchronized':context['gpu_synchronized'],'runtime_devices':context['devices'],
                'note':'opt-in profiling adds CUDA synchronization; server_total excludes the final completion commit'}
            task.result_summary_json=json.dumps(payload,ensure_ascii=False)
        return original_update(task,**kwargs)
    InferenceOrchestrator.update_task_status=staticmethod(update)
    AlgorithmServiceAdapters._system_test_profile_installed=True
