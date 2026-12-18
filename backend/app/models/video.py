from datetime import datetime
import json
import re

from app.extensions import db


def mask_rtsp_url(url: str | None) -> str | None:
    """Hide user:password credentials inside an RTSP/HTTP URL for display."""
    if not url:
        return url
    return re.sub(r"(?<=://)[^/@]*@([A-Za-z0-9_.\-]+(?:[:/]|$))", r"***@\1", url)


class VideoAsset(db.Model):
    __tablename__ = "video_asset"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    file_name = db.Column(db.String(256), nullable=False)
    file_path = db.Column(db.String(512), nullable=False)
    file_url = db.Column(db.String(512))
    file_size = db.Column(db.BigInteger, default=0)
    md5 = db.Column(db.String(64))
    duration = db.Column(db.Float, default=0.0)          # seconds
    fps = db.Column(db.Float, default=0.0)               # source fps
    width = db.Column(db.Integer, default=0)
    height = db.Column(db.Integer, default=0)
    total_frame_count = db.Column(db.Integer, default=0)
    sample_fps = db.Column(db.Float, default=1.0)        # sampling rate used for extraction
    frame_interval = db.Column(db.Integer, default=0)    # take 1 frame every N source frames
    extracted_count = db.Column(db.Integer, default=0)
    status = db.Column(db.String(16), default="pending")  # pending/extracting/extracted/inferring/completed/failed
    error_message = db.Column(db.Text)
    creator_id = db.Column(db.Integer, default=0)
    create_time = db.Column(db.DateTime, default=datetime.now)

    frames = db.relationship("VideoFrame", backref="video", lazy="dynamic", cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id,
            "fileName": self.file_name,
            "filePath": self.file_path,
            "fileUrl": self.file_url,
            "fileSize": self.file_size,
            "md5": self.md5,
            "duration": round(self.duration or 0.0, 2),
            "fps": round(self.fps or 0.0, 2),
            "width": self.width,
            "height": self.height,
            "totalFrameCount": self.total_frame_count,
            "sampleFps": self.sample_fps,
            "frameInterval": self.frame_interval,
            "extractedCount": self.extracted_count,
            "status": self.status,
            "errorMessage": self.error_message,
            "creatorId": self.creator_id,
            "createTime": self.create_time.strftime("%Y-%m-%d %H:%M:%S") if self.create_time else None,
        }


class VideoFrame(db.Model):
    __tablename__ = "video_frame"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    video_id = db.Column(db.Integer, db.ForeignKey("video_asset.id", ondelete="CASCADE"), nullable=False, index=True)
    frame_index = db.Column(db.Integer, default=0)        # source frame position
    timestamp = db.Column(db.Float, default=0.0)          # seconds
    image_asset_id = db.Column(db.Integer, db.ForeignKey("image_asset.id", ondelete="SET NULL"), nullable=True, index=True)
    inference_task_id = db.Column(db.Integer, db.ForeignKey("inference_task.id", ondelete="SET NULL"), nullable=True, index=True)
    frame_status = db.Column(db.String(16), default="pending")  # pending/completed/failed
    create_time = db.Column(db.DateTime, default=datetime.now)

    image_asset = db.relationship("ImageAsset")
    inference_task = db.relationship("InferenceTask")

    def to_dict(self, with_image=True):
        payload = {
            "id": self.id,
            "videoId": self.video_id,
            "frameIndex": self.frame_index,
            "timestamp": round(self.timestamp or 0.0, 3),
            "imageAssetId": self.image_asset_id,
            "inferenceTaskId": self.inference_task_id,
            "frameStatus": self.frame_status,
            "createTime": self.create_time.strftime("%Y-%m-%d %H:%M:%S") if self.create_time else None,
        }
        if with_image and self.image_asset is not None:
            payload["image"] = self.image_asset.to_dict()
        return payload


class VideoSource(db.Model):
    """A real-time camera source (RTSP URLs, optional credentials, sampling defaults).

    Credentials are stored for capture use but never returned by the API;
    ``to_dict`` exposes masked URLs plus a ``hasCredential`` flag only.
    """

    __tablename__ = "video_source"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(128), nullable=False)
    main_url = db.Column(db.String(512), nullable=False)
    sub_url = db.Column(db.String(512))
    username = db.Column(db.String(128))
    password = db.Column(db.String(256))
    sample_fps = db.Column(db.Float, default=0.2)
    enabled = db.Column(db.Boolean, default=True)
    remark = db.Column(db.String(256))
    creator_id = db.Column(db.Integer, default=0)
    create_time = db.Column(db.DateTime, default=datetime.now)
    update_time = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    def to_dict(self, masked=True) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "mainUrl": mask_rtsp_url(self.main_url) if masked else self.main_url,
            "subUrl": mask_rtsp_url(self.sub_url) if masked else self.sub_url,
            "hasMainCredentials": bool(self.username or self.password),
            "username": self.username if not masked else None,
            "sampleFps": self.sample_fps,
            "enabled": bool(self.enabled),
            "remark": self.remark,
            "creatorId": self.creator_id,
            "createTime": self.create_time.strftime("%Y-%m-%d %H:%M:%S") if self.create_time else None,
            "updateTime": self.update_time.strftime("%Y-%m-%d %H:%M:%S") if self.update_time else None,
        }


