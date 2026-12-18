"""Live video session orchestration.

Responsibilities split from :mod:`stream_capture_service` (which owns the
raw capture):

* session lifecycle: start / stop / inference toggle, one active session per
  source, idempotent operations, leftover-session interruption on restart;
* the sampling clock: pick the newest candidate frame, persist it as an
  ``image_asset`` (source_type=live_frame), create a ``full_pipeline``
  task and hand it to the shared inference queue — at most one queued or
  running task per session, one candidate frame in memory, expired
  candidates dropped and re-selected, failed submissions compensated;
* results bookkeeping: every evidence row binds sessionId / frameSeq /
  taskId, cursor-paged listing and timeline data;
* retention: periodic cleanup of live evidence images older than the
  configured retention window or beyond the count cap, keeping task rows
  and files consistent.

Threading model: one capture thread + one sampler thread per active
session, both daemon threads owned by a module-level registry.  Database
access always happens inside an explicit ``app.app_context()`` because the
threads outlive any request.
"""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timedelta
from typing import Optional

import cv2
import jwt as pyjwt

from app.extensions import db
from app.models.inference import ImageAsset, InferenceTask
from app.models.video import LiveFrameInference, VideoSession, VideoSource
from app.services.inference_queue import inference_queue
from app.services.inference_service import InferenceOrchestrator
from app.services.stream_capture_service import StreamCapture

logger = logging.getLogger(__name__)

_registry_lock = threading.RLock()
_runtime_by_session: dict[int, "_LiveRuntime"] = {}
_runtime_by_task: dict[int, int] = {}  # inference task id -> session id

ACTIVE_SESSION_STATUSES = ("connecting", "streaming", "reconnecting", "stopping")


class _LiveRuntime:
    """In-memory state for one active session (not persisted by itself)."""

    def __init__(self, app, session_id: int, source_id: int, capture: StreamCapture) -> None:
        self.app = app
        self.session_id = session_id
        self.source_id = source_id
        self.capture = capture
        self.stop_event = threading.Event()
        self.sampler_thread: Optional[threading.Thread] = None
        self.lock = threading.Lock()

        self.inference_enabled = False
        self.sample_fps = 0.2
        self.busy_task_id: Optional[int] = None
        self.busy_submitted_mono = 0.0
        self.last_inferred_seq = -1

        self.skipped_busy = 0
        self.skipped_stale = 0
        self.last_result_mono: Optional[float] = None

        # Rolling metrics.
        self._recv_window_mono = time.monotonic()
        self._recv_window_count = 0
        self.received_fps = 0.0
        self._completion_times: deque[float] = deque()
        self.effective_inference_fps = 0.0

    # ── metrics helpers ───────────────────────────────────────────────────

    def refresh_metrics(self) -> None:
        now = time.monotonic()
        received = self.capture.buffer.received_count
        elapsed = now - self._recv_window_mono
        if elapsed >= 2.0:
            self.received_fps = round((received - self._recv_window_count) / elapsed, 2)
            self._recv_window_mono = now
            self._recv_window_count = received
        cutoff = now - 60.0
        while self._completion_times and self._completion_times[0] < cutoff:
            self._completion_times.popleft()
        if self._completion_times:
            span = min(60.0, max(5.0, now - self._completion_times[0]))
            self.effective_inference_fps = round(len(self._completion_times) / span, 3)
        else:
            self.effective_inference_fps = 0.0

    def record_completion(self) -> None:
        self.last_result_mono = time.time()
        self._completion_times.append(time.monotonic())

    @property
    def skipped_total(self) -> int:
        return self.skipped_busy + self.skipped_stale

    def last_result_age(self) -> Optional[float]:
        if self.last_result_mono is None:
            return None
        return round(time.time() - self.last_result_mono, 1)


# ─────────────────────────────────────────────────────────────────────────
# lifecycle
# ─────────────────────────────────────────────────────────────────────────

