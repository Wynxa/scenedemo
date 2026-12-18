"""RTSP capture layer for live video sessions.

One :class:`StreamCapture` owns exactly one camera stream:

* Primary backend: a dedicated FFmpeg subprocess pulling the stream
  (RTSP over TCP by default) and emitting MJPEG frames on stdout.  A small
  pump thread feeds stdout chunks into a byte buffer; the reader thread
  demultiples JPEG frames and decodes them with OpenCV.
* Fallback backend: ``cv2.VideoCapture`` (its bundled FFMPEG backend) when
  no FFmpeg executable can be resolved.  FFmpeg resolution order: configured
  path → ``ffmpeg`` on PATH → ``imageio_ffmpeg.get_ffmpeg_exe()`` (bundled
  binary; import failure ignored) → OpenCV.  ``OPENCV_FFMPEG_CAPTURE_OPTIONS``
  is set once at import so the FFmpeg layer uses TCP and socket timeouts.

The capture loop never blocks inference: every decoded frame overwrites a
single-slot :class:`LatestFrameBuffer` (monotonic receive time + sequence
number), and preview/sampling pull from that buffer independently.  Read
stalls, process death and connection failures are detected with explicit
timeouts; the loop then tears the process down, clears the buffer and
reconnects with a capped exponential backoff.

Reconnect policy: the attempt counter counts *consecutive* connection
failures (a generation that never produced a frame).  Once a stream has
delivered frames, dying and being retried resets the counter, so a camera
that was unplugged for a while recovers on its own (acceptance: 拔线恢复),
while a permanently wrong address fails after ``reconnect_max_attempts``.
The backoff delay itself is also capped.

All cross-platform process handling uses ``Popen`` + ``terminate``/``kill``
(no POSIX-only signals), so the same code runs on Windows and Linux.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional
from urllib.parse import quote, urlparse, urlunparse

import cv2
import numpy as np

logger = logging.getLogger(__name__)

# Force TCP + socket-level timeouts (microseconds) for OpenCV's bundled FFmpeg.
# Set once; OpenCV reads this env var when a capture is opened.  ``timeout``
# is the FFmpeg 7+ option name (``stimeout`` was removed); it is accepted by
# the avformat bundled with cv2 5.x as well as with FFmpeg 9.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|timeout;8000000")

_MJPEG_SOI = b"\xff\xd8"
_MJPEG_EOI = b"\xff\xd9"
_MAX_RAW_BUFFER = 64 * 1024 * 1024  # safety cap for the raw byte buffer
_COMPACT_THRESHOLD = 4 * 1024 * 1024

# ``user:pass@host`` inside free-form text (e.g. FFmpeg stderr echoing the
# input URL).  Restricted to non-whitespace so it never spans lines.
_EMBEDDED_CRED_RE = re.compile(
    r"(?<=://)[^/@\s]*@([A-Za-z0-9_.\-]+(?::\d+)?(?:/|\s|$))"
)


def mask_text_credentials(text: str) -> str:
    """Mask credentials inside every URL embedded in free-form log text."""
    if not text:
        return text
    return _EMBEDDED_CRED_RE.sub(r"***@\1", text)


def mask_url_credentials(url: str) -> str:
    """Return ``url`` with any user:password part replaced by ``***``."""
    if not url:
        return url
    try:
        parsed = urlparse(url)
    except ValueError:
        return "***"
    if not parsed.username and not parsed.password:
        return url
    host = parsed.hostname or ""
    if parsed.port:
        host = f"{host}:{parsed.port}"
    return urlunparse(parsed._replace(netloc=f"***@{host}"))


def build_stream_url(base_url: str, username: Optional[str], password: Optional[str]) -> str:
    """Inject credentials into ``base_url`` (percent-encoded) if provided."""
    if not username and not password:
        return base_url
    try:
        parsed = urlparse(base_url)
    except ValueError:
        return base_url
    if not parsed.hostname:
        return base_url
    user = quote(username or "", safe="")
    pwd = quote(password or "", safe="")
    netloc = f"{user}:{pwd}@{parsed.hostname}"
    if parsed.port:
        netloc += f":{parsed.port}"
    return urlunparse(parsed._replace(netloc=netloc))


def resolve_ffmpeg_path_detailed(configured_path: str) -> tuple[Optional[str], Optional[str]]:
    """Resolve an FFmpeg executable, returning ``(path, source)``.

    ``source`` identifies where the binary came from: ``"configured"``
    (explicit ``LIVE_FFMPEG_PATH``/``FFMPEG_PATH`` setting), ``"path"``
    (bare name or ``ffmpeg`` found on PATH), ``"imageio-ffmpeg"`` (binary
    bundled in the ``imageio-ffmpeg`` wheel), or ``None`` when unavailable.

    Resolution order:

    1. ``configured_path`` — a bare name is looked up on PATH, an explicit
       path is used when the file exists;
    2. ``ffmpeg`` on PATH (the usual convention);
    3. ``imageio_ffmpeg.get_ffmpeg_exe()`` — the bundled binary shipped by
       the ``imageio-ffmpeg`` wheel; import/call failures are silent;
    4. nothing → callers fall back to ``cv2.VideoCapture``.
    """
    if configured_path:
        if os.path.sep in configured_path or (len(configured_path) > 1 and configured_path[1] == ":"):
            if os.path.isfile(configured_path):
                return configured_path, "configured"
        else:
            found = shutil.which(configured_path)
            if found:
                return found, "configured"
    found = shutil.which("ffmpeg")
    if found:
        return found, "path"
    try:
        import imageio_ffmpeg  # type: ignore[import-not-found]

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe, "imageio-ffmpeg"
    except Exception:  # ImportError or broken wheel — silently skip
        pass
    return None, None


def resolve_ffmpeg_path(configured_path: str) -> Optional[str]:
    """Resolve an FFmpeg executable path only (see :func:`resolve_ffmpeg_path_detailed`)."""
    return resolve_ffmpeg_path_detailed(configured_path)[0]


def _rtsp_input_options(
    url: str,
    transport: str,
    connect_timeout: float,
    probe_size: int,
    analyze_duration: int,
) -> list[str]:
    """FFmpeg input options (placed before ``-i``) for low-latency live pulls.

    Uses only option names verified against FFmpeg 9 (``-timeout`` in µs for
    RTSP socket I/O; ``-stimeout`` was removed).  ``-allowed_media_types
    video`` keeps the server from negotiating audio tracks we would discard.
    Local-file sources (no URL scheme, used as stand-in cameras in tests) get
    ``-re`` so they are consumed at their declared frame rate instead of at
    disk speed — network sources already arrive in real time.
    """
    opts: list[str] = []
    scheme = "://" in url
    if url.lower().startswith("rtsp://"):
        opts += [
            "-rtsp_transport", transport or "tcp",
            "-timeout", str(int(max(1.0, connect_timeout) * 1_000_000)),
            "-allowed_media_types", "video",
        ]
        opts += ["-fflags", "nobuffer", "-flags", "low_delay"]
    elif not scheme:
        opts += ["-re"]
    if probe_size and probe_size > 0:
        opts += ["-probesize", str(int(probe_size))]
    if analyze_duration and analyze_duration > 0:
        opts += ["-analyzeduration", str(int(analyze_duration))]
    return opts


@dataclass
class FrameSnapshot:
    """One decoded frame plus receive metadata (monotonic + wall clock)."""

    seq: int
    image: np.ndarray
    mono_ts: float          # time.monotonic() at receive
    wall_ts: float          # time.time() at receive (display baseline)


class LatestFrameBuffer:
    """Single-slot latest-frame buffer with sequence numbering.

    Writers overwrite the slot; readers fetch the newest snapshot without
    holding any lock for longer than the pointer swap.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._snapshot: Optional[FrameSnapshot] = None
        self._seq = 0
        self.received_count = 0

    def set(self, image: np.ndarray) -> FrameSnapshot:
        with self._lock:
            self._seq += 1
            snapshot = FrameSnapshot(
                seq=self._seq,
                image=image,
                mono_ts=time.monotonic(),
                wall_ts=time.time(),
            )
            self._snapshot = snapshot
            self.received_count += 1
            return snapshot

    def get_latest(self) -> Optional[FrameSnapshot]:
        with self._lock:
            return self._snapshot

    def clear(self) -> None:
        """Drop the buffered frame (used on stream loss so nothing stale is inferred)."""
        with self._lock:
            self._snapshot = None

    @property
    def last_seq(self) -> int:
        with self._lock:
            return self._seq


