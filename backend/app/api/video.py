import json
import os
import threading

import cv2
from flask import Blueprint, Response, current_app, request, stream_with_context

from app.extensions import db
from app.models.inference import (
    DetectedObject,
    HazardReasoningResult,
    ImageAsset,
    InferenceTask,
)
from app.models.video import (
    LiveFrameInference,
    VideoAsset,
    VideoFrame,
    VideoSession,
    VideoSource,
)
from app.services import live_video_service
from app.services.inference_service import InferenceOrchestrator
from app.services import video_pipeline_service
from app.services.stream_capture_service import (
    PREVIEW_BOUNDARY,
    iter_mjpeg_preview,
    probe_stream,
)
from app.utils.auth import get_current_user_id, login_required
from app.utils.file_utils import save_uploaded_video
from app.utils.response import error, success, table_data

video_bp = Blueprint("video", __name__)

# Bounds how many MJPEG preview streams may occupy Flask worker threads at
# once; created lazily because the limit lives in app config.
_preview_slots: "threading.BoundedSemaphore | None" = None
_preview_slots_lock = threading.Lock()


def _preview_semaphore() -> threading.BoundedSemaphore:
    global _preview_slots
    with _preview_slots_lock:
        if _preview_slots is None:
            _preview_slots = threading.BoundedSemaphore(
                max(1, int(current_app.config["LIVE_MAX_PREVIEW_STREAMS"]))
            )
        return _preview_slots


def _resolve_video_path(video: VideoAsset) -> str:
    full_path = video.file_path
    if not os.path.isabs(full_path) and ":" not in full_path:
        full_path = os.path.join(current_app.config["UPLOAD_FOLDER"], full_path)
    return full_path


def _video_progress(video: VideoAsset) -> dict:
    frames = VideoFrame.query.filter_by(video_id=video.id).order_by(VideoFrame.frame_index.asc()).all()
    total = len(frames)
    counts = {"pending": 0, "running": 0, "completed": 0, "failed": 0}
    running = 0
    for frame in frames:
        if not frame.inference_task_id:
            counts["pending"] += 1
            continue
        task = db.session.get(InferenceTask, frame.inference_task_id)
        status = task.status if task is not None else "pending"
        if status in ("pending",):
            counts["pending"] += 1
        elif status == "running":
            counts["running"] += 1
        elif status == "completed":
            counts["completed"] += 1
        else:
            counts["failed"] += 1
            frame.frame_status = "failed"
    db.session.commit()

    # Self-healing: batch inference/extraction threads die when the backend
    # restarts, leaving the video stuck in "inferring"/"extracting" forever.
    # If the status claims work is in-flight but nothing is actually running,
    # roll the status back so the user can resume.
    if video.status == "inferring" and counts["running"] == 0 and not video_pipeline_service.is_busy(video.id):
        video.status = "completed" if counts["completed"] == total else "extracted"
        db.session.commit()

    finished = counts["completed"] + counts["failed"]
    return {
        "video": video.to_dict(),
        "frameTotal": total,
        "pending": counts["pending"],
        "running": counts["running"],
        "completed": counts["completed"],
        "failed": counts["failed"],
        "percent": round(finished * 100.0 / total, 1) if total else 0.0,
    }


@video_bp.route("/upload", methods=["POST"])
@login_required
def upload_video():
    if "file" not in request.files:
        return error("请上传视频文件", 400)

    file = request.files["file"]
    rel_path = save_uploaded_video(file, subfolder="pipeline_videos")
    if not rel_path:
        return error("不支持的视频格式（mp4/avi/mov/mkv 等）", 400)

    full_path = os.path.join(current_app.config["UPLOAD_FOLDER"], rel_path)
    if os.path.getsize(full_path) > current_app.config["MAX_VIDEO_SIZE"]:
        os.remove(full_path)
        return error("视频文件超过 200MB 限制", 400)

    # Read basic meta via OpenCV; extraction happens later on demand.
    capture = None
    fps, total_frames, width, height = 0.0, 0, 0, 0
    try:
        capture = cv2.VideoCapture(full_path)
        if capture.isOpened():
            fps = capture.get(cv2.CAP_PROP_FPS) or 0.0
            total_frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    finally:
        if capture is not None:
            capture.release()

    asset = VideoAsset(
        file_name=file.filename,
        file_path=rel_path,
        file_url=f"/uploads/{rel_path}",
        file_size=os.path.getsize(full_path),
        md5=InferenceOrchestrator.compute_file_md5(full_path),
        duration=round(total_frames / fps, 2) if fps else 0.0,
        fps=round(fps, 3),
        width=width,
        height=height,
        total_frame_count=total_frames,
        status="pending",
        creator_id=get_current_user_id(),
    )
    db.session.add(asset)
    db.session.commit()
    return success(asset.to_dict(), msg="视频上传成功")