def start_session(
    app,
    source_id: int,
    *,
    enable_inference: bool = False,
    sample_fps: Optional[float] = None,
    stream: str = "main",
    creator_id: Optional[int] = None,
) -> tuple[Optional[dict], Optional[str]]:
    """Create and start a capture session for ``source_id``.

    Idempotent per source: an already-running session is returned unchanged.
    Returns ``(session_payload, error_message)`` — a plain dict so callers
    never touch a detached ORM instance after this context exits.
    """
    with app.app_context():
        source = db.session.get(VideoSource, source_id)
        if source is None:
            return None, "视频源不存在"
        if not source.enabled:
            return None, "视频源已停用"

        existing = (
            VideoSession.query.filter(
                VideoSession.source_id == source_id,
                VideoSession.status.in_(ACTIVE_SESSION_STATUSES),
            )
            .order_by(VideoSession.id.desc())
            .first()
        )
        if existing is not None:
            with _registry_lock:
                if existing.id in _runtime_by_session:
                    return existing.to_dict(), None  # idempotent success
            # Active row without a runtime (should not survive a restart thanks
            # to mark_interrupted_sessions); settle it before starting fresh.
            existing.status = "failed"
            existing.last_error = "会话状态残留（无运行实例），已自动结算"
            db.session.commit()

        base_url = source.sub_url if stream == "sub" and source.sub_url else source.main_url
        if not base_url:
            return None, "视频源缺少可用的流地址"

        resolved_fps = (
            sample_fps if sample_fps is not None
            else (source.sample_fps or app.config["LIVE_DEFAULT_SAMPLE_FPS"])
        )
        resolved_fps = _clamp_sample_fps(resolved_fps, app)

        session = VideoSession(
            source_id=source_id,
            status="connecting",
            stream_url=base_url,
            inference_enabled=bool(enable_inference),
            capture_backend="unknown",
            sample_fps=resolved_fps,
            created_by=creator_id or 0,
        )
        db.session.add(session)
        db.session.commit()

        runtime = _build_runtime(app, session, source)
        with _registry_lock:
            _runtime_by_session[session.id] = runtime
        runtime.capture.start()
        runtime.sampler_thread = threading.Thread(
            target=_sampler_loop, args=(runtime,), name=f"live-sampler-{session.id}", daemon=True
        )
        runtime.sampler_thread.start()
        logger.info("live session %s started for source %s", session.id, source_id)
        return session.to_dict(), None


def _build_runtime(app, session: VideoSession, source: VideoSource) -> _LiveRuntime:
    capture = StreamCapture(
        session_id=session.id,
        url=session.stream_url or source.main_url,
        username=source.username,
        password=source.password,
        ffmpeg_path=app.config["LIVE_FFMPEG_PATH"],
        transport=app.config["LIVE_FFMPEG_TRANSPORT"],
        connect_timeout=app.config["LIVE_CONNECT_TIMEOUT"],
        read_timeout=app.config["LIVE_STREAM_READ_TIMEOUT"],
        reconnect_max_attempts=app.config["LIVE_RECONNECT_MAX_ATTEMPTS"],
        reconnect_backoff_base=app.config["LIVE_RECONNECT_BACKOFF_BASE"],
        reconnect_backoff_max=app.config["LIVE_RECONNECT_BACKOFF_MAX"],
        probe_size=app.config["LIVE_FFMPEG_PROBE_SIZE"],
        analyze_duration=app.config["LIVE_FFMPEG_ANALYZE_DURATION"],
        on_status=_make_status_callback(app, session.id),
    )
    runtime = _LiveRuntime(app, session.id, session.source_id, capture)
    runtime.inference_enabled = bool(session.inference_enabled)
    runtime.sample_fps = session.sample_fps or app.config["LIVE_DEFAULT_SAMPLE_FPS"]
    return runtime


def _make_status_callback(app, session_id: int):
    def callback(status: str, error: Optional[str]) -> None:
        try:
            with app.app_context():
                _persist_capture_status(session_id, status, error)
        except Exception:
            logger.exception("failed to persist capture status for session %s", session_id)

    return callback


def _persist_capture_status(session_id: int, status: str, error: Optional[str]) -> None:
    session = db.session.get(VideoSession, session_id)
    if session is None or session.status == "stopped":
        return
    session.status = status
    session.last_error = error
    runtime = _runtime_by_session.get(session_id)
    if runtime is not None:
        session.capture_backend = runtime.capture.backend
        session.capture_backend_source = runtime.capture.backend_source
        session.reconnect_count = runtime.capture.reconnect_count
        session.frames_received = runtime.capture.buffer.received_count
        session.last_frame_seq = runtime.capture.buffer.last_seq
    db.session.commit()


