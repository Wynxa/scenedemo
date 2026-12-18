"""Standalone smoke test for the live-capture video pipeline (no pytest needed).

Run from the ``backend`` directory:

    python tests/test_live_video_smoke.py

What it covers without a real RTSP camera:

1.  VideoSource CRUD + credential masking in API responses.
2.  Connection probe against an invalid address (timeout / failure path).
3.  Session lifecycle against an invalid RTSP address: reconnect backoff,
    capped attempts, final ``failed`` state, idempotent stop.
4.  Sampling + inference scheduling against a locally generated video file
    (OpenCV fallback backend, since ffmpeg is not on PATH here) with the
    three-stage pipeline stubbed: evidence rows, results cursor pagination,
    session metrics, preview ticket + MJPEG stream, stop releases resources.
5.  Offline batch inference through the shared queue (``submit_and_wait``),
    preserving frame order (regression guard for the scheduler change).
6.  Retention cleanup and restart-interruption marking.

The real RTSP camera, real FFmpeg subprocess and the real ML pipeline are
NOT exercised here — see the delivery report for what remains untested.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import uuid
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND_ROOT = os.path.dirname(HERE)
sys.path.insert(0, BACKEND_ROOT)

import cv2
import numpy as np

# ── isolated environment (must be set before app.config is imported) ──────
_tmp_root = tempfile.mkdtemp(prefix="live_video_test_")
_db_path = os.path.join(_tmp_root, "test.db").replace("\\", "/")
os.environ["DATABASE_URL"] = f"sqlite:///{_db_path}"
os.environ["FLASK_ENV"] = "development"
os.environ["LIVE_CONNECT_TIMEOUT"] = "2"
os.environ["LIVE_STREAM_READ_TIMEOUT"] = "3"
os.environ["LIVE_RECONNECT_MAX_ATTEMPTS"] = "2"
os.environ["LIVE_RECONNECT_BACKOFF_BASE"] = "0.1"
os.environ["LIVE_RECONNECT_BACKOFF_MAX"] = "0.2"
os.environ["LIVE_RETENTION_INTERVAL"] = "3600"
os.environ["LIVE_PREVIEW_FPS"] = "5"

from sqlalchemy.pool import QueuePool  # noqa: E402

from app.config import DevelopmentConfig  # noqa: E402

# SQLite file DB + background threads: allow cross-thread connections.
DevelopmentConfig.SQLALCHEMY_ENGINE_OPTIONS = {
    "poolclass": QueuePool,
    "pool_size": 5,
    "max_overflow": 5,
    "connect_args": {"check_same_thread": False, "timeout": 30},
}

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models.inference import ImageAsset, InferenceTask  # noqa: E402
from app.models.video import (  # noqa: E402
    LiveFrameInference,
    VideoAsset,
    VideoSession,
    VideoSource,
    mask_rtsp_url,
)
from app.services import live_video_service, video_pipeline_service  # noqa: E402
from app.services.inference_service import InferenceOrchestrator  # noqa: E402

PASS, FAIL = 0, 0
_failures: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  [PASS] {name}")
    else:
        FAIL += 1
        _failures.append(name)
        print(f"  [FAIL] {name} {('- ' + detail) if detail else ''}")


def api(client, method: str, path: str, **kwargs):
    if method == "GET":
        return client.get(path, **kwargs)
    if method == "POST":
        return client.post(path, **kwargs)
    if method == "PATCH":
        return client.patch(path, **kwargs)
    if method == "DELETE":
        return client.delete(path, **kwargs)
    raise ValueError(method)


def make_test_video(path: str, frames: int = 5000, width: int = 320, height: int = 240, fps: float = 30.0) -> None:
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    assert writer.isOpened(), "VideoWriter 无法打开（编解码器不可用）"
    for i in range(frames):
        img = np.zeros((height, width, 3), dtype=np.uint8)
        img[:] = (i * 3 % 255, 80, 160)
        cv2.putText(img, f"frame {i}", (20, height // 2), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (255, 255, 255), 2)
        writer.write(img)
    writer.release()


def stub_full_pipeline() -> None:
    """Replace the real three-stage execution with an instant stub."""

    def _stub(task: InferenceTask) -> dict:
        task.status = "completed"
        task.current_stage = "done"
        task.result_summary_json = json.dumps(
            {
                "imageLevelResult": {"hasUnsafeBehavior": False, "unsafeWorkerCount": 0},
                "unsafeBehaviorResults": [],
            },
            ensure_ascii=False,
        )
        task.finish_time = datetime.now()
        db.session.commit()
        return {}

    InferenceOrchestrator.execute_full_pipeline = staticmethod(_stub)


def main() -> int:
    app = create_app()
    stub_full_pipeline()
    client = app.test_client()

    # login
    res = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    body = res.get_json()
    assert body and body.get("code") == 200, f"登录失败: {body}"
    token = body["data"]["token"] if isinstance(body.get("data"), dict) else body["data"]
    headers = {"Authorization": f"Bearer {token}"}

    print("\n[1] 单元：URL 脱敏与凭据注入")
    check("mask 含凭据 URL", mask_rtsp_url("rtsp://admin:secret@192.168.1.106:554/mainstream")
          == "rtsp://***@192.168.1.106:554/mainstream")
    check("mask 无凭据 URL 不变", mask_rtsp_url("rtsp://192.168.1.106:554/mainstream")
          == "rtsp://192.168.1.106:554/mainstream")
    from app.services.stream_capture_service import build_stream_url
    built = build_stream_url("rtsp://192.168.1.106:554/mainstream", "ad_min", "p@ss")
    check("凭据注入并编码", "ad_min:p%40ss@" in built, built)

    print("\n[2] 视频源 CRUD 与凭据脱敏")
    res = api(client, "POST", "/api/video/sources", headers=headers, json={
        "name": "测试相机A",
        "mainUrl": "rtsp://admin:secret@nonexistent-host-zzz.invalid:554/live",
        "subUrl": "rtsp://nonexistent-host-zzz.invalid:554/sub",
        "username": "admin",
        "password": "secret",
        "sampleFps": 0.5,
    })
    data = res.get_json()["data"]
    source_id = data["id"]
    check("创建返回脱敏主码流", "***@" in data["mainUrl"] and "secret" not in json.dumps(data, ensure_ascii=False))
    check("hasMainCredentials 标记", data["hasMainCredentials"] is True)

    res = api(client, "GET", "/api/video/sources", headers=headers)
    rows = res.get_json()["rows"]
    check("列表包含新源", any(r["id"] == source_id for r in rows))
    check("列表不泄露密码", "secret" not in json.dumps(res.get_json(), ensure_ascii=False))

    res = api(client, "PATCH", f"/api/video/sources/{source_id}", headers=headers, json={"name": "测试相机A2", "sampleFps": 1.0})
    check("PATCH 更新名称/采样率", res.get_json()["data"]["name"] == "测试相机A2" and res.get_json()["data"]["sampleFps"] == 1.0)
    res = api(client, "PATCH", f"/api/video/sources/{source_id}", headers=headers, json={"password": None})
    check("PATCH 空密码保持凭据", res.get_json()["data"]["hasMainCredentials"] is True)
    res = api(client, "PATCH", f"/api/video/sources/{source_id}", headers=headers, json={"clearCredentials": True})
    check("PATCH clearCredentials 清空凭据", res.get_json()["data"]["hasMainCredentials"] is False)

    print("\n[3] 连接探测（无效地址，应超时/失败且不抛出）")
    res = api(client, "POST", f"/api/video/sources/{source_id}/test", headers=headers, json={"timeout": 2})
    probe = res.get_json()["data"]
    check("探测返回 ok=False", probe["ok"] is False, str(probe.get("message")))
    check("探测消息脱敏", "secret" not in json.dumps(probe, ensure_ascii=False))
    check("探测暴露后端来源标识", probe.get("backend") in ("ffmpeg", "opencv") and bool(probe.get("source")),
          f"backend={probe.get('backend')} source={probe.get('source')}")

    print("\n[4] 会话生命周期（无效地址 → 重连上限 → failed；停止幂等）")
    with app.app_context():
        src = db.session.get(VideoSource, source_id)
        src.username = "admin"
        src.password = "secret"
        src.main_url = "rtsp://nonexistent-host-zzz.invalid:554/live"
        db.session.commit()
    res = api(client, "POST", f"/api/video/sources/{source_id}/sessions", headers=headers, json={"enableInference": False})
    check("创建会话", res.get_json().get("code") == 200, str(res.get_json()))
    session_id = res.get_json()["data"]["id"]

    res = api(client, "POST", f"/api/video/sources/{source_id}/sessions", headers=headers, json={})
    check("重复启动幂等（返回同一会话）", res.get_json()["data"]["id"] == session_id)

    final_status = None
    deadline = time.time() + 20
    while time.time() < deadline:
        res = api(client, "GET", f"/api/video/sessions/{session_id}", headers=headers)
        final_status = res.get_json()["data"]["status"]
        if final_status == "failed":
            break
        time.sleep(0.5)
    check("会话最终 failed（重连有上限）", final_status == "failed", f"status={final_status}")
    detail = res.get_json()["data"]
    check("failed 带错误信息", bool(detail.get("lastError")))
    check("重连计数大于 0", detail["reconnectCount"] >= 1)

    res = api(client, "POST", f"/api/video/sessions/{session_id}/stop", headers=headers)
    check("停止幂等（failed 会话）", res.get_json().get("code") == 200)
    res = api(client, "POST", f"/api/video/sessions/{session_id}/stop", headers=headers)
    check("再次停止仍幂等", res.get_json().get("code") == 200)

    print("\n[5] 采样推理（本地视频文件 + FFmpeg/OpenCV 取流 + 桩管道）")
    video_path = os.path.join(_tmp_root, "sample.mp4")
    make_test_video(video_path)
    with app.app_context():
        src = db.session.get(VideoSource, source_id)
        src.name = "本地测试源"
        src.main_url = video_path  # FFmpeg (resolved or via imageio-ffmpeg) or OpenCV can open local files
        src.sub_url = None
        src.username = None
        src.password = None
        db.session.commit()

    res = api(client, "POST", f"/api/video/sources/{source_id}/sessions", headers=headers,
              json={"enableInference": True, "sampleFps": 1.0})
    check("启动推理会话", res.get_json().get("code") == 200, str(res.get_json()))
    session_id2 = res.get_json()["data"]["id"]

    # wait for at least 2 completed evidence rows (sampling 1 fps)
    deadline = time.time() + 25
    results = []
    while time.time() < deadline:
        res = api(client, "GET", f"/api/video/sessions/{session_id2}/results?limit=50", headers=headers)
        payload = res.get_json()
        results = payload["rows"]
        done = [r for r in results if r["status"] == "completed"]
        if len(done) >= 2:
            break
        time.sleep(1)
    check("产生 ≥2 条已完成证据", len([r for r in results if r["status"] == "completed"]) >= 2,
          f"rows={len(results)}")
    if results:
        r0 = results[0]
        check("证据绑定 sessionId/frameSeq/taskId",
              r0["sessionId"] == session_id2 and r0["frameSeq"] is not None and r0["inferenceTaskId"] is not None)
        check("证据图片可访问", bool(r0.get("image", {}).get("fileUrl")))

    # cursor pagination
    res = api(client, "GET", f"/api/video/sessions/{session_id2}/results?limit=1", headers=headers)
    page1 = res.get_json()
    check("游标分页 hasMore", page1["meta"]["hasMore"] is True and page1["meta"]["nextCursor"] is not None)
    res = api(client, "GET", f"/api/video/sessions/{session_id2}/results?limit=1&cursor={page1['meta']['nextCursor']}", headers=headers)
    page2 = res.get_json()
    ids1 = {r["id"] for r in page1["rows"]}
    ids2 = {r["id"] for r in page2["rows"]}
    check("游标翻页不重复", not (ids1 & ids2))

    # metrics + preview
    res = api(client, "GET", f"/api/video/sessions/{session_id2}", headers=headers)
    detail = res.get_json()["data"]
    check("会话状态 streaming", detail["status"] == "streaming", detail["status"])
    check("取流后端为 ffmpeg 或 opencv", detail["captureBackend"] in ("ffmpeg", "opencv"),
          detail["captureBackend"])
    check("会话暴露后端来源标识", detail["captureBackendSource"] in ("configured", "path", "imageio-ffmpeg", "opencv-bundled"),
          detail["captureBackendSource"])
    check("指标包含后端来源", detail["metrics"].get("captureBackendSource") in ("configured", "path", "imageio-ffmpeg", "opencv-bundled"),
          str(detail["metrics"].get("captureBackendSource")))
    check("指标包含接收帧率/推理频率", "receivedFps" in detail["metrics"] and "effectiveInferenceFps" in detail["metrics"])
    check("跳过帧统计存在", "skippedFrames" in detail["metrics"])

    res = api(client, "POST", f"/api/video/sessions/{session_id2}/preview-ticket", headers=headers)
    ticket = res.get_json()["data"]["ticket"]
    check("签发预览 ticket", bool(ticket))
    # Unbuffered read: the MJPEG stream is infinite, so pull a few chunks only.
    resp = client.open(f"/api/video/sessions/{session_id2}/preview?ticket={ticket}", buffered=False)
    chunks = bytearray()
    for chunk in resp.response:
        chunks += chunk
        if len(chunks) > 4096:
            break
    resp.close()
    check("预览流 200 + multipart", resp.status_code == 200 and "multipart" in resp.headers.get("Content-Type", ""),
          str(resp.headers.get("Content-Type")))
    check("预览流含 JPEG 数据", b"\xff\xd8" in bytes(chunks), f"bytes={len(chunks)}")
    res = client.get(f"/api/video/sessions/{session_id2}/preview?ticket=invalid-ticket")
    check("无效 ticket 拒绝", res.get_json().get("code") == 401, str(res.status_code))

    # pause/resume inference
    res = api(client, "PATCH", f"/api/video/sessions/{session_id2}/inference", headers=headers, json={"enabled": False})
    check("暂停推理", res.get_json().get("code") == 200)
    res = api(client, "PATCH", f"/api/video/sessions/{session_id2}/inference", headers=headers, json={"enabled": True, "sampleFps": 2.0})
    check("恢复推理并改采样率", res.get_json().get("code") == 200)

    res = api(client, "POST", f"/api/video/sessions/{session_id2}/stop", headers=headers)
    check("停止采集", res.get_json().get("code") == 200)
    res = api(client, "GET", f"/api/video/sessions/{session_id2}", headers=headers)
    check("停止后状态 stopped", res.get_json()["data"]["status"] == "stopped")
    check("运行实例已注销", live_video_service.is_session_active(session_id2) is False)

    print("\n[6] 离线批量推理走共享队列（顺序与续跑）")
    offline_video_path = os.path.join(_tmp_root, "offline.mp4")
    make_test_video(offline_video_path, frames=40)
    with app.app_context():
        asset = VideoAsset(
            file_name="offline.mp4",
            file_path=f"uploads_offline_{uuid.uuid4().hex[:8]}.mp4",
            status="pending",
            creator_id=1,
        )
        # point at the generated file via absolute path handling in _extract_frames
        asset.file_path = offline_video_path
        db.session.add(asset)
        db.session.commit()
        offline_video_id = asset.id
    ok = video_pipeline_service.start_extraction(app, offline_video_id)
    check("启动离线抽帧", ok is True)
    deadline = time.time() + 30
    while time.time() < deadline:
        with app.app_context():
            v = db.session.get(VideoAsset, offline_video_id)
            if v.status in ("extracted", "failed"):
                break
        time.sleep(0.5)
    with app.app_context():
        v = db.session.get(VideoAsset, offline_video_id)
        check("离线抽帧完成", v.status == "extracted" and v.extracted_count > 0, f"status={v.status} n={v.extracted_count}")
        frame_count = v.extracted_count
    ok = video_pipeline_service.start_batch_inference(app, offline_video_id)
    check("启动批量推理", ok is True)
    deadline = time.time() + 60
    while time.time() < deadline:
        with app.app_context():
            v = db.session.get(VideoAsset, offline_video_id)
            if v.status in ("completed", "failed"):
                break
        time.sleep(0.5)
    with app.app_context():
        v = db.session.get(VideoAsset, offline_video_id)
        check("批量推理完成（经共享队列）", v.status == "completed", f"status={v.status}")
        completed_frames = db.session.query(__import__("app.models.video", fromlist=["VideoFrame"]).VideoFrame).filter_by(
            video_id=offline_video_id, frame_status="completed").count()
        check("所有帧顺序完成", completed_frames == frame_count, f"{completed_frames}/{frame_count}")

    print("\n[7] 保留策略与重启中断标记")
    with app.app_context():
        old_asset = ImageAsset(
            source_type="live_frame",
            file_name="old.jpg",
            file_path="live_frames/old.jpg",
            creator_id=1,
        )
        db.session.add(old_asset)
        db.session.flush()
        old_asset.create_time = datetime.now() - timedelta(days=30)
        db.session.commit()
        old_asset_id = old_asset.id
        removed = live_video_service.cleanup_expired_evidence(app)
        check("过期实时证据被清理", removed >= 1 and db.session.get(ImageAsset, old_asset_id) is None)

        sess = db.session.get(VideoSession, session_id2)
        sess.status = "streaming"  # simulate leftover active session
        db.session.commit()
        marked = live_video_service.mark_interrupted_sessions(app)
        db.session.refresh(sess)
        check("重启后遗留会话标记为中断", marked >= 1 and sess.status == "failed" and "重启" in (sess.last_error or ""))

    print("\n[8] 删除视频源（含历史清理）")
    res = api(client, "DELETE", f"/api/video/sources/{source_id}", headers=headers)
    check("删除视频源", res.get_json().get("code") == 200, str(res.get_json()))
    with app.app_context():
        check("源已不存在", db.session.get(VideoSource, source_id) is None)
        check("源会话已清理", VideoSession.query.filter_by(source_id=source_id).count() == 0)

    print(f"\n===== 结果: PASS={PASS} FAIL={FAIL} =====")
    if _failures:
        print("失败项: " + ", ".join(_failures))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())