@video_bp.route("/list", methods=["GET"])
@login_required
def list_videos():
    page = request.args.get("pageNum", 1, type=int)
    page_size = request.args.get("pageSize", 10, type=int)
    pagination = VideoAsset.query.order_by(VideoAsset.create_time.desc()).paginate(
        page=page, per_page=page_size, error_out=False
    )
    return table_data([row.to_dict() for row in pagination.items], pagination.total)


@video_bp.route("/<int:video_id>", methods=["GET"])
@login_required
def get_video(video_id):
    video = VideoAsset.query.get_or_404(video_id)
    return success(_video_progress(video))


@video_bp.route("/<int:video_id>/extract", methods=["POST"])
@login_required
def extract_frames(video_id):
    video = VideoAsset.query.get_or_404(video_id)
    if video.status in ("extracting", "inferring"):
        return error("视频正在处理中，请稍候", 409)
    if not os.path.exists(_resolve_video_path(video)):
        return error("视频文件不存在", 404)

    data = request.get_json() or {}
    sample_fps = data.get("sampleFps")
    if sample_fps is not None:
        try:
            sample_fps = float(sample_fps)
            if not (0.1 <= sample_fps <= 5.0):
                return error("采样率需在 0.1 ~ 5.0 fps 之间", 400)
        except (TypeError, ValueError):
            return error("采样率格式不正确", 400)
        video.sample_fps = sample_fps
    elif not video.sample_fps:
        video.sample_fps = current_app.config["VIDEO_DEFAULT_SAMPLE_FPS"]
    db.session.commit()

    if not video_pipeline_service.start_extraction(current_app._get_current_object(), video.id):
        return error("该视频已有抽帧任务在执行", 409)

    plan = video_pipeline_service.compute_sampling_plan(
        video.total_frame_count, video.fps, video.sample_fps,
        current_app.config["VIDEO_MAX_FRAMES"], current_app.config["VIDEO_MIN_FRAMES"],
    )
    return success({
        "video": video.to_dict(),
        "frameInterval": plan[0],
        "estimatedFrames": plan[1],
    }, msg="抽帧任务已启动")


@video_bp.route("/<int:video_id>/sampling-plan", methods=["GET"])
@login_required
def sampling_plan(video_id):
    """Preview estimated frame count for a given sample rate without extracting."""
    video = VideoAsset.query.get_or_404(video_id)
    sample_fps = request.args.get("sampleFps", type=float) or current_app.config["VIDEO_DEFAULT_SAMPLE_FPS"]
    interval, estimated = video_pipeline_service.compute_sampling_plan(
        video.total_frame_count, video.fps, sample_fps,
        current_app.config["VIDEO_MAX_FRAMES"], current_app.config["VIDEO_MIN_FRAMES"],
    )
    return success({
        "sampleFps": sample_fps,
        "frameInterval": interval,
        "estimatedFrames": estimated,
        "maxFrames": current_app.config["VIDEO_MAX_FRAMES"],
    })


@video_bp.route("/<int:video_id>/frames", methods=["GET"])
@login_required
def list_frames(video_id):
    video = VideoAsset.query.get_or_404(video_id)
    frames = VideoFrame.query.filter_by(video_id=video.id).order_by(VideoFrame.frame_index.asc()).all()
    # Attach task status per frame.
    result = []
    for frame in frames:
        item = frame.to_dict()
        if frame.inference_task_id:
            task = db.session.get(InferenceTask, frame.inference_task_id)
            item["taskStatus"] = task.status if task else "pending"
            if task is not None and task.status == "completed" and task.result_summary_json:
                try:
                    summary = json.loads(task.result_summary_json)
                    item["imageLevelResult"] = summary.get("imageLevelResult")
                except Exception:
                    pass
        else:
            item["taskStatus"] = "pending"
        result.append(item)
    return success({"video": video.to_dict(), "frames": result})