class StreamCapture:
    """Owns one camera stream and keeps :attr:`buffer` filled with the latest frame.

    Parameters
    ----------
    session_id:
        Identifier used only for thread naming/log context.
    url:
        Stream URL (RTSP, or any OpenCV-openable source such as a local file
        path used for testing).
    ffmpeg_path / transport / timeouts / backoff:
        Plain config values copied from the Flask app config at construction
        time, so no thread ever touches ``current_app``.
    probe_size / analyze_duration:
        FFmpeg demuxer tuning (bytes / µs) trading analysis completeness
        against time-to-first-frame on live streams.
    on_status:
        ``callback(status, error_message)`` invoked on every lifecycle
        transition: connecting / streaming / reconnecting / failed / stopped.
    """

    def __init__(
        self,
        *,
        session_id: int,
        url: str,
        username: Optional[str] = None,
        password: Optional[str] = None,
        ffmpeg_path: str = "ffmpeg",
        transport: str = "tcp",
        connect_timeout: float = 8.0,
        read_timeout: float = 10.0,
        reconnect_max_attempts: int = 5,
        reconnect_backoff_base: float = 1.0,
        reconnect_backoff_max: float = 30.0,
        probe_size: int = 2_000_000,
        analyze_duration: int = 1_500_000,
        on_status: Optional[Callable[[str, Optional[str]], None]] = None,
    ) -> None:
        self.session_id = session_id
        self.url = url
        self._username = username
        self._password = password
        self._ffmpeg_path_cfg = ffmpeg_path
        self._transport = transport or "tcp"
        self._connect_timeout = float(connect_timeout)
        self._read_timeout = float(read_timeout)
        self._reconnect_max_attempts = max(0, int(reconnect_max_attempts))
        self._reconnect_backoff_base = float(reconnect_backoff_base)
        self._reconnect_backoff_max = float(reconnect_backoff_max)
        self._probe_size = int(probe_size)
        self._analyze_duration = int(analyze_duration)
        self._on_status = on_status

        self.buffer = LatestFrameBuffer()
        self.stop_event = threading.Event()
        self.backend: str = "unknown"       # ffmpeg | opencv | unknown
        self.backend_source: str = "unknown"  # configured | path | imageio-ffmpeg | opencv-bundled | unknown
        self.ffmpeg_exe: Optional[str] = None      # resolved executable path (ffmpeg backend)
        self.reconnect_count = 0
        self.last_error: Optional[str] = None
        self._status = "connecting"

        self._thread: Optional[threading.Thread] = None
        self._proc: Optional[subprocess.Popen] = None
        self._cap: Optional[cv2.VideoCapture] = None
        self._pump_thread: Optional[threading.Thread] = None

        # FFmpeg raw byte buffer state (guarded by _buf_lock).
        self._buf_lock = threading.Lock()
        self._raw = bytearray()
        self._raw_pos = 0
        self._last_data_mono = 0.0
        self._first_data = False            # pump received at least one byte
        self._first_frame_done = False      # a frame was decoded in this generation

        self._stopping = False
        self._lifecycle_lock = threading.Lock()

    # ── public API ────────────────────────────────────────────────────────

    @property
    def status(self) -> str:
        return self._status

    @property
    def masked_url(self) -> str:
        return mask_url_credentials(self.url)

    def start(self) -> None:
        """Start the reader thread. Idempotent."""
        with self._lifecycle_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._status = "connecting"
            self._thread = threading.Thread(
                target=self._run, name=f"stream-capture-{self.session_id}", daemon=True
            )
            self._thread.start()

    def stop(self, join_timeout: float = 6.0) -> None:
        """Stop the capture and release all resources. Idempotent."""
        with self._lifecycle_lock:
            already_stopping = self._stopping
            self._stopping = True
            thread = self._thread
            self.stop_event.set()
            self._teardown_process()
            self._teardown_capture()
            self.buffer.clear()
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=join_timeout)
        if not already_stopping:
            self._set_status("stopped", None)

    # ── reader loop ───────────────────────────────────────────────────────

    def _run(self) -> None:
        consecutive_failures = 0
        while not self.stop_event.is_set():
            connected = self._connect()
            if not connected:
                consecutive_failures += 1
                # Defensive: _connect_ffmpeg already tears down its child on
                # every failure path, but never risk an orphan on the retry.
                self._teardown_process()
                if not self._handle_failure(
                    f"无法连接流: {mask_url_credentials(self.url)}", consecutive_failures
                ):
                    break
                continue

            produced_frames = self._first_frame_done
            self._consume_until_failure()
            if self.stop_event.is_set():
                break

            # Stream died or stalled: drop stale frames, release resources, retry.
            self.buffer.clear()
            self._teardown_process()
            self._teardown_capture()
            self._first_frame_done = False
            if produced_frames:
                # This generation delivered frames; keep the failure counter low
                # so genuine cameras recover from transient outages, but keep
                # counting to avoid an endless tight loop on a flapping source.
                consecutive_failures = max(0, consecutive_failures - 1)
            else:
                consecutive_failures += 1
            if not self._handle_failure(self.last_error or "流中断", consecutive_failures):
                break

    def _handle_failure(self, error: str, consecutive_failures: int) -> bool:
        """Register a failure and decide whether to retry.

        Returns True when the loop should retry (after sleeping the backoff),
        False when the session should end as ``failed``.
        """
        self.last_error = error
        if self.stop_event.is_set():
            return False
        if consecutive_failures >= self._reconnect_max_attempts:
            self._set_status(
                "failed",
                f"连续 {consecutive_failures} 次连接/读取失败，停止重连: {error}",
            )
            return False
        self.reconnect_count += 1
        delay = min(
            self._reconnect_backoff_base * (2 ** (self.reconnect_count - 1)),
            self._reconnect_backoff_max,
        )
        self._set_status("reconnecting", error)
        logger.warning(
            "stream session %s failed (%s), reconnect attempt %d in %.1fs",
            self.session_id, error, self.reconnect_count, delay,
        )
        self.stop_event.wait(delay)
        return not self.stop_event.is_set()

    def _consume_until_failure(self) -> None:
        if self.backend == "ffmpeg":
            self._consume_ffmpeg()
        else:
            self._consume_opencv()

    # ── FFmpeg backend ────────────────────────────────────────────────────

    def _connect(self) -> bool:
        self._set_status("connecting", None)
        ffmpeg_path, ffmpeg_source = resolve_ffmpeg_path_detailed(self._ffmpeg_path_cfg)
        stream_url = build_stream_url(self.url, self._username, self._password)
        if ffmpeg_path:
            self.backend_source = ffmpeg_source
            self.ffmpeg_exe = ffmpeg_path
            return self._connect_ffmpeg(ffmpeg_path, stream_url)
        logger.info(
            "ffmpeg executable not resolved (configured=%r), falling back to OpenCV capture",
            self._ffmpeg_path_cfg,
        )
        self.backend_source = "opencv-bundled"
        self.ffmpeg_exe = None
        return self._connect_opencv(stream_url)

    def _connect_ffmpeg(self, ffmpeg_path: str, stream_url: str) -> bool:
        cmd = [ffmpeg_path, "-hide_banner", "-loglevel", "error"]
        cmd += _rtsp_input_options(
            self.url, self._transport, self._connect_timeout,
            self._probe_size, self._analyze_duration,
        )
        cmd += ["-i", stream_url, "-an", "-sn", "-dn", "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "3", "-"]
        try:
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                creationflags=creationflags,
            )
        except OSError as exc:
            self.last_error = f"FFmpeg 启动失败: {exc}"
            return False

        self.backend = "ffmpeg"
        self._first_data = False
        self._first_frame_done = False
        with self._buf_lock:
            self._raw = bytearray()
            self._raw_pos = 0
        self._last_data_mono = time.monotonic()
        self._pump_thread = threading.Thread(
            target=self._pump_stdout, name=f"stream-pump-{self.session_id}", daemon=True
        )
        self._pump_thread.start()

        # Wait until FFmpeg emits data (or dies / times out).  Decoding happens
        # in the consume loop; here we only need "the stream is alive".
        deadline = time.monotonic() + self._connect_timeout
        while not self.stop_event.is_set():
            if self._first_data:
                return True
            if self._proc.poll() is not None:
                self.last_error = self._ffmpeg_stderr_tail() or f"FFmpeg 退出码 {self._proc.returncode}"
                self._teardown_process()
                return False
            if time.monotonic() >= deadline:
                self.last_error = f"连接超时（{self._connect_timeout:.0f}s 内未收到视频数据）"
                self._teardown_process()
                return False
            self.stop_event.wait(0.05)
        # Stopped while connecting: never leave the child process orphaned.
        self._teardown_process()
        return False

    def _pump_stdout(self) -> None:
        """Read FFmpeg stdout into the raw byte buffer until EOF/stop/kill."""
        proc = self._proc
        try:
            while not self.stop_event.is_set() and proc is not None and proc.stdout is not None:
                chunk = proc.stdout.read(65536)
                if not chunk:
                    break
                with self._buf_lock:
                    if len(self._raw) - self._raw_pos < _MAX_RAW_BUFFER:
                        self._raw += chunk
                    # else: overflow — drop incoming data; the parser resyncs
                    # on the next SOI marker.
                self._first_data = True
                self._last_data_mono = time.monotonic()
        except (OSError, ValueError):
            pass  # pipe closed by terminate()

    def _ffmpeg_stderr_tail(self) -> str:
        proc = self._proc
        if proc is None or proc.stderr is None:
            return ""
        try:
            tail = proc.stderr.read(4096).decode("utf-8", errors="replace").strip()
        except (OSError, ValueError):
            return ""
        return mask_text_credentials(tail)[-500:] if tail else ""

    def _consume_ffmpeg(self) -> None:
        assert self._proc is not None
        while not self.stop_event.is_set():
            for frame_bytes in self._drain_mjpeg():
                img = cv2.imdecode(np.frombuffer(frame_bytes, np.uint8), cv2.IMREAD_COLOR)
                if img is None:
                    continue
                self._on_frame(img)
            if self.stop_event.is_set():
                return
            if self._proc.poll() is not None:
                self.last_error = self._ffmpeg_stderr_tail() or f"FFmpeg 进程退出（码 {self._proc.returncode}）"
                return
            idle = time.monotonic() - self._last_data_mono
            limit = self._read_timeout if self._first_frame_done else max(self._read_timeout, self._connect_timeout)
            if idle > limit:
                self.last_error = f"读取超时（{limit:.0f}s 无数据）"
                return
            self.stop_event.wait(0.02)

    def _drain_mjpeg(self) -> list[bytes]:
        """Extract all complete JPEG frames currently in the raw buffer."""
        frames: list[bytes] = []
        with self._buf_lock:
            buf = self._raw
            while True:
                soi = buf.find(_MJPEG_SOI, self._raw_pos)
                if soi < 0:
                    # No start marker left: keep at most the final byte (it may
                    # be the first half of a split SOI).
                    if len(buf) > 1:
                        del buf[:-1]
                    self._raw_pos = max(0, len(buf) - 1)
                    break
                eoi = buf.find(_MJPEG_EOI, soi + 2)
                if eoi < 0:
                    self._raw_pos = soi  # rescan from the marker once more data arrives
                    break
                frames.append(bytes(buf[soi:eoi + 2]))
                del buf[: eoi + 2]
                self._raw_pos = 0
            if self._raw_pos > _COMPACT_THRESHOLD:
                del buf[: self._raw_pos]
                self._raw_pos = 0
        return frames

    # ── OpenCV fallback backend ───────────────────────────────────────────

    def _connect_opencv(self, stream_url: str) -> bool:
        # ``cv2.VideoCapture(...)`` blocks while opening and its internal
        # interrupt timeout (~30s) ignores our stimeout for the connect phase.
        # Open on a helper thread so a hard connect timeout stays enforced;
        # if the open finishes after we gave up it releases itself.
        result: dict = {}

        def _open() -> None:
            try:
                cap = cv2.VideoCapture(stream_url, cv2.CAP_FFMPEG)
            except Exception as exc:  # pragma: no cover - defensive
                result["exc"] = exc
                return
            if result.get("timed_out"):
                try:
                    cap.release()
                except Exception:
                    pass
            else:
                result["cap"] = cap

        opener = threading.Thread(target=_open, name=f"cv-open-{self.session_id}", daemon=True)
        opener.start()
        opener.join(self._connect_timeout)
        if opener.is_alive():
            result["timed_out"] = True
            self.last_error = f"OpenCV 打开流超时（{self._connect_timeout:.0f}s 内未建立连接）"
            return False
        if "exc" in result:
            self.last_error = f"OpenCV 打开流失败: {result['exc']}"
            return False
        cap = result.get("cap")
        if cap is None or not cap.isOpened():
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass
            self.last_error = "OpenCV 无法打开流（地址无效或超时）"
            return False
        self._cap = cap
        self.backend = "opencv"
        self._first_frame_done = False
        self._last_data_mono = time.monotonic()
        return True

    def _consume_opencv(self) -> None:
        cap = self._cap
        assert cap is not None
        # Local-file sources are decoded much faster than real time; pace them
        # to the stream's declared fps so they behave like a real camera.
        # Network streams block in read() anyway, so pacing is a no-op there.
        try:
            source_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        except Exception:
            source_fps = 0.0
        frame_interval = 1.0 / source_fps if source_fps > 1.0 else 0.0
        next_frame_mono = time.monotonic()

        while not self.stop_event.is_set():
            ok, frame = cap.read()
            if not ok:
                # A stalled RTSP socket surfaces here once the FFmpeg-layer
                # stimeout configured via OPENCV_FFMPEG_CAPTURE_OPTIONS fires.
                if not self.last_error:
                    self.last_error = "OpenCV 读取失败（流结束或中断）"
                return
            self._on_frame(frame)
            if frame_interval > 0.0:
                next_frame_mono += frame_interval
                now = time.monotonic()
                if now < next_frame_mono:
                    # Never fall more than 1s behind (e.g. after a hiccup).
                    self.stop_event.wait(min(next_frame_mono - now, 1.0))
                else:
                    next_frame_mono = now

    def _on_frame(self, img: np.ndarray) -> None:
        snapshot = self.buffer.set(img)
        self._last_data_mono = snapshot.mono_ts
        if not self._first_frame_done:
            self._first_frame_done = True
            self.last_error = None
            self._set_status("streaming", None)

    # ── teardown & status ─────────────────────────────────────────────────

    def _teardown_process(self) -> None:
        proc, self._proc = self._proc, None
        pump = self._pump_thread
        self._pump_thread = None
        if proc is not None:
            try:
                if proc.stdout is not None:
                    try:
                        proc.stdout.close()
                    except OSError:
                        pass
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        try:
                            proc.wait(timeout=2)
                        except subprocess.TimeoutExpired:
                            pass
            except OSError:
                pass
        if pump is not None and pump.is_alive() and pump is not threading.current_thread():
            pump.join(timeout=1)

    def _teardown_capture(self) -> None:
        cap, self._cap = self._cap, None
        if cap is not None:
            try:
                cap.release()
            except Exception:  # pragma: no cover - defensive
                pass

    def _set_status(self, status: str, error: Optional[str]) -> None:
        changed = self._status != status
        self._status = status
        if error is not None:
            self.last_error = error
        if changed and self._on_status is not None:
            try:
                self._on_status(status, self.last_error)
            except Exception:  # pragma: no cover - callback must not break capture
                logger.exception("stream status callback failed for session %s", self.session_id)


