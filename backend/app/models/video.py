from datetime import datetime
import json

from app.extensions import db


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