@video_bp.route("/<int:video_id>/infer", methods=["POST"])
@login_required
def infer_video(video_id):
    video = VideoAsset.query.get_or_404(video_id)
    if video.status in ("extracting", "inferring"):
        return error("视频正在处理中，请稍候", 409)
    if video.extracted_count <= 0:
        return error("请先完成抽帧", 400)

    data = request.get_json() or {}
    frame_ids = data.get("frameIds")
    if frame_ids:
        pending = (
            VideoFrame.query.filter(VideoFrame.video_id == video.id, VideoFrame.id.in_(frame_ids))
            .order_by(VideoFrame.frame_index.asc())
            .all()
        )
    else:
        pending = (
            VideoFrame.query.filter_by(video_id=video.id)
            .order_by(VideoFrame.frame_index.asc())
            .all()
        )
    # Only run frames without a finished task (resume semantics).
    runnable = [f for f in pending if f.frame_status != "completed"]
    if not runnable:
        return error("所选帧均已完成推理", 400)

    for frame in runnable:
        frame.frame_status = "pending"
    db.session.commit()

    if not video_pipeline_service.start_batch_inference(current_app._get_current_object(), video.id,
                                                       [frame.id for frame in runnable]):
        return error("该视频已有推理任务在执行", 409)

    return success({"frameCount": len(runnable)}, msg="批量推理任务已启动")


@video_bp.route("/<int:video_id>/status", methods=["GET"])
@login_required
def video_status(video_id):
    video = VideoAsset.query.get_or_404(video_id)
    return success(_video_progress(video))


# ────────────────────────────────────────────────────────────────────────
# Worker-level report: associate detected workers across frames with a
# greedy IoU matcher (no dedicated tracker model required) and organise
# results per worker instead of per frame.
# ────────────────────────────────────────────────────────────────────────

WORKER_LABEL_PATTERN = ("worker", "person")


def _iou(box_a, box_b) -> float:
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(0.0, (ax2 - ax1)) * max(0.0, (ay2 - ay1))
    area_b = max(0.0, (bx2 - bx1)) * max(0.0, (by2 - by1))
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _is_worker(label: str) -> bool:
    lowered = (label or "").lower()
    return any(p in lowered for p in WORKER_LABEL_PATTERN)


