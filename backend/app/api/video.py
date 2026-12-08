import json
import os

import cv2
from flask import Blueprint, current_app, request

from app.extensions import db
from app.models.inference import DetectedObject, HazardReasoningResult, InferenceTask
from app.models.video import VideoAsset, VideoFrame
from app.services.inference_service import InferenceOrchestrator
from app.services import video_pipeline_service
from app.utils.auth import get_current_user_id, login_required
from app.utils.file_utils import save_uploaded_video
from app.utils.response import error, success, table_data

video_bp = Blueprint("video", __name__)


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