def stop_session(app, session_id: int) -> tuple[bool, Optional[str]]:
    """Stop capture for ``session_id``. Idempotent; releases process + buffers."""
    with app.app_context():
        session = db.session.get(VideoSession, session_id)
        if session is None:
            return False, "会话不存在"
        if session.status in ("stopped", "failed"):
            return True, None  # already finished

        session.status = "stopping"
        db.session.commit()

        with _registry_lock:
            runtime = _runtime_by_session.pop(session_id, None)
        if runtime is not None:
            runtime.stop_event.set()
            runtime.capture.stop()
            if runtime.sampler_thread is not None and runtime.sampler_thread.is_alive():
                runtime.sampler_thread.join(timeout=3)

        fresh = db.session.get(VideoSession, session_id)
        fresh.status = "stopped"
        fresh.stopped_at = datetime.now()
        if runtime is not None:
            fresh.capture_backend = runtime.capture.backend
            fresh.capture_backend_source = runtime.capture.backend_source
            fresh.reconnect_count = runtime.capture.reconnect_count
            fresh.frames_received = runtime.capture.buffer.received_count
            fresh.last_frame_seq = runtime.capture.buffer.last_seq
            fresh.skipped_frames = runtime.skipped_total
        db.session.commit()
        return True, None


def set_inference_enabled(
    app, session_id: int, *, enabled: bool, sample_fps: Optional[float] = None
) -> tuple[bool, Optional[str]]:
    """Toggle inference submission for a session without touching the capture."""
    with app.app_context():
        session = db.session.get(VideoSession, session_id)
        if session is None:
            return False, "会话不存在"
        if session.status not in ACTIVE_SESSION_STATUSES:
            return False, "会话已结束，无法变更推理开关"
        if sample_fps is not None:
            session.sample_fps = _clamp_sample_fps(sample_fps, app)
        session.inference_enabled = bool(enabled)
        db.session.commit()

        with _registry_lock:
            runtime = _runtime_by_session.get(session_id)
        if runtime is not None:
            runtime.inference_enabled = bool(enabled)
            if sample_fps is not None:
                runtime.sample_fps = session.sample_fps
        return True, None


def mark_interrupted_sessions(app) -> int:
    """Flag sessions left active by a previous backend process as interrupted.

    Called during bootstrap: history and source config stay untouched, but
    nothing is restarted implicitly — the user must start capture manually.
    """
    with app.app_context():
        rows = VideoSession.query.filter(VideoSession.status.in_(ACTIVE_SESSION_STATUSES)).all()
        for session in rows:
            session.status = "failed"
            session.last_error = "后端进程重启，会话已中断；历史记录保留，请手动重新启动采集"
            session.stopped_at = session.stopped_at or datetime.now()
        if rows:
            db.session.commit()
        return len(rows)


def init_app(app) -> None:
    """Bootstrap hook: mark leftover sessions, start the retention worker."""
    try:
        interrupted = mark_interrupted_sessions(app)
        if interrupted:
            logger.info("marked %d leftover live session(s) as interrupted", interrupted)
    except Exception:
        logger.exception("live session bootstrap failed")

    thread = threading.Thread(target=_retention_loop, args=(app,), name="live-retention", daemon=True)
    thread.start()


# ─────────────────────────────────────────────────────────────────────────
# sampling loop
# ─────────────────────────────────────────────────────────────────────────

def _clamp_sample_fps(value, app) -> float:
    try:
        value = float(value)
    except (TypeError, ValueError):
        value = app.config["LIVE_DEFAULT_SAMPLE_FPS"]
    return min(max(value, app.config["LIVE_SAMPLE_FPS_MIN"]), app.config["LIVE_SAMPLE_FPS_MAX"])


def _sampler_loop(runtime: _LiveRuntime) -> None:
    """Sampling clock for one session: newest frame → evidence → queued task."""
    app = runtime.app
    next_due = time.monotonic()
    metrics_due = time.monotonic() + 5.0
    while not runtime.stop_event.wait(0.5):
        try:
            with app.app_context():
                next_due = _sampler_tick(runtime, next_due)
                now = time.monotonic()
                if now >= metrics_due:
                    runtime.refresh_metrics()
                    _persist_sampler_metrics(runtime)
                    metrics_due = now + 5.0
        except Exception:
            logger.exception("live sampler tick failed for session %s", runtime.session_id)