def _build_worker_tracks(frames, frame_width=0, frame_height=0, sample_fps=1.0):
    """Associate worker detections across frames into identity tracks.

    At 1 fps sampling workers move too much for plain IoU matching, so the
    primary cue is centre-point distance gated by frame size, with IoU as a
    secondary cue. Fragmented tracks are merged afterwards.

    Temporal gates use timestamps (seconds), not source frame indices —
    sampled frames are typically far apart in source-frame terms.
    """
    # Adaptive gate: a worker may travel up to ~30% of the frame diagonal
    # between consecutive sampled frames.
    diag = (frame_width ** 2 + frame_height ** 2) ** 0.5
    gate = diag * 0.30 if diag else 320.0
    # Allow identity to survive up to ~4 missed sampled frames (~4s at 1fps).
    max_gap_seconds = 4.0 / (sample_fps if sample_fps and sample_fps > 0 else 1.0)

    def center(box):
        return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)

    tracks = []  # {"id", "last_box", "last_timestamp", "entries"}

    for frame in frames:
        if frame.frame_status != "completed" or not frame.inference_task_id:
            continue

        objects = (
            DetectedObject.query.filter_by(task_id=frame.inference_task_id)
            .order_by(DetectedObject.object_index.asc())
            .all()
        )
        workers = [obj for obj in objects if _is_worker(obj.label_name)]
        hazards = {
            row.worker_object_id: row
            for row in HazardReasoningResult.query.filter_by(task_id=frame.inference_task_id).all()
        }

        matched_track_ids = set()
        for obj in workers:
            box = (obj.bbox_x1, obj.bbox_y1, obj.bbox_x2, obj.bbox_y2)
            cx, cy = center(box)
            ts = frame.timestamp or 0.0

            best_track, best_cost = None, float("inf")
            for track in tracks:
                if track["id"] in matched_track_ids:
                    continue
                gap = ts - track["last_timestamp"]
                if not (0 <= gap <= max_gap_seconds):
                    continue
                tcx, tcy = center(track["last_box"])
                dist = ((cx - tcx) ** 2 + (cy - tcy) ** 2) ** 0.5
                # Widen gate when sampled frames were missed.
                effective_gate = gate * (1 + 0.5 * max(0.0, gap - 1.0 / sample_fps) * sample_fps)
                iou = _iou(box, track["last_box"])
                if iou >= 0.2:
                    cost = min(dist / effective_gate, 0.9)  # IoU overlap dominates
                elif dist <= effective_gate:
                    cost = dist / effective_gate
                else:
                    continue
                if cost < best_cost:
                    best_track, best_cost = track, cost

            hazard = hazards.get(obj.id)
            entry = {
                "frameId": frame.id,
                "frameIndex": frame.frame_index,
                "timestamp": round(ts, 2),
                "inferenceTaskId": frame.inference_task_id,
                "workerObjectId": obj.id,
                "bbox": [round(v, 1) for v in box],
                "score": round(obj.score or 0.0, 4),
                "unsafeCategory": hazard.unsafe_behavior_category if hazard else None,
                "predScore": round(hazard.pred_score, 4) if hazard else None,
                "missingPpe": json.loads(hazard.missing_ppe_json) if hazard and hazard.missing_ppe_json else [],
                "isUnsafe": bool(hazard and hazard.unsafe_behavior_category and hazard.unsafe_behavior_category != "safe"),
            }

            if best_track is not None:
                best_track["last_box"] = box
                best_track["last_timestamp"] = ts
                best_track["entries"].append(entry)
                matched_track_ids.add(best_track["id"])
            else:
                track = {"id": len(tracks), "last_box": box, "last_timestamp": ts, "entries": [entry]}
                tracks.append(track)
                matched_track_ids.add(track["id"])

    # Post-merge: join track fragments whose end/start points are close in
    # space and time (missed detections split identities).
    merged = True
    while merged:
        merged = False
        for i in range(len(tracks)):
            for j in range(len(tracks)):
                if i == j:
                    continue
                a, b = tracks[i], tracks[j]
                if not a["entries"] or not b["entries"]:
                    continue
                a_end, b_start = a["entries"][-1], b["entries"][0]
                gap = b_start["timestamp"] - a_end["timestamp"]
                if not (0 < gap <= max_gap_seconds):
                    continue
                acx, acy = center(a_end["bbox"])
                bcx, bcy = center(b_start["bbox"])
                if ((acx - bcx) ** 2 + (acy - bcy) ** 2) ** 0.5 <= gate * 1.5:
                    a["entries"].extend(b["entries"])
                    a["last_box"] = b["last_box"]
                    a["last_timestamp"] = b["last_timestamp"]
                    tracks.pop(j)
                    merged = True
                    break
            if merged:
                break

    return tracks


