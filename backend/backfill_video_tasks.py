"""One-off backfill: organise historical video frame tasks under a parent
video_pipeline task, and tag legacy image tasks explicitly as image tasks.

Run:  python backfill_video_tasks.py
"""

from app import create_app
from app.extensions import db
from app.models.inference import InferenceTask
from app.models.video import VideoAsset, VideoFrame


def backfill():
    app = create_app()
    with app.app_context():
        videos = VideoAsset.query.all()
        print(f"videos: {len(videos)}")

        for video in videos:
            frames = (
                VideoFrame.query.filter_by(video_id=video.id)
                .order_by(VideoFrame.frame_index.asc())
                .all()
            )
            frame_task_ids = [f.inference_task_id for f in frames if f.inference_task_id]
            if not frame_task_ids:
                print(f"video {video.id}: no frame tasks, skip")
                continue

            # Reuse an existing parent if we created one before (idempotent).
            parent = (
                InferenceTask.query.filter_by(pipeline_type="video_pipeline")
                .filter(InferenceTask.task_name.like(f"video_{video.id}_%"))
                .first()
            )
            if parent is None:
                parent = InferenceTask(
                    task_name=f"video_{video.id}_{video.file_name}",
                    image_id=None,
                    pipeline_type="video_pipeline",
                    status="completed",
                    current_stage="done",
                    request_json='{"videoId": %d, "backfilled": true}' % video.id,
                    creator_id=video.creator_id or 0,
                    finish_time=video.create_time,
                )
                db.session.add(parent)
                db.session.flush()
                print(f"video {video.id}: created parent task #{parent.id}")

            count = 0
            for task_id in frame_task_ids:
                task = db.session.get(InferenceTask, task_id)
                if task is not None and task.parent_task_id is None:
                    task.parent_task_id = parent.id
                    count += 1
            print(f"video {video.id}: linked {count} frame tasks -> parent #{parent.id}")

        # Tag standalone single-image tasks so video/image are distinguishable.
        tagged = 0
        legacy = InferenceTask.query.filter(
            InferenceTask.parent_task_id.is_(None),
            InferenceTask.pipeline_type.notin_(["video_pipeline"]),
        ).all()
        for task in legacy:
            if task.image is not None and task.image.source_type == "video_frame":
                task.pipeline_type = "video_frame_task"
                tagged += 1
        print(f"relabelled {tagged} leftover frame tasks as video_frame_task")

        db.session.commit()
        print("backfill done")


if __name__ == "__main__":
    backfill()