def _sampler_tick(runtime: _LiveRuntime, next_due: float) -> float:
    """One sampling decision; returns the next due time (monotonic)."""
    now = time.monotonic()
    if now < next_due:
        return next_due

    session = db.session.get(VideoSession, runtime.session_id)
    if session is None or session.status not in ACTIVE_SESSION_STATUSES:
        runtime.stop_event.set()
        return now

    interval = 1.0 / max(0.01, runtime.sample_fps)

    if not runtime.inference_enabled:
        # Paused: keep the clock aligned so re-enabling samples promptly.
        return now + interval

    # Expire queued tasks whose candidate frame got too old.
    _expire_stale_task(runtime)

    if runtime.busy_task_id is not None:
        # One queued/running task per stream; frames in between are skipped.
        runtime.skipped_busy += 1
        return now + interval

    snapshot = runtime.capture.buffer.get_latest()
    if snapshot is None:
        # Stream loss clears the buffer; never re-infer without new frames.
        runtime.skipped_stale += 1
        return now + interval

    age = now - snapshot.mono_ts
    if age > runtime.app.config["LIVE_CANDIDATE_MAX_AGE"]:
        runtime.skipped_stale += 1
        return now + interval

    if snapshot.seq <= runtime.last_inferred_seq:
        # No new frame since the last submission — do not duplicate inference.
        return now + interval

    submitted = _submit_frame(runtime, session, snapshot, now)
    if submitted:
        return now + interval
    # Submission failed or was skipped (queue full): retry shortly instead of
    # waiting a full sampling interval.
    return now + 0.5


def _submit_frame(runtime: _LiveRuntime, session: VideoSession, snapshot, now: float) -> bool:
    """Persist one candidate frame and queue its inference; compensate on failure.

    Returns True when the task was accepted into the inference queue.
    """
    app = runtime.app
    image_path: Optional[str] = None
    asset_id: Optional[int] = None
    live_rec_id: Optional[int] = None
    task_id: Optional[int] = None
    try:
        frame_dir = os.path.join(
            app.config["UPLOAD_FOLDER"], "live_frames", f"session_{runtime.session_id}"
        )
        os.makedirs(frame_dir, exist_ok=True)
        file_name = f"frame_{snapshot.seq:08d}.jpg"
        image_path = os.path.join(frame_dir, file_name)
        ok = cv2.imwrite(image_path, snapshot.image, [cv2.IMWRITE_JPEG_QUALITY, 92])
        if not ok:
            raise IOError("证据帧写入失败")

        rel_path = os.path.relpath(image_path, app.config["UPLOAD_FOLDER"]).replace("\\", "/")
        asset = ImageAsset(
            source_type="live_frame",
            file_name=file_name,
            file_path=rel_path,
            file_url=f"/uploads/{rel_path}",
            width=int(snapshot.image.shape[1]),
            height=int(snapshot.image.shape[0]),
            file_size=os.path.getsize(image_path),
            creator_id=session.created_by or 0,
        )
        db.session.add(asset)
        db.session.flush()
        asset_id = asset.id

        task, _ = InferenceOrchestrator.create_inference_task(
            image_id=asset.id,
            pipeline_type="full_pipeline",
            creator_id=session.created_by or 0,
            request_payload={
                "taskName": f"live_session_{runtime.session_id}_frame_{snapshot.seq}",
                "runNow": False,
                "source": "live_capture",
                "sessionId": runtime.session_id,
                "frameSeq": snapshot.seq,
            },
        )
        task_id = task.id

        live_rec = LiveFrameInference(
            session_id=runtime.session_id,
            frame_seq=snapshot.seq,
            received_at=datetime.fromtimestamp(snapshot.wall_ts),
            image_asset_id=asset.id,
            inference_task_id=task.id,
            status="pending",
            submitted_at=datetime.now(),
        )
        db.session.add(live_rec)
        session.inference_total = (session.inference_total or 0) + 1
        db.session.commit()
        live_rec_id = live_rec.id

        accepted = inference_queue.submit(
            app,
            task.id,
            on_finished=_make_finished_callback(app, runtime.session_id),
        )
        if not accepted:
            # Queue full: compensate — drop task, evidence row, image and file.
            _compensate_submission(image_path, asset_id, live_rec_id, task_id)
            runtime.skipped_busy += 1
            runtime.last_inferred_seq = snapshot.seq  # avoid hot-looping the same frame
            return False

        with runtime.lock:
            runtime.busy_task_id = task.id
            runtime.busy_submitted_mono = now
            runtime.last_inferred_seq = snapshot.seq
        with _registry_lock:
            _runtime_by_task[task.id] = runtime.session_id
        logger.info(
            "live session %s submitted frame seq=%s (task %s)",
            runtime.session_id, snapshot.seq, task.id,
        )
        return True
    except Exception:
        logger.exception("live submission failed for session %s", runtime.session_id)
        db.session.rollback()
        _compensate_submission(image_path, asset_id, live_rec_id, task_id)
        return False