@video_bp.route("/<int:video_id>/worker-report", methods=["GET"])
@login_required
def worker_report(video_id):
    video = VideoAsset.query.get_or_404(video_id)
    frames = (
        VideoFrame.query.filter_by(video_id=video.id)
        .order_by(VideoFrame.frame_index.asc())
        .all()
    )

    raw_tracks = _build_worker_tracks(frames, video.width or 0, video.height or 0, video.sample_fps or 1.0)

    workers = []
    for track in raw_tracks:
        entries = track["entries"]
        completed = [e for e in entries if True]  # entries only exist for completed frames
        unsafe_entries = [e for e in completed if e["isUnsafe"]]

        # Dominant unsafe category across the track.
        category_counts = {}
        for e in unsafe_entries:
            category_counts[e["unsafeCategory"]] = category_counts.get(e["unsafeCategory"], 0) + 1
        dominant = max(category_counts, key=category_counts.get) if category_counts else None

        # Missing PPE frequency.
        ppe_counts = {}
        for e in unsafe_entries:
            for ppe in e["missingPpe"]:
                ppe_counts[ppe] = ppe_counts.get(ppe, 0) + 1
        top_missing = sorted(ppe_counts.items(), key=lambda kv: kv[1], reverse=True)

        unsafe_ratio = len(unsafe_entries) / len(completed) if completed else 0.0
        workers.append({
            "trackId": track["id"],
            "firstTimestamp": completed[0]["timestamp"] if completed else 0.0,
            "lastTimestamp": completed[-1]["timestamp"] if completed else 0.0,
            "entryCount": len(completed),
            "unsafeCount": len(unsafe_entries),
            "unsafeRatio": round(unsafe_ratio, 3),
            "dominantCategory": dominant,
            "peakScore": max((e["predScore"] or 0.0) for e in unsafe_entries) if unsafe_entries else 0.0,
            "topMissingPpe": [{"name": name, "count": count} for name, count in top_missing],
            "entries": sorted(completed, key=lambda e: e["frameIndex"]),
        })

    workers.sort(key=lambda w: (-w["unsafeRatio"], -w["unsafeCount"]))
    for idx, worker in enumerate(workers):
        worker["workerNo"] = idx + 1

    total_entries = sum(w["entryCount"] for w in workers)
    total_unsafe = sum(w["unsafeCount"] for w in workers)
    summary = {
        "workerCount": len(workers),
        "unsafeWorkerCount": sum(1 for w in workers if w["unsafeCount"] > 0),
        "totalEntries": total_entries,
        "totalUnsafeEntries": total_unsafe,
        "unsafeRatio": round(total_unsafe / total_entries, 3) if total_entries else 0.0,
        "frameCount": len(frames),
    }
    return success({"summary": summary, "workers": workers})


# ────────────────────────────────────────────────────────────────────────
# Live capture: video sources, sessions, preview and results.
# The original upload/extract/infer/frames/worker-report endpoints above
# are untouched; everything below is additive under /api/video.
# ────────────────────────────────────────────────────────────────────────


def _source_payload_or_error(source_id: int):
    source = db.session.get(VideoSource, source_id)
    if source is None:
        return None, error("视频源不存在", 404)
    return source, None


@video_bp.route("/sources", methods=["GET"])
@login_required
def list_video_sources():
    keyword = (request.args.get("keyword") or "").strip()
    query = VideoSource.query
    if keyword:
        like = f"%{keyword}%"
        query = query.filter(VideoSource.name.like(like))
    sources = query.order_by(VideoSource.id.asc()).all()
    return table_data([row.to_dict() for row in sources], len(sources))


@video_bp.route("/sources", methods=["POST"])
@login_required
def create_video_source():
    data = request.get_json() or {}
    name = (data.get("name") or "").strip()
    main_url = (data.get("mainUrl") or "").strip()
    if not name:
        return error("视频源名称不能为空", 400)
    if not main_url:
        return error("主码流地址不能为空", 400)

    sample_fps = data.get("sampleFps")
    if sample_fps is not None:
        try:
            sample_fps = float(sample_fps)
        except (TypeError, ValueError):
            return error("采样率格式不正确", 400)
        if not (current_app.config["LIVE_SAMPLE_FPS_MIN"] <= sample_fps <= current_app.config["LIVE_SAMPLE_FPS_MAX"]):
            return error("采样率超出允许范围", 400)

    source = VideoSource(
        name=name,
        main_url=main_url,
        sub_url=(data.get("subUrl") or "").strip() or None,
        username=(data.get("username") or "").strip() or None,
        password=(data.get("password") or None),
        sample_fps=sample_fps if sample_fps is not None else current_app.config["LIVE_DEFAULT_SAMPLE_FPS"],
        enabled=bool(data.get("enabled", True)),
        remark=(data.get("remark") or "").strip() or None,
        creator_id=get_current_user_id(),
    )
    db.session.add(source)
    db.session.commit()
    return success(source.to_dict(), msg="视频源已创建")