class VideoSession(db.Model):
    """One live capture session bound to a single ``VideoSource``.

    ``status`` follows the lifecycle connecting / streaming / reconnecting /
    stopping / stopped / failed.  Inference enablement is tracked separately
    so preview can keep running while inference is paused.
    """

    __tablename__ = "video_session"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    source_id = db.Column(db.Integer, db.ForeignKey("video_source.id", ondelete="CASCADE"), nullable=False, index=True)
    status = db.Column(db.String(16), default="connecting", index=True)
    stream_url = db.Column(db.String(512))
    inference_enabled = db.Column(db.Boolean, default=False)
    capture_backend = db.Column(db.String(16), default="unknown")  # ffmpeg / opencv / unknown
    capture_backend_source = db.Column(db.String(32), default="unknown")  # configured / path / imageio-ffmpeg / opencv-bundled / unknown
    sample_fps = db.Column(db.Float, default=0.2)
    started_at = db.Column(db.DateTime, default=datetime.now)
    stopped_at = db.Column(db.DateTime)
    last_error = db.Column(db.Text)
    reconnect_count = db.Column(db.Integer, default=0)
    frames_received = db.Column(db.Integer, default=0)
    last_frame_seq = db.Column(db.Integer, default=0)
    inference_total = db.Column(db.Integer, default=0)
    inference_completed = db.Column(db.Integer, default=0)
    inference_failed = db.Column(db.Integer, default=0)
    skipped_frames = db.Column(db.Integer, default=0)
    created_by = db.Column(db.Integer, default=0)
    create_time = db.Column(db.DateTime, default=datetime.now)

    source = db.relationship("VideoSource")

    ACTIVE_STATUSES = ("connecting", "streaming", "reconnecting", "stopping")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "sourceId": self.source_id,
            "sourceName": self.source.name if self.source else None,
            "status": self.status,
            "inferenceEnabled": bool(self.inference_enabled),
            "captureBackend": self.capture_backend,
            "captureBackendSource": self.capture_backend_source,
            "sampleFps": self.sample_fps,
            "startedAt": self.started_at.strftime("%Y-%m-%d %H:%M:%S") if self.started_at else None,
            "stoppedAt": self.stopped_at.strftime("%Y-%m-%d %H:%M:%S") if self.stopped_at else None,
            "lastError": self.last_error,
            "reconnectCount": self.reconnect_count or 0,
            "framesReceived": self.frames_received or 0,
            "lastFrameSeq": self.last_frame_seq or 0,
            "inferenceTotal": self.inference_total or 0,
            "inferenceCompleted": self.inference_completed or 0,
            "inferenceFailed": self.inference_failed or 0,
            "skippedFrames": self.skipped_frames or 0,
            "createdBy": self.created_by,
            "createTime": self.create_time.strftime("%Y-%m-%d %H:%M:%S") if self.create_time else None,
        }


class LiveFrameInference(db.Model):
    """Persisted evidence row linking one sampled live frame to its inference task.

    Only frames actually fed into inference are recorded here; all other
    decoded frames stay in memory.  Rows bind ``sessionId`` / ``frameSeq`` /
    ``taskId`` together so results and detection boxes overlay exactly the
    evidence frame they were produced from.
    """

    __tablename__ = "live_frame_inference"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    session_id = db.Column(db.Integer, db.ForeignKey("video_session.id", ondelete="CASCADE"), nullable=False, index=True)
    frame_seq = db.Column(db.Integer, nullable=False, index=True)
    source_ts = db.Column(db.Float)                       # camera-side timestamp when trustworthy
    received_at = db.Column(db.DateTime, default=datetime.now, index=True)  # backend receive time (display baseline)
    image_asset_id = db.Column(db.Integer, db.ForeignKey("image_asset.id", ondelete="SET NULL"), nullable=True, index=True)
    inference_task_id = db.Column(db.Integer, db.ForeignKey("inference_task.id", ondelete="SET NULL"), nullable=True, index=True)
    status = db.Column(db.String(16), default="pending", index=True)  # pending/running/completed/failed/cancelled
    submitted_at = db.Column(db.DateTime)
    finished_at = db.Column(db.DateTime)
    create_time = db.Column(db.DateTime, default=datetime.now)

    image_asset = db.relationship("ImageAsset")
    inference_task = db.relationship("InferenceTask")

    def to_dict(self, with_image=True, with_result=True) -> dict:
        payload = {
            "id": self.id,
            "sessionId": self.session_id,
            "frameSeq": self.frame_seq,
            "sourceTs": self.source_ts,
            "receivedAt": self.received_at.strftime("%Y-%m-%d %H:%M:%S") if self.received_at else None,
            "imageAssetId": self.image_asset_id,
            "inferenceTaskId": self.inference_task_id,
            "status": self.status,
            "submittedAt": self.submitted_at.strftime("%Y-%m-%d %H:%M:%S") if self.submitted_at else None,
            "finishedAt": self.finished_at.strftime("%Y-%m-%d %H:%M:%S") if self.finished_at else None,
        }
        if with_image and self.image_asset is not None:
            payload["image"] = self.image_asset.to_dict()
        if with_result and self.inference_task is not None:
            task = self.inference_task
            payload["taskStatus"] = task.status
            payload["currentStage"] = task.current_stage
            payload["errorMessage"] = task.error_message
            if task.status == "completed" and task.result_summary_json:
                try:
                    summary = json.loads(task.result_summary_json)
                    payload["imageLevelResult"] = summary.get("imageLevelResult")
                    payload["unsafeBehaviorResults"] = summary.get("unsafeBehaviorResults", [])
                except Exception:
                    pass
        return payload