def _compensate_submission(
    image_path: Optional[str],
    asset_id: Optional[int],
    live_rec_id: Optional[int],
    task_id: Optional[int],
) -> None:
    """Remove partially-created records/files so no orphan evidence remains."""
    try:
        if live_rec_id:
            LiveFrameInference.query.filter_by(id=live_rec_id).delete()
        if task_id:
            InferenceTask.query.filter_by(id=task_id).delete()
        if asset_id:
            ImageAsset.query.filter_by(id=asset_id).delete()
        db.session.commit()
        if image_path and os.path.isfile(image_path):
            try:
                os.remove(image_path)
            except OSError:
                pass
    except Exception:
        db.session.rollback()
        logger.exception("compensation cleanup failed")


def _expire_stale_task(runtime: _LiveRuntime) -> None:
    """Cancel a queued task whose candidate frame expired before pickup."""
    if runtime.busy_task_id is None:
        return
    wait_timeout = runtime.app.config["LIVE_TASK_WAIT_TIMEOUT"]
    if time.monotonic() - runtime.busy_submitted_mono < wait_timeout:
        return
    task = db.session.get(InferenceTask, runtime.busy_task_id)
    if task is None:
        runtime.busy_task_id = None
        return
    # Atomic conditional UPDATE instead of read-modify-write: the worker may
    # have picked the task up through another session/connection in the
    # meantime (and this session's snapshot/identity map can be stale), so
    # only flip rows the database still reports as pending.
    cancelled_rows = (
        InferenceTask.query.filter(
            InferenceTask.id == task.id,
            InferenceTask.status == "pending",
        )
        .update(
            {
                InferenceTask.status: "cancelled",
                InferenceTask.error_message: f"排队超过 {wait_timeout:.0f}s，候选帧过期，已取消",
                InferenceTask.finish_time: datetime.now(),
            },
            synchronize_session=False,
        )
    )
    if not cancelled_rows:
        # Already picked up (or terminal): let the completion callback settle
        # it.  Nothing was dirtied, so no rollback needed.
        return
    rec = (
        LiveFrameInference.query.filter(
            LiveFrameInference.session_id == runtime.session_id,
            LiveFrameInference.inference_task_id == task.id,
            LiveFrameInference.status == "pending",
        )
        .order_by(LiveFrameInference.id.desc())
        .first()
    )
    if rec is not None:
        rec.status = "cancelled"
        rec.finished_at = datetime.now()
    db.session.commit()
    with runtime.lock:
        if runtime.busy_task_id == task.id:
            runtime.busy_task_id = None
    with _registry_lock:
        _runtime_by_task.pop(task.id, None)
    runtime.skipped_stale += 1
    logger.info("live session %s cancelled stale queued task %s", runtime.session_id, task.id)


def _make_finished_callback(app, session_id: int):
    def callback(task_id: int, status: str, error: Optional[str]) -> None:
        try:
            with app.app_context():
                _settle_task(app, session_id, task_id, status, error)
        except Exception:
            logger.exception("live task completion handling failed (task %s)", task_id)

    return callback