@video_bp.route("/sources/<int:source_id>", methods=["PATCH"])
@login_required
def update_video_source(source_id):
    source, err = _source_payload_or_error(source_id)
    if err:
        return err
    data = request.get_json() or {}

    if "name" in data:
        name = (data.get("name") or "").strip()
        if not name:
            return error("视频源名称不能为空", 400)
        source.name = name
    if "mainUrl" in data:
        main_url = (data.get("mainUrl") or "").strip()
        if not main_url:
            return error("主码流地址不能为空", 400)
        source.main_url = main_url
    if "subUrl" in data:
        source.sub_url = (data.get("subUrl") or "").strip() or None
    if "password" in data and data.get("password"):
        # Empty/absent password keeps the stored credentials untouched (the
        # UI never re-displays them); only a non-empty value replaces them.
        source.password = data.get("password")
        if data.get("username"):
            source.username = data.get("username").strip() or None
    if "username" in data and "password" not in data:
        source.username = (data.get("username") or "").strip() or None
    if data.get("clearCredentials"):
        # Explicit opt-in to remove stored credentials entirely.
        source.username = None
        source.password = None
    if "sampleFps" in data and data.get("sampleFps") is not None:
        try:
            fps = float(data["sampleFps"])
        except (TypeError, ValueError):
            return error("采样率格式不正确", 400)
        if not (current_app.config["LIVE_SAMPLE_FPS_MIN"] <= fps <= current_app.config["LIVE_SAMPLE_FPS_MAX"]):
            return error("采样率超出允许范围", 400)
        source.sample_fps = fps
    if "enabled" in data:
        source.enabled = bool(data.get("enabled"))
    if "remark" in data:
        source.remark = (data.get("remark") or "").strip() or None

    db.session.commit()
    return success(source.to_dict(), msg="视频源已更新")


@video_bp.route("/sources/<int:source_id>", methods=["DELETE"])
@login_required
def delete_video_source(source_id):
    source, err = _source_payload_or_error(source_id)
    if err:
        return err
    active = VideoSession.query.filter(
        VideoSession.source_id == source_id,
        VideoSession.status.in_(live_video_service.ACTIVE_SESSION_STATUSES),
    ).first()
    if active is not None:
        return error("该视频源存在活动会话，请先停止采集", 409)

    # Deleting a source removes its session history and live evidence
    # (rows, inference tasks, image files) explicitly so MySQL and SQLite
    # behave the same.  Offline video assets are unaffected.
    app = current_app._get_current_object()
    sessions = VideoSession.query.filter_by(source_id=source_id).all()
    session_ids = [row.id for row in sessions]
    if session_ids:
        recs = LiveFrameInference.query.filter(LiveFrameInference.session_id.in_(session_ids)).all()
        task_ids = [row.inference_task_id for row in recs if row.inference_task_id]
        asset_ids = [row.image_asset_id for row in recs if row.image_asset_id]
        if task_ids:
            InferenceTask.query.filter(InferenceTask.parent_task_id.in_(task_ids)).delete(synchronize_session=False)
            InferenceTask.query.filter(InferenceTask.id.in_(task_ids)).delete(synchronize_session=False)
        LiveFrameInference.query.filter(LiveFrameInference.session_id.in_(session_ids)).delete(synchronize_session=False)
        if asset_ids:
            for asset in ImageAsset.query.filter(ImageAsset.id.in_(asset_ids)).all():
                full_path = os.path.join(app.config["UPLOAD_FOLDER"], asset.file_path)
                if os.path.isfile(full_path):
                    try:
                        os.remove(full_path)
                    except OSError:
                        pass
                db.session.delete(asset)
        VideoSession.query.filter(VideoSession.id.in_(session_ids)).delete(synchronize_session=False)
    db.session.delete(source)
    db.session.commit()
    return success(msg="视频源已删除（含其历史会话与实时证据）")