def probe_stream(
    *,
    url: str,
    username: Optional[str] = None,
    password: Optional[str] = None,
    ffmpeg_path: str = "ffmpeg",
    transport: str = "tcp",
    connect_timeout: float = 8.0,
    probe_size: int = 2_000_000,
    analyze_duration: int = 1_500_000,
) -> dict:
    """One-shot connectivity probe with a hard timeout (source "test" button).

    Returns ``{ok, backend, width, height, message}`` plus ``source`` (where
    the capture binary came from) and ``path`` (the FFmpeg executable path,
    ffmpeg backend only), with the message credential-masked.  Uses FFmpeg
    when resolvable, else the OpenCV fallback — the same backends the capture
    loop prefers.  Reported dimensions come from the actually decoded first
    frame (measured, never inferred from the URL path).
    """
    stream_url = build_stream_url(url, username, password)
    ffmpeg, ffmpeg_source = resolve_ffmpeg_path_detailed(ffmpeg_path)
    if ffmpeg:
        return _probe_ffmpeg(ffmpeg, ffmpeg_source, stream_url, url, transport, connect_timeout,
                             probe_size, analyze_duration)
    return _probe_opencv(stream_url, connect_timeout)


def _probe_ffmpeg(
    ffmpeg: str,
    ffmpeg_source: Optional[str],
    stream_url: str,
    base_url: str,
    transport: str,
    timeout: float,
    probe_size: int,
    analyze_duration: int,
) -> dict:
    meta = {"backend": "ffmpeg", "source": ffmpeg_source, "path": ffmpeg}
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error"]
    cmd += _rtsp_input_options(base_url, transport, timeout, probe_size, analyze_duration)
    cmd += ["-i", stream_url, "-frames:v", "1", "-an", "-sn", "-dn", "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "3", "-"]
    proc = None
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL, creationflags=creationflags,
        )
    except OSError as exc:
        return {**meta, "ok": False, "width": 0, "height": 0, "message": f"FFmpeg 启动失败: {exc}"}

    result: dict = {}

    def _read() -> None:
        try:
            result["data"] = proc.stdout.read()
            result["err"] = proc.stderr.read()
        except (OSError, ValueError):
            pass

    reader = threading.Thread(target=_read, daemon=True)
    reader.start()
    reader.join(timeout + 1.0)
    if reader.is_alive():
        try:
            proc.kill()
        except OSError:
            pass
        return {**meta, "ok": False, "width": 0, "height": 0,
                "message": f"连接超时（{timeout:.0f}s 内未收到视频数据）"}

    data = result.get("data") or b""
    if not data:
        err = mask_text_credentials((result.get("err") or b"").decode("utf-8", errors="replace").strip())[-300:]
        code = proc.poll()
        return {**meta, "ok": False, "width": 0, "height": 0,
                "message": err or f"FFmpeg 未返回视频数据（退出码 {code}）"}

    width = height = 0
    frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if frame is not None:
        height, width = frame.shape[:2]
    try:
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        proc.kill()
    return {**meta, "ok": True, "width": width, "height": height, "message": "连接成功"}