def _settle_task(app, session_id: int, task_id: int, status: str, error: Optional[str]) -> None:
    with _registry_lock:
        mapped = _runtime_by_task.pop(task_id, None)
    if mapped != session_id:
        # Already settled (e.g. cancelled earlier) or session gone.
        return

    runtime = _runtime_by_session.get(session_id)
    rec = (
        LiveFrameInference.query.filter_by(session_id=session_id, inference_task_id=task_id)
        .order_by(LiveFrameInference.id.desc())
        .first()
    )
    if rec is not None and rec.status == "pending":
        rec.status = "completed" if status == "completed" else "failed"
        rec.finished_at = datetime.now()

    session = db.session.get(VideoSession, session_id)
    if session is not None:
        if status == "completed":
            session.inference_completed = (session.inference_completed or 0) + 1
        elif status in ("failed", "cancelled"):
            session.inference_failed = (session.inference_failed or 0) + 1
        if runtime is not None:
            session.skipped_frames = runtime.skipped_total
            session.frames_received = runtime.capture.buffer.received_count
            session.last_frame_seq = runtime.capture.buffer.last_seq
    db.session.commit()

    if runtime is not None:
        with runtime.lock:
            if runtime.busy_task_id == task_id:
                runtime.busy_task_id = None
        if status == "completed":
            runtime.record_completion()


def _persist_sampler_metrics(runtime: _LiveRuntime) -> None:
    try:
        session = db.session.get(VideoSession, runtime.session_id)
        if session is None or session.status not in ACTIVE_SESSION_STATUSES:
            return
        session.frames_received = runtime.capture.buffer.received_count
        session.last_frame_seq = runtime.capture.buffer.last_seq
        session.skipped_frames = runtime.skipped_total
        session.reconnect_count = runtime.capture.reconnect_count
        session.capture_backend = runtime.capture.backend
        session.capture_backend_source = runtime.capture.backend_source
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("failed to persist live metrics for session %s", runtime.session_id)


# ─────────────────────────────────────────────────────────────────────────
# status / results queries
# ─────────────────────────────────────────────────────────────────────────

def get_active_capture(session_id: int):
    """Return the running :class:`StreamCapture` for ``session_id`` or None."""
    with _registry_lock:
        runtime = _runtime_by_session.get(session_id)
        return runtime.capture if runtime is not None else None


def is_session_active(session_id: int) -> bool:
    with _registry_lock:
        return session_id in _runtime_by_session


def session_metrics(app, session_id: int) -> dict:
    """Live runtime metrics for the session detail endpoint."""
    with app.app_context():
        session = db.session.get(VideoSession, session_id)
        if session is None:
            return {}
        runtime = _runtime_by_session.get(session_id)
        metrics = {
            "receivedFps": 0.0,
            "effectiveInferenceFps": 0.0,
            "resultAgeSeconds": None,
            "skippedFrames": session.skipped_frames or 0,
            "skippedBusy": 0,
            "skippedStale": 0,
            "captureBackend": session.capture_backend,
            "captureBackendSource": session.capture_backend_source,
            "reconnectCount": session.reconnect_count or 0,
            "lastError": session.last_error,
            "active": session.status in ACTIVE_SESSION_STATUSES,
        }
        if runtime is not None:
            runtime.refresh_metrics()
            metrics.update({
                "receivedFps": runtime.received_fps,
                "effectiveInferenceFps": runtime.effective_inference_fps,
                "resultAgeSeconds": runtime.last_result_age(),
                "skippedBusy": runtime.skipped_busy,
                "skippedStale": runtime.skipped_stale,
                "skippedFrames": runtime.skipped_total,
                "captureBackend": runtime.capture.backend,
                "captureBackendSource": runtime.capture.backend_source,
                "reconnectCount": runtime.capture.reconnect_count,
                "lastError": runtime.capture.last_error,
            })
        return metrics


def list_results(app, session_id: int, cursor: Optional[int] = None, limit: int = 20) -> dict:
    """Cursor-paged (descending id) evidence list; ``nextCursor`` advances backwards."""
    with app.app_context():
        limit = max(1, min(int(limit), 100))
        query = LiveFrameInference.query.filter_by(session_id=session_id)
        if cursor:
            query = query.filter(LiveFrameInference.id < int(cursor))
        rows = query.order_by(LiveFrameInference.id.desc()).limit(limit + 1).all()
        has_more = len(rows) > limit
        rows = rows[:limit]
        items = [row.to_dict() for row in reversed(rows)]
        return {
            "items": items,
            "hasMore": has_more,
            "nextCursor": rows[-1].id if has_more and rows else None,
        }


