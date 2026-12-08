def post_worker_init(worker):
    import threading
    from app.api import _ensure_loaded
    threading.Thread(target=_ensure_loaded,daemon=True,name='ner-preload').start()
