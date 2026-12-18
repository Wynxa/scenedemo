"""Video frame extraction and frame-wise batch inference orchestration.

Frames extracted from a video are persisted as regular ``image_asset`` rows
(source_type=video_frame) so the existing single-image inference pipeline can
be reused without modification.
"""

import math
import json
import os
import threading

import cv2
from PIL import Image

from app.extensions import db
from app.models.inference import ImageAsset, InferenceTask
from app.models.video import VideoAsset, VideoFrame
from app.services.inference_queue import inference_queue
from app.services.inference_service import InferenceOrchestrator

# Locks ensuring one extraction / one batch inference per video at a time.
_video_locks = {}
_locks_guard = threading.Lock()


def _lock_for(video_id: int) -> threading.Lock:
    with _locks_guard:
        if video_id not in _video_locks:
            _video_locks[video_id] = threading.Lock()
        return _video_locks[video_id]


def is_busy(video_id: int) -> bool:
    return _lock_for(video_id).locked()


def compute_sampling_plan(total_frames: int, fps: float, sample_fps: float, max_frames: int, min_frames: int):
    """Return (frame_interval, estimated_frames). Guarantees min<=n<=max when possible."""
    if total_frames <= 0 or fps <= 0:
        return 1, 0

    effective = sample_fps if sample_fps and sample_fps > 0 else 1.0
    interval = max(1, int(round(fps / effective)))
    estimated = max(1, total_frames // interval)

    # Upper bound protection: downsample so we never exceed max_frames.
    if estimated > max_frames:
        interval = max(1, math.ceil(total_frames / max_frames))
        estimated = max(1, total_frames // interval)

    # Lower bound: small clips are fully sampled.
    if estimated < min_frames and total_frames >= min_frames:
        interval = max(1, total_frames // min_frames)
        estimated = max(1, total_frames // interval)

    return interval, estimated


def _extract_frames(app, video_id: int) -> None:
    with app.app_context():
        video = db.session.get(VideoAsset, video_id)
        if video is None:
            return
        try:
            video.status = "extracting"
            db.session.commit()

            full_path = video.file_path
            if not os.path.isabs(full_path) and ":" not in full_path:
                full_path = os.path.join(app.config["UPLOAD_FOLDER"], full_path)

            capture = cv2.VideoCapture(full_path)
            if not capture.isOpened():
                raise ValueError("无法打开视频文件")

            src_fps = capture.get(cv2.CAP_PROP_FPS) or 25.0
            total_frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)

            video.fps = round(float(src_fps), 3)
            video.total_frame_count = total_frames
            video.width = width
            video.height = height
            video.duration = round(total_frames / src_fps, 3) if src_fps else 0.0
            db.session.commit()

            interval, _ = compute_sampling_plan(
                total_frames, src_fps, video.sample_fps,
                app.config["VIDEO_MAX_FRAMES"], app.config["VIDEO_MIN_FRAMES"],
            )
            video.frame_interval = interval
            db.session.commit()

            # Clear previous extraction so re-extraction is idempotent.
            old_image_ids = [
                row[0]
                for row in db.session.query(VideoFrame.image_asset_id).filter_by(video_id=video.id).all()
                if row[0] is not None
            ]
            VideoFrame.query.filter_by(video_id=video.id).delete()
            if old_image_ids:
                ImageAsset.query.filter(ImageAsset.id.in_(old_image_ids)).delete(synchronize_session=False)
            db.session.commit()

            frame_dir = os.path.join(app.config["UPLOAD_FOLDER"], "pipeline_videos", f"video_{video.id}", "frames")
            os.makedirs(frame_dir, exist_ok=True)

            saved = 0
            index = 0
            while True:
                ok, frame = capture.read()
                if not ok:
                    break
                if index % interval == 0:
                    frame_name = f"frame_{index:06d}.jpg"
                    frame_path = os.path.join(frame_dir, frame_name)
                    cv2.imwrite(frame_path, frame, [cv2.IMWRITE_JPEG_QUALITY, 92])

                    rel_path = os.path.relpath(frame_path, app.config["UPLOAD_FOLDER"]).replace("\\", "/")
                    pil_img = Image.open(frame_path)
                    asset = ImageAsset(
                        source_type="video_frame",
                        file_name=frame_name,
                        file_path=rel_path,
                        file_url=f"/uploads/{rel_path}",
                        width=pil_img.width,
                        height=pil_img.height,
                        file_size=os.path.getsize(frame_path),
                        creator_id=video.creator_id,
                    )
                    db.session.add(asset)
                    db.session.flush()

                    db.session.add(VideoFrame(
                        video_id=video.id,
                        frame_index=index,
                        timestamp=round(index / src_fps, 3) if src_fps else 0.0,
                        image_asset_id=asset.id,
                    ))
                    saved += 1
                index += 1
            capture.release()

            video.extracted_count = saved
            video.status = "extracted" if saved > 0 else "failed"
            if saved == 0:
                video.error_message = "未抽取到任何帧"
            db.session.commit()
        except Exception as exc:
            db.session.rollback()
            video = db.session.get(VideoAsset, video_id)
            if video is not None:
                video.status = "failed"
                video.error_message = str(exc)
                db.session.commit()


def _run_batch_inference(app, video_id: int, frame_ids=None) -> None:
    with app.app_context():
        video = db.session.get(VideoAsset, video_id)
        if video is None:
            return
        parent_task = None
        try:
            video.status = "inferring"
            db.session.commit()

            query = VideoFrame.query.filter_by(video_id=video.id)
            if frame_ids is not None:
                query = query.filter(VideoFrame.id.in_(frame_ids))
            frames = query.order_by(VideoFrame.frame_index.asc()).all()
            runnable = [f for f in frames if not (f.frame_status == "completed" and f.inference_task_id)]

            # One business-level task for the whole video; frame tasks hang
            # underneath it as implementation detail.
            parent_task = InferenceTask(
                task_name=f"video_{video.id}_{video.file_name}",
                image_id=None,
                pipeline_type="video_pipeline",
                status="running",
                current_stage="detector",
                request_json=json.dumps({
                    "videoId": video.id,
                    "sampleFps": video.sample_fps,
                    "frameCount": len(runnable),
                }, ensure_ascii=False),
                creator_id=video.creator_id,
            )
            db.session.add(parent_task)
            db.session.commit()

            failed = 0
            for frame in runnable:
                task, _ = InferenceOrchestrator.create_inference_task(
                    image_id=frame.image_asset_id,
                    pipeline_type="full_pipeline",
                    creator_id=video.creator_id,
                    request_payload={
                        "taskName": f"video_{video.id}_frame_{frame.frame_index}",
                        "runNow": False,
                        "parentTaskId": parent_task.id,
                    },
                )
                task.parent_task_id = parent_task.id
                frame.inference_task_id = task.id
                db.session.commit()

                # Offline frames go through the shared inference queue and are
                # executed one at a time (order + resume preserved).  Live
                # sampling submits non-blocking in between, so both sources
                # rotate fairly at frame boundaries under one model lock.
                status = inference_queue.submit_and_wait(app, task.id)
                frame = db.session.get(VideoFrame, frame.id)
                if status == "completed":
                    frame.frame_status = "completed"
                else:
                    frame.frame_status = "failed"
                    failed += 1
                    # Fresh-connection read: the local session may still hold a
                    # stale snapshot or identity-map instance of this task.
                    if inference_queue.read_task_status_fresh(task.id) == "pending":
                        stale = db.session.get(InferenceTask, task.id)
                        if stale is not None:
                            InferenceOrchestrator.update_task_status(
                                stale, status="failed", error_message=f"队列执行未完成（{status}）"
                            )
                db.session.commit()

            remaining = VideoFrame.query.filter(VideoFrame.video_id == video.id,
                VideoFrame.frame_status != "completed").count()
            video.status = "completed" if remaining == 0 else "extracted"
            InferenceOrchestrator.update_task_status(
                parent_task,
                status="completed" if failed == 0 else ("failed" if failed == len(runnable) else "completed"),
                current_stage="done",
                error_message=f"{failed} frame(s) failed" if failed else None,
            )
            db.session.commit()
        except Exception as exc:
            db.session.rollback()
            video = db.session.get(VideoAsset, video_id)
            if video is not None:
                video.status = "failed"
                video.error_message = str(exc)
                db.session.commit()
            if parent_task is not None and parent_task.id:
                task = db.session.get(InferenceTask, parent_task.id)
                if task is not None and task.status == "running":
                    InferenceOrchestrator.update_task_status(task, status="failed", error_message=str(exc))


def start_extraction(app, video_id: int) -> bool:
    """Kick off frame extraction in a background thread. Returns False if busy."""
    lock = _lock_for(video_id)
    if not lock.acquire(blocking=False):
        return False

    def _job():
        try:
            _extract_frames(app, video_id)
        finally:
            lock.release()

    threading.Thread(target=_job, name=f"video-extract-{video_id}", daemon=True).start()
    return True


def start_batch_inference(app, video_id: int, frame_ids=None) -> bool:
    """Kick off frame-wise full pipeline inference in a background thread."""
    lock = _lock_for(video_id)
    if not lock.acquire(blocking=False):
        return False

    with app.app_context():
        video = db.session.get(VideoAsset, video_id)
        if video is None:
            lock.release()
            return False
        video.status = "inferring"
        db.session.commit()

    def _job():
        try:
            _run_batch_inference(app, video_id, frame_ids)
        finally:
            lock.release()

    threading.Thread(target=_job, name=f"video-infer-{video_id}", daemon=True).start()
    return True