def _probe_opencv(stream_url: str, timeout: float) -> dict:
    # Same hard-timeout wrapper as StreamCapture._connect_opencv: the open
    # call runs on a helper thread and is abandoned (self-releasing) if it
    # exceeds the probe timeout, so the request never blocks ~30s.
    meta = {"backend": "opencv", "source": "opencv-bundled"}
    result: dict = {}

    def _open_and_read() -> None:
        cap = None
        try:
            cap = cv2.VideoCapture(stream_url, cv2.CAP_FFMPEG)
            if not cap.isOpened():
                result["opened"] = False
                return
            ok, frame = cap.read()
            if ok and frame is not None:
                height, width = frame.shape[:2]
                result.update({"opened": True, "ok": True, "width": width, "height": height})
            else:
                result.update({"opened": True, "ok": False})
        except Exception as exc:  # pragma: no cover - defensive
            result["exc"] = str(exc)
        finally:
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass

    opener = threading.Thread(target=_open_and_read, daemon=True)
    opener.start()
    opener.join(timeout + 1.0)
    if opener.is_alive():
        return {**meta, "ok": False, "width": 0, "height": 0,
                "message": f"连接超时（{timeout:.0f}s 内未收到视频数据）"}
    if "exc" in result:
        return {**meta, "ok": False, "width": 0, "height": 0,
                "message": f"探测异常: {result['exc']}"}
    if not result.get("opened"):
        return {**meta, "ok": False, "width": 0, "height": 0,
                "message": "无法打开流（地址无效、权限失败或超时）"}
    if not result.get("ok"):
        return {**meta, "ok": False, "width": 0, "height": 0,
                "message": "流已打开但读取首帧失败"}
    return {**meta, "ok": True, "width": result["width"],
            "height": result["height"], "message": "连接成功"}