# ─────────────────────────────────────────────────────────────────────────
# preview tickets
# ─────────────────────────────────────────────────────────────────────────

def issue_preview_ticket(app, session_id: int, user_id: int) -> str:
    """Short-lived, revocable JWT for the MJPEG preview URL.

    The ticket carries only (user, session, scope, expiry); long-lived login
    tokens and camera credentials never appear in preview URLs.  Revocation
    happens through TTL expiry, and the stream endpoint re-validates the
    session state on every connection.
    """
    payload = {
        "sub": str(user_id),
        "sid": int(session_id),
        "scope": "live_preview",
        "iat": datetime.utcnow(),
        "exp": datetime.utcnow() + timedelta(seconds=int(app.config["LIVE_PREVIEW_TICKET_TTL"])),
        "jti": uuid.uuid4().hex,
    }
    return pyjwt.encode(payload, app.config["JWT_SECRET_KEY"], algorithm="HS256")


def validate_preview_ticket(app, ticket: str, session_id: int) -> bool:
    try:
        payload = pyjwt.decode(ticket, app.config["JWT_SECRET_KEY"], algorithms=["HS256"])
    except pyjwt.PyJWTError:
        return False
    if not payload or payload.get("scope") != "live_preview":
        return False
    try:
        return int(payload.get("sid", -1)) == int(session_id)
    except (TypeError, ValueError):
        return False


# ─────────────────────────────────────────────────────────────────────────
# retention
# ─────────────────────────────────────────────────────────────────────────

def _retention_loop(app) -> None:
    interval = max(60.0, float(app.config.get("LIVE_RETENTION_INTERVAL", 1800)))
    while True:
        time.sleep(interval)
        try:
            with app.app_context():
                removed = cleanup_expired_evidence(app)
                if removed:
                    logger.info("live evidence retention removed %d record(s)", removed)
        except Exception:
            logger.exception("live evidence retention pass failed")


def cleanup_expired_evidence(app) -> int:
    """Delete live evidence past its retention window or beyond the count cap.

    Removal keeps consistency: the evidence row, its inference task (cascading
    stage runs / detections / hazard results) and the image file are deleted
    together.  Offline (uploaded-video) assets are never touched.
    """
    removed = 0
    cutoff = datetime.now() - timedelta(days=float(app.config["LIVE_RETENTION_DAYS"]))
    expired = (
        ImageAsset.query.filter(
            ImageAsset.source_type == "live_frame",
            ImageAsset.create_time < cutoff,
        )
        .order_by(ImageAsset.id.asc())
        .all()
    )
    removed += _purge_assets(app, expired)

    max_count = int(app.config["LIVE_RETENTION_MAX_COUNT"])
    remaining_count = ImageAsset.query.filter_by(source_type="live_frame").count()
    if remaining_count > max_count:
        overflow = (
            ImageAsset.query.filter_by(source_type="live_frame")
            .order_by(ImageAsset.id.asc())
            .limit(remaining_count - max_count)
            .all()
        )
        removed += _purge_assets(app, overflow)
    return removed


def _purge_assets(app, assets: list[ImageAsset]) -> int:
    if not assets:
        return 0
    removed = 0
    for asset in assets:
        try:
            LiveFrameInference.query.filter_by(image_asset_id=asset.id).delete(synchronize_session=False)
            task_ids = [
                row[0]
                for row in db.session.query(InferenceTask.id).filter(InferenceTask.image_id == asset.id).all()
            ]
            if task_ids:
                # Child tables cascade on task delete; delete children first.
                InferenceTask.query.filter(InferenceTask.parent_task_id.in_(task_ids)).delete(synchronize_session=False)
                InferenceTask.query.filter(InferenceTask.id.in_(task_ids)).delete(synchronize_session=False)
            db.session.delete(asset)
            db.session.commit()
            full_path = os.path.join(app.config["UPLOAD_FOLDER"], asset.file_path)
            if os.path.isfile(full_path):
                try:
                    os.remove(full_path)
                except OSError:
                    pass
            removed += 1
        except Exception:
            db.session.rollback()
            logger.exception("failed to purge live evidence asset %s", asset.id)
    return removed