@video_bp.route("/sources/<int:source_id>/test", methods=["POST"])
@login_required
def test_video_source(source_id):
    source, err = _source_payload_or_error(source_id)
    if err:
        return err
    data = request.get_json() or {}
    stream = data.get("stream", "main")
    url = source.sub_url if stream == "sub" and source.sub_url else source.main_url
    if not url:
        return error("该视频源没有可测试的流地址", 400)

    timeout = min(float(data.get("timeout") or current_app.config["LIVE_CONNECT_TIMEOUT"]), 30.0)
    result = probe_stream(
        url=url,
        username=source.username,
        password=source.password,
        ffmpeg_path=current_app.config["LIVE_FFMPEG_PATH"],
        transport=current_app.config["LIVE_FFMPEG_TRANSPORT"],
        connect_timeout=timeout,
        probe_size=current_app.config["LIVE_FFMPEG_PROBE_SIZE"],
        analyze_duration=current_app.config["LIVE_FFMPEG_ANALYZE_DURATION"],
    )
    result["url"] = source.to_dict()["mainUrl"] if stream == "main" else source.to_dict()["subUrl"]
    return success(result, msg="测试完成" if result.get("ok") else "连接失败")


@video_bp.route("/sources/<int:source_id>/sessions", methods=["POST"])
@login_required
def create_video_session(source_id):
    source, err = _source_payload_or_error(source_id)
    if err:
        return err
    data = request.get_json() or {}
    sample_fps = data.get("sampleFps")
    if sample_fps is not None:
        try:
            sample_fps = float(sample_fps)
        except (TypeError, ValueError):
            return error("采样率格式不正确", 400)

    session_payload, err_msg = live_video_service.start_session(
        current_app._get_current_object(),
        source_id,
        enable_inference=bool(data.get("enableInference", False)),
        sample_fps=sample_fps,
        stream=data.get("stream", "main"),
        creator_id=get_current_user_id(),
    )
    if session_payload is None:
        return error(err_msg or "会话启动失败", 400)
    return success(session_payload, msg="采集会话已启动")


@video_bp.route("/sessions", methods=["GET"])
@login_required
def list_video_sessions():
    status_filter = request.args.get("status", "all")
    page = request.args.get("pageNum", 1, type=int)
    page_size = request.args.get("pageSize", 20, type=int)
    query = VideoSession.query
    if status_filter == "active":
        query = query.filter(VideoSession.status.in_(live_video_service.ACTIVE_SESSION_STATUSES))
    elif status_filter not in ("all", ""):
        query = query.filter(VideoSession.status == status_filter)
    pagination = query.order_by(VideoSession.id.desc()).paginate(page=page, per_page=page_size, error_out=False)
    rows = []
    for session in pagination.items:
        item = session.to_dict()
        if session.status in live_video_service.ACTIVE_SESSION_STATUSES:
            item["metrics"] = live_video_service.session_metrics(current_app._get_current_object(), session.id)
        rows.append(item)
    return table_data(rows, pagination.total)


@video_bp.route("/sessions/<int:session_id>", methods=["GET"])
@login_required
def get_video_session(session_id):
    session = db.session.get(VideoSession, session_id)
    if session is None:
        return error("会话不存在", 404)
    payload = session.to_dict()
    payload["metrics"] = live_video_service.session_metrics(current_app._get_current_object(), session_id)

    # Stage timings of the most recent finished frame task, for the status area.
    latest_rec = (
        LiveFrameInference.query.filter_by(session_id=session_id)
        .order_by(LiveFrameInference.id.desc())
        .first()
    )
    if latest_rec is not None and latest_rec.inference_task_id:
        task = db.session.get(InferenceTask, latest_rec.inference_task_id)
        if task is not None:
            from app.models.inference import InferenceStageRun
            stages = []
            for stage in InferenceStageRun.query.filter_by(task_id=task.id).order_by(InferenceStageRun.id.asc()).all():
                duration = None
                if stage.start_time and stage.finish_time:
                    duration = round((stage.finish_time - stage.start_time).total_seconds(), 2)
                stages.append({"stage": stage.stage_name, "status": stage.status, "durationSeconds": duration})
            payload["latestTaskStages"] = stages
    return success(payload)


