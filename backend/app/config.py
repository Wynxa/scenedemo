import os

basedir = os.path.abspath(os.path.dirname(__file__))
project_root = os.path.dirname(basedir)

from dotenv import load_dotenv
load_dotenv(os.path.join(project_root, ".env"), override=False)


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-production")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "jwt-secret-change-in-production")
    JWT_ACCESS_TOKEN_EXPIRES = 86400

    MAX_CONTENT_LENGTH = 100 * 1024 * 1024
    UPLOAD_FOLDER = os.path.join(project_root, "uploads")
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "bmp", "webp"}
    ALLOWED_VIDEO_EXTENSIONS = {"mp4", "avi", "mov", "mkv", "wmv", "flv"}
    MAX_VIDEO_SIZE = 200 * 1024 * 1024

    # Video frame sampling
    VIDEO_DEFAULT_SAMPLE_FPS = 1.0
    VIDEO_MAX_FRAMES = 60
    VIDEO_MIN_FRAMES = 5

    # ── Live capture (RTSP) ──────────────────────────────────────────────
    # FFmpeg executable used to pull RTSP streams in a dedicated subprocess.
    # Runtime resolution order (see stream_capture_service.resolve_ffmpeg_path):
    # LIVE_FFMPEG_PATH / FFMPEG_PATH env or config → bare name on PATH →
    # imageio_ffmpeg.get_ffmpeg_exe() (bundled binary, import failure ignored)
    # → OpenCV (cv2.VideoCapture with its bundled FFMPEG backend) fallback.
    LIVE_FFMPEG_PATH = os.environ.get("LIVE_FFMPEG_PATH") or os.environ.get("FFMPEG_PATH", "ffmpeg")
    LIVE_FFMPEG_TRANSPORT = os.environ.get("LIVE_FFMPEG_TRANSPORT", "tcp")
    # Input demuxer tuning for low-latency live pulls (ffmpeg 9 option names).
    # ``-timeout`` (µs) caps RTSP socket I/O; probesize/analyzeduration trade
    # stream-analysis completeness against time-to-first-frame.
    LIVE_FFMPEG_PROBE_SIZE = int(os.environ.get("LIVE_FFMPEG_PROBE_SIZE", "2000000"))
    LIVE_FFMPEG_ANALYZE_DURATION = int(os.environ.get("LIVE_FFMPEG_ANALYZE_DURATION", "1500000"))
    # Seconds allowed to open a stream / read the first frame (connection probe).
    LIVE_CONNECT_TIMEOUT = float(os.environ.get("LIVE_CONNECT_TIMEOUT", "8"))
    # Seconds without any decoded data before the stream is treated as stalled.
    LIVE_STREAM_READ_TIMEOUT = float(os.environ.get("LIVE_STREAM_READ_TIMEOUT", "10"))
    # Reconnect policy: exponential backoff with a hard attempt cap.
    LIVE_RECONNECT_MAX_ATTEMPTS = int(os.environ.get("LIVE_RECONNECT_MAX_ATTEMPTS", "5"))
    LIVE_RECONNECT_BACKOFF_BASE = float(os.environ.get("LIVE_RECONNECT_BACKOFF_BASE", "1.0"))
    LIVE_RECONNECT_BACKOFF_MAX = float(os.environ.get("LIVE_RECONNECT_BACKOFF_MAX", "30.0"))

    # MJPEG preview (separate from the inference sampling rate).
    LIVE_PREVIEW_FPS = float(os.environ.get("LIVE_PREVIEW_FPS", "8"))
    LIVE_PREVIEW_MAX_WIDTH = int(os.environ.get("LIVE_PREVIEW_MAX_WIDTH", "960"))
    LIVE_PREVIEW_JPEG_QUALITY = int(os.environ.get("LIVE_PREVIEW_JPEG_QUALITY", "70"))
    LIVE_PREVIEW_TICKET_TTL = int(os.environ.get("LIVE_PREVIEW_TICKET_TTL", "300"))
    LIVE_MAX_PREVIEW_STREAMS = int(os.environ.get("LIVE_MAX_PREVIEW_STREAMS", "4"))

    # Sampling clock for single-frame inference of live streams.
    LIVE_DEFAULT_SAMPLE_FPS = float(os.environ.get("LIVE_DEFAULT_SAMPLE_FPS", "0.2"))
    LIVE_SAMPLE_FPS_MIN = 0.05
    LIVE_SAMPLE_FPS_MAX = 5.0
    # A candidate frame older than this is dropped instead of inferred.
    LIVE_CANDIDATE_MAX_AGE = float(os.environ.get("LIVE_CANDIDATE_MAX_AGE", "10"))
    # Queued live tasks older than this are cancelled and re-sampled.
    LIVE_TASK_WAIT_TIMEOUT = float(os.environ.get("LIVE_TASK_WAIT_TIMEOUT", "120"))

    # Evidence retention for live frames (days / hard count cap).
    LIVE_RETENTION_DAYS = float(os.environ.get("LIVE_RETENTION_DAYS", "7"))
    LIVE_RETENTION_MAX_COUNT = int(os.environ.get("LIVE_RETENTION_MAX_COUNT", "20000"))
    LIVE_RETENTION_INTERVAL = float(os.environ.get("LIVE_RETENTION_INTERVAL", "1800"))

    # Default camera seeded on first bootstrap (data, not hard-coded logic).
    LIVE_DEFAULT_SOURCE_NAME = os.environ.get("LIVE_DEFAULT_SOURCE_NAME", "施工现场摄像头（默认）")
    LIVE_DEFAULT_MAIN_URL = os.environ.get("LIVE_DEFAULT_MAIN_URL", "rtsp://192.168.1.106:554/mainstream")
    LIVE_DEFAULT_SUB_URL = os.environ.get("LIVE_DEFAULT_SUB_URL", "rtsp://192.168.1.106:554/stream/av0_1")

    CHECKPOINT_FOLDER = os.path.join(project_root, "checkpoints")
    ENGINE_PATH = os.path.join(project_root, "engine")
    ALGORITHM_RUNTIME_CONFIG = os.environ.get("ALGORITHM_RUNTIME_CONFIG", os.path.join(project_root, "instance", "algorithm_runtime.json"))
    ALGORITHM_SERVICES_ROOT = os.path.join(project_root, "algorithms")

    AUTO_INIT_DB = os.environ.get("AUTO_INIT_DB", "true")
    AUTO_SYNC_DB_COLUMNS = os.environ.get("AUTO_SYNC_DB_COLUMNS", "true")
    AUTO_SEED_DB = os.environ.get("AUTO_SEED_DB", "true")

    # CPU-bound inference is deliberately serialized to avoid resource thrash.
    INFERENCE_WORKERS = int(os.environ.get("INFERENCE_WORKERS", "1"))
    INFERENCE_QUEUE_SIZE = int(os.environ.get("INFERENCE_QUEUE_SIZE", "8"))


class DevelopmentConfig(Config):
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        "mysql+pymysql://root@127.0.0.1:3306/scene_behavior",
    )
    REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
    CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "memory://")
    CELERY_RESULT_BACKEND = os.environ.get("CELERY_RESULT_BACKEND", "cache+memory://")


class ProductionConfig(Config):
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL")
    REDIS_URL = os.environ.get("REDIS_URL")
    CELERY_BROKER_URL = REDIS_URL
    CELERY_RESULT_BACKEND = REDIS_URL
    SECRET_KEY = os.environ.get("SECRET_KEY")
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY")


config_map = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
}
