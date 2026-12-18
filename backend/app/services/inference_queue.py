"""Bounded background queue for the CPU inference pipeline.

Long-running inference must not be executed in a Flask request handler.  The
single worker keeps model weights warm and avoids concurrent PyTorch jobs
starving the local CPU and exhausting memory.

All inference — single-image uploads, offline video batch frames and live
stream sampling — funnels through this queue, so model execution stays
serialized by the single executor plus the process-level model lock in the
algorithm adapters.  Two admission styles exist:

* :meth:`InferenceQueue.submit` — non-blocking; returns ``False`` when the
  queue is full (used by live sampling, which skips instead of waiting) and
  accepts an optional ``on_finished`` callback for completion bookkeeping.
* :meth:`InferenceQueue.submit_and_wait` — blocking; used by the offline
  batch loop so frames are executed one at a time in order (preserving
  resume semantics) while live submissions interleave at frame boundaries.

Tasks whose row was explicitly cancelled (``status == "cancelled"``, e.g. a
live candidate frame that expired while queued) are skipped by the worker;
all other statuses execute, preserving the re-run endpoint's behavior.
"""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from typing import Callable, Optional

from app.extensions import db
from app.models.inference import InferenceTask, InferenceStageRun
from app.services.inference_service import InferenceOrchestrator

logger = logging.getLogger(__name__)

# callback(task_id, final_status, error_message)
FinishedCallback = Callable[[int, str, Optional[str]], None]


def read_task_status_fresh(task_id: int) -> Optional[str]:
    """Read a task's status on a fresh pooled connection.

    Callers (offline batch loops, queue waiters) often hold a session whose
    current transaction carries a stale REPEATABLE-READ snapshot taken before
    the worker committed the final status — reading through that session can
    return an outdated value (observed against MySQL 8: ``pending`` long after
    the worker committed ``completed``).  A fresh checkout guarantees a fresh
    snapshot and also bypasses any identity-map caching.
    """
    from sqlalchemy import text

    try:
        with db.engine.connect() as conn:
            return conn.execute(
                text("SELECT status FROM inference_task WHERE id = :tid"),
                {"tid": task_id},
            ).scalar_one_or_none()
    except Exception:
        logger.exception("fresh task status read failed for task %s", task_id)
        return None


class InferenceQueue:
    def __init__(self) -> None:
        self._executor: Optional[ThreadPoolExecutor] = None
        self._slots: Optional[BoundedSemaphore] = None
        self._queue_size = 0
        self._lock = threading.Lock()
        self._in_flight = 0
        self._task_events: dict[int, threading.Event] = {}

    def init_app(self, app) -> None:
        workers = max(1, int(app.config["INFERENCE_WORKERS"]))
        queue_size = max(workers, int(app.config["INFERENCE_QUEUE_SIZE"]))
        self._queue_size = queue_size
        self._executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="inference")
        self._slots = BoundedSemaphore(queue_size)

    # ── admission ─────────────────────────────────────────────────────────

    def capacity_available(self) -> bool:
        """Whether the bounded admission window currently has a free slot."""
        with self._lock:
            return self._in_flight < self._queue_size

    def in_flight_count(self) -> int:
        with self._lock:
            return self._in_flight

    def submit(self, app, task_id: int, *, on_finished: Optional[FinishedCallback] = None) -> bool:
        """Queue ``task_id`` for execution. Returns False when the queue is full."""
        if self._executor is None or self._slots is None:
            raise RuntimeError("Inference queue is not initialized")
        if not self._slots.acquire(blocking=False):
            return False
        with self._lock:
            self._in_flight += 1
        self._executor.submit(self._run, app, task_id, on_finished)
        return True

    def submit_and_wait(self, app, task_id: int, timeout: Optional[float] = None) -> str:
        """Queue ``task_id`` and block until it finishes; return its final status.

        Blocks on the admission semaphore, so callers keep frame ordering and
        cannot overtake the bounded queue.  Returns ``"timeout"`` when the
        task did not finish within ``timeout`` seconds (it keeps running).
        """
        if self._executor is None or self._slots is None:
            raise RuntimeError("Inference queue is not initialized")
        event = threading.Event()
        with self._lock:
            existing = self._task_events.get(task_id)
            if existing is not None:
                event = existing
            else:
                self._task_events[task_id] = event
        self._slots.acquire(blocking=True)
        with self._lock:
            self._in_flight += 1
        try:
            self._executor.submit(self._run, app, task_id, None)
        except Exception:
            with self._lock:
                self._in_flight -= 1
            self._slots.release()
            raise
        finished = event.wait(timeout)
        with self._lock:
            if self._task_events.get(task_id) is event:
                self._task_events.pop(task_id, None)
        if not finished:
            return "timeout"
        # The worker committed the final status through a different session;
        # read it on a fresh connection (the caller's session may carry a
        # stale REPEATABLE-READ snapshot — see read_task_status_fresh).
        status = read_task_status_fresh(task_id)
        return status if status is not None else "unknown"

    # ── worker ────────────────────────────────────────────────────────────

    def _run(self, app, task_id: int, on_finished: Optional[FinishedCallback] = None) -> None:
        final_status = "failed"
        error_message: Optional[str] = None
        try:
            with app.app_context():
                task = db.session.get(InferenceTask, task_id)
                if task is None:
                    return
                if task.status == "cancelled":
                    # Cancelled before pickup (expired live candidate, etc.).
                    # Every other status executes, preserving the legacy
                    # re-run behavior of POST /api/infer/task/<id>/run.
                    final_status = task.status
                else:
                    try:
                        InferenceOrchestrator.execute_full_pipeline(task)
                        final_status = "completed"
                    except Exception as exc:
                        db.session.rollback()
                        stage = InferenceStageRun.query.filter_by(
                            task_id=task.id, stage_name=task.current_stage
                        ).first()
                        if stage is not None:
                            InferenceOrchestrator.update_stage_run(
                                stage, status="failed", error_message=str(exc)
                            )
                        InferenceOrchestrator.update_task_status(
                            task, status="failed", current_stage=task.current_stage, error_message=str(exc)
                        )
                        final_status = "failed"
                        error_message = str(exc)
                if on_finished is not None:
                    try:
                        on_finished(task_id, final_status, error_message)
                    except Exception:
                        logger.exception("inference completion callback failed for task %s", task_id)
        except Exception:
            # Never let a worker exception vanish into the executor future:
            # log it and settle the task as failed so waiters unblock correctly.
            logger.exception("inference worker crashed for task %s", task_id)
            final_status = "failed"
            error_message = "推理工作线程异常"
            try:
                with app.app_context():
                    db.session.rollback()
                    stale = db.session.get(InferenceTask, task_id)
                    if stale is not None and stale.status == "pending":
                        InferenceOrchestrator.update_task_status(
                            stale, status="failed", error_message=error_message
                        )
            except Exception:
                logger.exception("failed to settle crashed task %s", task_id)
        finally:
            self._signal_finished(task_id)
            with self._lock:
                self._in_flight -= 1
            self._slots.release()

    def _signal_finished(self, task_id: int) -> None:
        with self._lock:
            event = self._task_events.get(task_id)
        if event is not None:
            event.set()


inference_queue = InferenceQueue()