@video_bp.route("/sessions/<int:session_id>/inference", methods=["PATCH"])
@login_required
def update_session_inference(session_id):
    data = request.get_json() or {}
    if "enabled" not in data:
        return error("缺少 enabled 字段", 400)
    sample_fps = data.get("sampleFps")
    if sample_fps is not None:
        try:
            sample_fps = float(sample_fps)
        except (TypeError, ValueError):
            return error("采样率格式不正确", 400)
    ok, err_msg = live_video_service.set_inference_enabled(
        current_app._get_current_object(),
        session_id,
        enabled=bool(data.get("enabled")),
        sample_fps=sample_fps,
    )
    if not ok:
        return error(err_msg or "操作失败", 409)
    session = db.session.get(VideoSession, session_id)
    return success(session.to_dict(), msg="推理已开启" if data.get("enabled") else "推理已暂停")


@video_bp.route("/sessions/<int:session_id>/stop", methods=["POST"])
@login_required
def stop_video_session(session_id):
    ok, err_msg = live_video_service.stop_session(current_app._get_current_object(), session_id)
    if not ok:
        return error(err_msg or "停止失败", 404)
    session = db.session.get(VideoSession, session_id)
    return success(session.to_dict(), msg="采集已停止")


@video_bp.route("/sessions/<int:session_id>/preview-ticket", methods=["POST"])
@login_required
def create_preview_ticket(session_id):
    session = db.session.get(VideoSession, session_id)
    if session is None:
        return error("会话不存在", 404)
    if session.status not in live_video_service.ACTIVE_SESSION_STATUSES:
        return error("会话未在运行，无法预览", 409)
    ticket = live_video_service.issue_preview_ticket(
        current_app._get_current_object(), session_id, get_current_user_id()
    )
    return success({
        "ticket": ticket,
        "expiresInSeconds": current_app.config["LIVE_PREVIEW_TICKET_TTL"],
        "previewPath": f"/api/video/sessions/{session_id}/preview",
    })


@video_bp.route("/sessions/<int:session_id>/preview")
def preview_session(session_id):
    """MJPEG live preview.

    Authenticated via a short-lived preview ticket (``?ticket=``) instead of a
    long-lived login token in the URL.  The endpoint re-checks the session
    state on every connection, so stopping the session revokes the stream.
    """
    ticket = request.args.get("ticket")
    if not ticket or not live_video_service.validate_preview_ticket(
        current_app._get_current_object(), ticket, session_id
    ):
        return error("预览凭证无效或已过期", 401)

    session = db.session.get(VideoSession, session_id)
    if session is None:
        return error("会话不存在", 404)
    if session.status not in live_video_service.ACTIVE_SESSION_STATUSES:
        return error("会话未在运行", 409)
    capture = live_video_service.get_active_capture(session_id)
    if capture is None:
        return error("会话运行实例不存在", 409)

    slots = _preview_semaphore()
    if not slots.acquire(blocking=False):
        return error("预览连接数已达上限，请稍后再试", 429)

    app = current_app._get_current_object()
    fps = float(app.config["LIVE_PREVIEW_FPS"])
    max_width = int(app.config["LIVE_PREVIEW_MAX_WIDTH"])
    quality = int(app.config["LIVE_PREVIEW_JPEG_QUALITY"])

    def _stream():
        try:
            with app.app_context():
                yield from iter_mjpeg_preview(capture, fps, max_width, quality)
        finally:
            slots.release()

    response = Response(
        stream_with_context(_stream()),
        mimetype=f"multipart/x-mixed-replace; boundary={PREVIEW_BOUNDARY}",
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Accel-Buffering"] = "no"
    return response


@video_bp.route("/sessions/<int:session_id>/results", methods=["GET"])
@login_required
def list_session_results(session_id):
    session = db.session.get(VideoSession, session_id)
    if session is None:
        return error("会话不存在", 404)
    cursor = request.args.get("cursor", type=int)
    limit = request.args.get("limit", 20, type=int)
    data = live_video_service.list_results(current_app._get_current_object(), session_id, cursor, limit)
    total = LiveFrameInference.query.filter_by(session_id=session_id).count()
    return table_data(data["items"], total, meta={
        "hasMore": data["hasMore"],
        "nextCursor": data["nextCursor"],
        "sessionId": session_id,
    })