def encode_preview_jpeg(image: Optional[np.ndarray], max_width: int, quality: int) -> Optional[bytes]:
    """Downscale to ``max_width`` (if needed) and JPEG-encode one frame."""
    if image is None:
        return None
    height, width = image.shape[:2]
    if max_width and width > max_width:
        scale = max_width / float(width)
        image = cv2.resize(image, (max_width, max(1, int(height * scale))), interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    if not ok:
        return None
    return encoded.tobytes()


PREVIEW_BOUNDARY = "liveframe"


def iter_mjpeg_preview(
    capture: StreamCapture,
    fps: float,
    max_width: int,
    quality: int,
    poll_hz: float = 20.0,
):
    """Yield ``multipart/x-mixed-replace`` chunks from the shared decode buffer.

    The preview reuses the same decoded frames as inference but runs at its
    own rate; a JPEG part is only emitted when a newer frame exists and the
    preview interval elapsed, so idle streams cost nothing.
    """
    interval = 1.0 / max(0.1, fps)
    poll_interval = 1.0 / max(1.0, poll_hz)
    last_seq = -1
    last_sent = 0.0
    while not capture.stop_event.is_set():
        snapshot = capture.buffer.get_latest()
        now = time.monotonic()
        if snapshot is not None and snapshot.seq != last_seq and now - last_sent >= interval:
            jpeg = encode_preview_jpeg(snapshot.image, max_width, quality)
            if jpeg:
                yield (
                    f"--{PREVIEW_BOUNDARY}\r\n"
                    "Content-Type: image/jpeg\r\n"
                    f"Content-Length: {len(jpeg)}\r\n"
                    f"X-Frame-Seq: {snapshot.seq}\r\n\r\n"
                ).encode("ascii") + jpeg + b"\r\n"
                last_seq = snapshot.seq
                last_sent = now
        capture.stop_event.wait(min(poll_interval, interval))