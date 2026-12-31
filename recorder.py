# -*- coding: utf-8 -*-
"""Built-in screen recording for Melora.

Video uses Windows Graphics Capture on **Melora's own main window**
(``window_hwnd``, cursor disabled), so the desktop, other applications, the
mouse pointer and the separate "REC" pill can never enter the recording.
The lyric HUD is a separate transparent window; the GUI sends a premultiplied
BGRA snapshot plus its normalized position and the encoder composites it
over the captured window frames.  Frames are encoded to H.264 with PyAV;
system playback is captured through the existing SoundCard WASAPI loopback
and encoded to AAC in a sidecar MP4.  Stopping merely remuxes the two
streams, so the final file appears quickly.

The module deliberately imports the native encoders lazily: ``--probe`` and
the offline test-suite only need the pure helpers.
"""
import ctypes
import math
import os
import shutil
import sys
import threading
import time
import types
from fractions import Fraction

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath,
    QPen, QRadialGradient, QRegion,
)
from PyQt6.QtWidgets import QApplication, QWidget

from i18n import tr

FPS = 30
AUDIO_RATE = 48000
AUDIO_BLOCKSIZE = 4800
AUDIO_BITRATE = 160000
RESOLUTION_HEIGHTS = (2160, 1440, 1080, 720, 480)
WDA_EXCLUDEFROMCAPTURE = 0x11
MIN_FREE_BYTES = 150 * 1024 * 1024


# ---------------------------------------------------------------------------
# paths, filenames, resolutions
# ---------------------------------------------------------------------------
def videos_dir():
    """The Windows Videos folder on the profile drive (normally C:)."""
    profile = (os.environ.get("USERPROFILE") or "").strip()
    if not profile:
        profile = os.path.expanduser("~")
    return os.path.join(profile, "Videos")


def default_output_dir():
    """The user's Videos folder; recording files are named Melora_*.mp4."""
    return videos_dir()


def normalize_output_dir(value):
    text = str(value or "").strip().strip('"')
    if not text:
        return default_output_dir()
    text = os.path.expandvars(os.path.expanduser(text))
    return os.path.abspath(text)


def normalize_resolution(value):
    """Return ``"source"`` or a supported target height as a string."""
    text = str(value or "").strip().lower()
    if text in ("", "source", "screen", "native", "follow"):
        return "source"
    if text.endswith("p"):
        text = text[:-1]
    try:
        height = int(float(text))
    except (TypeError, ValueError):
        return "source"
    return str(height) if height in RESOLUTION_HEIGHTS else "source"


def _frame_slot(elapsed, fps):
    """Wall-clock frame slot for the encoder timeline.

    Frames are stamped by the real time they were captured, not by how many
    frames the encoder managed to produce.  If encoding falls behind, the
    content skips ahead instead of being played back in slow motion.
    """
    try:
        return max(0, int(float(elapsed) * float(fps) + 1e-6))
    except (TypeError, ValueError):
        return 0


def _tail_pad_end(last_pts, target_frames, fps, max_seconds=0.4):
    """Exclusive PTS bound for the duplicate last frame at stop.

    Normally only the gap between the last encoded slot and the stop wall
    time is padded (zero to two frames at 30 fps).  Capping it prevents a
    long frozen tail when the encoder fell far behind: the video then ends at
    real content time instead of showing a static picture for seconds.
    """
    try:
        if last_pts < 0:
            return 0
        limit = last_pts + 1 + max(1, int(round(float(max_seconds)
                                                * float(fps))))
        return max(last_pts + 1, min(int(target_frames), limit))
    except (TypeError, ValueError):
        return 0


def target_size(source_w, source_h, resolution):
    """Output dimensions for a source screen; aspect ratio is preserved."""
    sw = max(2, int(source_w or 2))
    sh = max(2, int(source_h or 2))
    value = normalize_resolution(resolution)
    if value != "source":
        wanted = int(value)
        if wanted < sh:
            out_h = wanted
            out_w = int(round(sw * out_h / float(sh)))
            return max(2, out_w - (out_w % 2)), max(2, out_h - (out_h % 2))
    return max(2, sw - (sw % 2)), max(2, sh - (sh % 2))


def effective_resolution(value, source_h):
    """A saved target is used only when it is a downscale of this screen."""
    value = normalize_resolution(value)
    if value != "source" and int(value) < int(source_h or 0):
        return value
    return "source"


def resolution_choices(source_w, source_h):
    """[(value, label)] for the current window (never upscaling targets)."""
    sw = max(2, int(source_w or 2))
    sh = max(2, int(source_h or 2))
    out = [("source", tr(f"跟随窗口（{sw}×{sh}）",
                         f"Follow window ({sw}×{sh})"))]
    for height in RESOLUTION_HEIGHTS:
        if height >= sh:
            continue
        width, real_h = target_size(sw, sh, str(height))
        out.append((str(height), tr(f"{height}p（{width}×{real_h}）",
                                    f"{height}p ({width}×{real_h})")))
    return out


def format_duration(seconds):
    try:
        total = max(0, int(seconds))
    except (TypeError, ValueError):
        total = 0
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def unique_output_path(directory, now=None):
    stamp = time.strftime("%Y-%m-%d_%H-%M-%S", time.localtime(now))
    base = f"Melora_{stamp}"
    candidate = os.path.join(directory, base + ".mp4")
    index = 2
    while os.path.exists(candidate):
        candidate = os.path.join(directory, f"{base}_{index}.mp4")
        index += 1
    return candidate


# ---------------------------------------------------------------------------
# monitor discovery (shared by the recorder and the settings panel)
# ---------------------------------------------------------------------------
def list_monitors():
    """Physical monitor rectangles in EnumDisplayMonitors order.

    ``windows-capture`` maps ``monitor_index`` through the same Win32
    enumeration, using a one-based index; this list therefore tells us both
    the capture index and the pixel size of each screen.
    """
    out = []
    try:
        import win32api
        for hmon, _hdc, rect in win32api.EnumDisplayMonitors():
            info = win32api.GetMonitorInfo(hmon) or {}
            left, top, right, bottom = rect
            out.append({
                "index": len(out) + 1,
                "hmonitor": int(hmon),
                "left": int(left), "top": int(top),
                "width": int(right - left), "height": int(bottom - top),
                "device": str(info.get("Device") or ""),
                "primary": bool(int(info.get("Flags") or 0) & 1),
            })
    except Exception:
        return []
    return out


def monitor_for_window(hwnd):
    """The monitor that currently holds the Melora window."""
    monitors = list_monitors()
    if not monitors:
        return None
    target = None
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.MonitorFromWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        user32.MonitorFromWindow.restype = ctypes.c_void_p
        handle = int(user32.MonitorFromWindow(int(hwnd), 2) or 0) if hwnd else 0
        for monitor in monitors:
            if monitor["hmonitor"] == handle:
                target = monitor
                break
    except Exception:
        target = None
    if target is None:
        try:
            import win32gui
            left, top, right, bottom = win32gui.GetWindowRect(int(hwnd))
            cx, cy = (left + right) // 2, (top + bottom) // 2
            for monitor in monitors:
                if (monitor["left"] <= cx < monitor["left"] + monitor["width"]
                        and monitor["top"] <= cy
                        < monitor["top"] + monitor["height"]):
                    target = monitor
                    break
        except Exception:
            target = None
    if target is None:
        target = next((m for m in monitors if m["primary"]), monitors[0])
    return dict(target)


def monitor_by_screen_name(name):
    wanted = str(name or "").lower()
    for monitor in list_monitors():
        if monitor["device"].lower() == wanted:
            return monitor
    return None


def default_monitor():
    monitors = list_monitors()
    if not monitors:
        return None
    return dict(next((m for m in monitors if m["primary"]), monitors[0]))


# ---------------------------------------------------------------------------
# native encoder loading / muxing
# ---------------------------------------------------------------------------
def _load_windows_capture():
    """Import windows-capture without dragging OpenCV into the frozen app.

    The package imports cv2 at module import time only for its convenience
    ``save_as_image`` helper.  Melora never calls that helper, and OpenCV
    would add ~110 MB to the installer, so the frozen build excludes cv2 and
    a tiny stub satisfies the import.
    """
    try:
        from windows_capture import WindowsCapture
        return WindowsCapture
    except ImportError:
        if "cv2" not in sys.modules:
            stub = types.ModuleType("cv2")
            stub.__version__ = "stub"
            stub.imwrite = lambda *args, **kwargs: False
            sys.modules["cv2"] = stub
        from windows_capture import WindowsCapture
        return WindowsCapture


def _iter_packets(container, stream):
    for packet in container.demux(stream):
        if packet.dts is not None:
            yield packet


def mux_recordings(video_path, audio_path, final_path):
    """Interleave a video-only MP4 and an audio-only MP4 into one MP4.

    Both streams are copied (no re-encode).  Packets are merged by pts so the
    result stays seek-friendly.
    """
    import av
    video_in = av.open(str(video_path))
    audio_in = av.open(str(audio_path))
    output = av.open(str(final_path), "w", format="mp4")
    try:
        video_out = output.add_stream_from_template(
            video_in.streams.video[0])
        audio_out = output.add_stream_from_template(
            audio_in.streams.audio[0])
        video_iter = _iter_packets(video_in, video_in.streams.video[0])
        audio_iter = _iter_packets(audio_in, audio_in.streams.audio[0])
        video_packet = next(video_iter, None)
        audio_packet = next(audio_iter, None)
        while video_packet is not None or audio_packet is not None:
            video_sec = (float(video_packet.pts * video_packet.time_base)
                         if video_packet is not None
                         and video_packet.pts is not None else 1e18)
            audio_sec = (float(audio_packet.pts * audio_packet.time_base)
                         if audio_packet is not None
                         and audio_packet.pts is not None else 1e18)
            if audio_packet is None or (
                    video_packet is not None and video_sec <= audio_sec):
                video_packet.stream = video_out
                output.mux(video_packet)
                video_packet = next(video_iter, None)
            else:
                audio_packet.stream = audio_out
                output.mux(audio_packet)
                audio_packet = next(audio_iter, None)
    finally:
        by_close = []
        for name, item in (("output", output), ("video", video_in),
                           ("audio", audio_in)):
            try:
                item.close()
            except Exception as exc:  # pragma: no cover - defensive cleanup
                by_close.append((name, exc))


def _human_bytes(size):
    try:
        value = float(size)
    except (TypeError, ValueError):
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{value:.1f} GB"


class RecorderError(RuntimeError):
    """A user-readable recording failure."""


def _error_text(exc):
    text = str(exc).strip() or type(exc).__name__
    low = text.lower()
    if "graphics capture" in low or "capture session" in low:
        return tr("无法启动 Melora 窗口捕获：", "Could not capture the "
                  "Melora window: ") + text
    if "permission" in low or "access is denied" in low:
        return tr("没有权限录制屏幕或写入输出目录：",
                  "Permission denied while capturing or writing: ") + text
    if "no space" in low or "disk full" in low:
        return tr("磁盘空间不足，录屏已停止。", "Not enough disk space to "
                  "continue recording.")
    return text


# ---------------------------------------------------------------------------
# screen recorder
# ---------------------------------------------------------------------------
class ScreenRecorder:
    """Record Melora's window (plus HUD overlay and system audio) to MP4."""

    def __init__(self, output_dir="", resolution="source",
                 include_audio=True, hwnd=None, monitor=None,
                 audio_device="", fps=FPS):
        self.output_dir = normalize_output_dir(output_dir)
        self.resolution = normalize_resolution(resolution)
        self.include_audio = bool(include_audio)
        self.hwnd = int(hwnd) if hwnd else None
        self.monitor = (dict(monitor) if monitor
                        else monitor_for_window(self.hwnd))
        if self.monitor is None:
            self.monitor = default_monitor()
        self.audio_device = str(audio_device or "")
        self.fps = max(1, int(fps or FPS))

        self.final_path = ""
        self.video_tmp = ""
        self.audio_tmp = ""
        self.mux_tmp = ""
        self.state = "idle"
        self.started_at = 0.0
        self.started_monotonic = 0.0
        self.stopped_at = 0.0
        self._stopped_monotonic = 0.0
        self.source_size = (0, 0)
        self.target_size = (0, 0)
        self.width = 0
        self.height = 0
        self.frames = 0
        self.duration = 0.0
        self.audio_ok = False
        self.has_audio = False
        self.audio_requested = self.include_audio
        self.audio_error = ""
        self.video_error = ""
        self.warnings = []
        self.error = ""
        self.bytes = 0
        self.finished = False

        self._av = None
        self._capture = None
        self._capture_control = None
        self._capture_closed = False
        self._video_container = None
        self._video_stream = None
        self._audio_container = None
        self._audio_stream = None
        self._encoder_thread = None
        self._audio_thread = None
        self._stop_event = threading.Event()
        self._first_frame = threading.Event()
        self._audio_ready = threading.Event()
        self._audio_start = threading.Event()
        self.ended_event = threading.Event()
        self._frame_lock = threading.Lock()
        self._latest_frame = None
        self._last_copy = 0.0
        # Transparent HUD snapshot (BGRA premultiplied) and its normalized
        # rectangle inside the captured window.  Updated by the GUI thread.
        self._overlay = None
        self._overlay_lock = threading.Lock()
        self._audio_packets = 0
        self._audio_samples = 0
        self._audio_start_est = 0.0
        self._t0 = 0.0

    # -- public state ------------------------------------------------------
    def elapsed(self):
        if self.state == "recording" and self._t0:
            return max(0.0, time.monotonic() - self._t0)
        if self.state == "stopping" and self._t0:
            return max(0.0, (self._stopped_monotonic or time.monotonic())
                       - self._t0)
        if self.finished and self.duration:
            return self.duration
        if self.finished and self.frames:
            return self.frames / float(self.fps)
        return 0.0

    @property
    def is_capturing(self):
        return self.state == "recording" and not self.capture_ended()

    def capture_ended(self):
        if self._capture_closed:
            return True
        if self.video_error:
            return True
        if self._encoder_thread is not None and not self._encoder_thread.is_alive():
            return True
        return False

    def audio_device_name(self):
        return self.audio_device

    # -- start -------------------------------------------------------------
    def start(self):
        if self.state != "idle":
            raise RecorderError(tr("录屏已经启动", "A recording is already "
                                   "running"))
        self.state = "starting"
        self.error = ""
        self.warnings = []
        try:
            if os.name != "nt":
                raise RecorderError(tr("内置录屏仅支持 Windows。",
                                       "The built-in recorder requires "
                                       "Windows."))
            if not self.hwnd:
                raise RecorderError(tr(
                    "找不到要录制的 Melora 窗口。",
                    "The Melora window to record was not found."))
            if (os.path.exists(self.output_dir)
                    and not os.path.isdir(self.output_dir)):
                raise RecorderError(tr(
                    "输出位置不是文件夹：", "Output location is not a "
                    "folder: ") + self.output_dir)
            try:
                os.makedirs(self.output_dir, exist_ok=True)
            except OSError as exc:
                raise RecorderError(tr(
                    "无法创建输出文件夹：", "Could not create the output "
                    "folder: ") + str(exc))
            try:
                free = shutil.disk_usage(self.output_dir).free
            except OSError:
                free = None
            if free is not None and free < MIN_FREE_BYTES:
                raise RecorderError(tr(
                    f"磁盘空间不足（至少需要 {MIN_FREE_BYTES // (1024 * 1024)}"
                    " MB 可用空间）。",
                    f"Not enough disk space (need at least "
                    f"{MIN_FREE_BYTES // (1024 * 1024)} MB free)."))

            self.final_path = unique_output_path(self.output_dir)
            stem = os.path.splitext(os.path.basename(self.final_path))[0]
            self.video_tmp = os.path.join(
                self.output_dir, "." + stem + ".video.tmp.mp4")
            self.audio_tmp = os.path.join(
                self.output_dir, "." + stem + ".audio.tmp.mp4")
            self.mux_tmp = os.path.join(
                self.output_dir, "." + stem + ".mux.tmp.mp4")
            for path in (self.video_tmp, self.audio_tmp, self.mux_tmp):
                try:
                    if os.path.exists(path):
                        os.remove(path)
                except OSError:
                    pass

            import av
            self._av = av
            self._start_capture()
            # Open the loopback recorder immediately so its startup overlaps
            # with the first captured frame.  It buffers until _audio_start is
            # set and trims that pre-roll against the video clock.
            if self.include_audio:
                self._start_audio()
            if not self._first_frame.wait(4.0):
                detail = (self.video_error or self.audio_error
                          or tr("没有收到窗口画面帧", "no window frames "
                              "arrived"))
                raise RecorderError(tr(
                    "无法启动 Melora 窗口捕获：", "Could not capture the "
                    "Melora window: ") + str(detail))
            with self._frame_lock:
                first = self._latest_frame
            if first is None:
                raise RecorderError(tr("没有收到窗口画面帧",
                                       "no window frames arrived"))
            self.source_size = (int(first.shape[1]), int(first.shape[0]))
            self.target_size = target_size(
                self.source_size[0], self.source_size[1], self.resolution)
            self.width, self.height = self.target_size
            self._open_video()

            if self.include_audio:
                self._wait_audio_ready(2.5)
                self.audio_ok = bool(self._audio_ready.is_set()
                                     and not self.audio_error)
            else:
                self.audio_ok = False

            self._t0 = time.monotonic()
            self.started_at = time.time()
            self.started_monotonic = self._t0
            self._audio_start.set()
            self.state = "recording"
            self._encoder_thread = threading.Thread(
                target=self._encode_loop, name="melora-rec-video",
                daemon=True)
            self._encoder_thread.start()
            return {
                "ok": True,
                "path": self.final_path,
                "width": self.width,
                "height": self.height,
                "fps": self.fps,
                "audio": bool(self.audio_ok),
                "audio_requested": bool(self.include_audio),
                "started_monotonic": self.started_monotonic,
            }
        except Exception as exc:
            self.error = _error_text(exc)
            self._cleanup_after_failure()
            self.state = "idle"
            self.ended_event.set()
            if isinstance(exc, RecorderError):
                raise
            raise RecorderError(self.error)

    def _wait_audio_ready(self, timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._audio_ready.wait(0.05):
                return True
            if self.audio_error:
                return False
            if self._audio_thread is not None and not self._audio_thread.is_alive():
                return False
        return self._audio_ready.is_set()

    # -- Windows Graphics Capture -----------------------------------------
    def _start_capture(self):
        WindowsCapture = _load_windows_capture()
        attempts = []
        last_exc = None
        # draw_border=False hides the yellow capture outline where the OS
        # supports the toggle (Windows 11); Windows 10 19045 rejects that
        # option, so retry with the API default.
        try:
            build = int(sys.getwindowsversion().build)
        except Exception:
            build = 0
        order = (False, None) if build >= 22000 else (None, False)
        for draw_border in order:
            try:
                capture = WindowsCapture(
                    cursor_capture=False, draw_border=draw_border,
                    window_hwnd=self.hwnd)

                @capture.event
                def on_frame_arrived(frame, control):
                    self._on_capture_frame(frame)

                @capture.event
                def on_closed():
                    self._capture_closed = True

                control = capture.start_free_threaded()
                self._capture = capture
                self._capture_control = control
                return
            except Exception as exc:
                last_exc = exc
                attempts.append(str(exc))
                continue
        detail = attempts[-1] if attempts else str(last_exc)
        raise RecorderError(
            tr("无法启动 Melora 窗口捕获：", "Could not capture the Melora "
               "window: ") + str(detail))

    def _on_capture_frame(self, frame):
        try:
            now = time.monotonic()
            with self._frame_lock:
                if self._latest_frame is not None and now - self._last_copy < 0.024:
                    return
                self._latest_frame = frame.frame_buffer[:, :, :3].copy()
                self._last_copy = now
            self._first_frame.set()
        except Exception as exc:
            self.video_error = f"{type(exc).__name__}: {exc}"
            self._first_frame.set()

    # -- video -------------------------------------------------------------
    def _open_video(self):
        if self._av is None:
            import av
            self._av = av
        container = self._av.open(self.video_tmp, "w", format="mp4")
        try:
            stream = container.add_stream("libx264", rate=self.fps)
            stream.width = int(self.width)
            stream.height = int(self.height)
            stream.pix_fmt = "yuv420p"
            stream.time_base = Fraction(1, self.fps)
            stream.options = {
                "preset": "ultrafast",
                "crf": "21",
                "g": str(self.fps * 2),
                "bf": "0",
                "tune": "zerolatency",
            }
        except Exception:
            try:
                container.close()
            except Exception:
                pass
            raise RecorderError(tr(
                "无法初始化 H.264 编码器（缺少 libx264）。",
                "Could not initialise the H.264 encoder (libx264 is "
                "missing)."))
        self._video_container = container
        self._video_stream = stream

    # -- HUD overlay -------------------------------------------------------
    def set_overlay(self, image_bgra, rect):
        """Set the latest lyric-HUD snapshot.

        ``image_bgra`` is an HxWx4 uint8 array in premultiplied BGRA (matching
        ``QImage.Format_ARGB32_Premultiplied``); ``rect`` is
        ``(x, y, width, height)`` normalized to the Melora window.  Pass
        ``None`` to remove the overlay.
        """
        if image_bgra is None:
            self.clear_overlay()
            return
        try:
            with self._overlay_lock:
                self._overlay = (image_bgra, tuple(float(v) for v in rect))
        except Exception:
            pass

    def clear_overlay(self):
        with self._overlay_lock:
            self._overlay = None

    def _composite_overlay(self, frame):
        """Alpha-blend the live HUD over a captured BGR frame.

        The HUD is Melora's own widget, rendered to a transparent image and
        composited here; the window capture itself only contains the main
        window.  This keeps lyrics in the video without ever capturing the
        desktop, other applications, the mouse pointer or the REC pill.
        """
        try:
            with self._overlay_lock:
                overlay = self._overlay
            if overlay is None:
                return frame
            import numpy as np
            from PIL import Image
            src, rect = overlay
            height, width = frame.shape[:2]
            xr, yr, wr, hr = rect
            x0 = int(round(xr * width))
            y0 = int(round(yr * height))
            w = int(round(wr * width))
            h = int(round(hr * height))
            if w <= 0 or h <= 0:
                return frame
            # Work on a copy: the capture slot keeps the original frame and
            # may be reused for the tail padding at stop.
            out_frame = frame.copy()
            if src.shape[1] != w or src.shape[0] != h:
                # Resize all four premultiplied channels (the array is BGRA
                # but interpolation is channel-agnostic; PIL's RGBA label is
                # only used as a 4-channel container here).
                src = np.asarray(
                    Image.fromarray(src, "RGBA").resize(
                        (w, h), Image.Resampling.BILINEAR), dtype=np.uint8)
            sx0 = max(0, -x0)
            sy0 = max(0, -y0)
            dx0 = max(0, x0)
            dy0 = max(0, y0)
            ww = min(w - sx0, width - dx0)
            hh = min(h - sy0, height - dy0)
            if ww <= 0 or hh <= 0:
                return out_frame
            # The HUD is mostly transparent (about 8% of its pixels have
            # alpha > 0).  Blending only those pixels with integer maths is
            # ~4-5x faster than converting the whole plate to float32, which
            # matters because this runs on the encoder thread: the previous
            # 21-24 ms float blend capped encoding at ~20-25 fps, so the
            # fixed 30 fps timeline played the galaxy in slow motion and
            # padded the stop with a long frozen last frame.
            part = src[sy0:sy0 + hh, sx0:sx0 + ww]
            alpha = part[..., 3]
            ys, xs = np.nonzero(alpha)
            if len(ys) == 0:
                return out_frame
            a = alpha[ys, xs].astype(np.uint16)
            inv = 255 - a
            tint = part[ys, xs, :3].astype(np.uint16)
            under = out_frame[dy0:dy0 + hh, dx0:dx0 + ww]
            base = under[ys, xs].astype(np.uint16)
            blended = tint + (base * inv[:, None] + 127) // 255
            np.minimum(blended, 255, out=blended)
            under[ys, xs] = blended.astype(np.uint8)
            return out_frame
        except Exception:
            return frame

    def _encode_loop(self):
        av = self._av
        container = self._video_container
        stream = self._video_stream
        width, height = self.width, self.height
        frames_written = 0
        last_array = None
        last_pts = -1
        try:
            interval = 1.0 / float(self.fps)
            next_t = self._t0
            while not self._stop_event.is_set():
                now = time.monotonic()
                if now < next_t:
                    self._stop_event.wait(min(next_t - now, 0.02))
                    continue
                # Stamp frames by wall-clock time.  The old code numbered
                # frames sequentially, so whenever encoding fell behind the
                # galaxy played in slow motion and the tail was padded with
                # a frozen last frame.  Now a missed slot is skipped (the
                # video jumps ahead to real time) instead of stretching it.
                slot = _frame_slot(now - self._t0, self.fps)
                if slot <= last_pts:
                    next_t = self._t0 + (last_pts + 1) * interval
                    self._stop_event.wait(
                        min(max(0.0, next_t - now), 0.02))
                    continue
                with self._frame_lock:
                    array = self._latest_frame
                if array is None:
                    self._stop_event.wait(0.01)
                    continue
                array = self._composite_overlay(array)
                frame = av.VideoFrame.from_ndarray(array, format="bgr24")
                if frame.width != width or frame.height != height:
                    frame = frame.reformat(width=width, height=height,
                                           format="yuv420p")
                else:
                    frame = frame.reformat(format="yuv420p")
                frame.pts = slot
                frame.time_base = Fraction(1, self.fps)
                for packet in stream.encode(frame):
                    container.mux(packet)
                last_array = array
                last_pts = slot
                frames_written += 1
                next_t = self._t0 + (slot + 1) * interval

            stop_at = self._stopped_monotonic or time.monotonic()
            elapsed = max(0.0, stop_at - self._t0)
            target_frames = max(1, int(round(elapsed * self.fps)))
            # Bridge the small gap between the last encoded slot and the
            # stop moment.  The cap (0.4 s) prevents a multi-second frozen
            # tail if the encoder was badly starved or stalled.
            pad_end = _tail_pad_end(last_pts, target_frames, self.fps)
            if last_array is not None:
                while last_pts + 1 < pad_end:
                    last_pts += 1
                    frame = av.VideoFrame.from_ndarray(
                        last_array, format="bgr24")
                    if frame.width != width or frame.height != height:
                        frame = frame.reformat(width=width, height=height,
                                               format="yuv420p")
                    else:
                        frame = frame.reformat(format="yuv420p")
                    frame.pts = last_pts
                    frame.time_base = Fraction(1, self.fps)
                    for packet in stream.encode(frame):
                        container.mux(packet)
                    frames_written += 1
            for packet in stream.encode():
                container.mux(packet)
            container.close()
            self.frames = frames_written
            self.duration = ((last_pts + 1) / float(self.fps)
                             if last_pts >= 0 else 0.0)
        except Exception as exc:
            self.video_error = f"{type(exc).__name__}: {exc}"
            try:
                container.close()
            except Exception:
                pass
            self.frames = frames_written
            self.duration = ((last_pts + 1) / float(self.fps)
                             if last_pts >= 0 else 0.0)
        finally:
            self.ended_event.set()

    # -- audio -------------------------------------------------------------
    def _start_audio(self):
        self._audio_thread = threading.Thread(
            target=self._audio_loop, name="melora-rec-audio", daemon=True)
        self._audio_thread.start()

    def _pick_speaker(self):
        import soundcard as sc
        pref = self.audio_device
        if pref:
            try:
                for speaker in sc.all_speakers():
                    if (str(getattr(speaker, "id", "")) == pref
                            or str(getattr(speaker, "name", "")) == pref):
                        return speaker
            except Exception:
                pass
        return sc.default_speaker()

    def _audio_loop(self):
        import soundcard as sc
        import av
        last_exc = None
        try:
            speaker = self._pick_speaker()
            mic = sc.get_microphone(id=speaker.id, include_loopback=True)
        except Exception as exc:
            self.audio_error = _error_text(exc)
            return
        for channels in (2, 1):
            if self._stop_event.is_set():
                break
            try:
                with mic.recorder(samplerate=AUDIO_RATE, channels=channels,
                                  blocksize=AUDIO_BLOCKSIZE) as rec:
                    self._run_audio_session(av, rec, speaker)
                if self._audio_packets:
                    return
            except Exception as exc:
                last_exc = exc
                if self._audio_packets:
                    self.audio_error = _error_text(exc)
                    return
                if self._stop_event.is_set():
                    return
                continue
        if last_exc is not None:
            self.audio_error = _error_text(last_exc)
        elif not self.audio_error and not self._stop_event.is_set():
            self.audio_error = tr("没有可用的系统声音设备",
                                  "no system audio device is available")

    def _run_audio_session(self, av, rec, speaker):
        """Record loopback blocks and encode them into a sidecar AAC MP4."""
        container = av.open(self.audio_tmp, "w", format="mp4")
        stream = container.add_stream("aac", rate=AUDIO_RATE)
        stream.layout = "stereo"
        stream.bit_rate = AUDIO_BITRATE
        stream.time_base = Fraction(1, AUDIO_RATE)
        self._audio_container = container
        self._audio_stream = stream
        pending = []
        position = 0
        output_pos = 0
        started = False
        skip = 0
        try:
            while not self._stop_event.is_set():
                data = rec.record(numframes=AUDIO_BLOCKSIZE)
                if data is None or len(data) == 0:
                    continue
                array = _as_stereo_float(data)
                count = len(array)
                block_pos = position
                position += count
                if not self._audio_ready.is_set():
                    self._audio_start_est = (
                        time.monotonic() - count / float(AUDIO_RATE))
                    self._audio_ready.set()
                if not started:
                    pending.append((block_pos, array))
                    if not self._audio_start.is_set():
                        continue
                    started = True
                    skip = int(round(max(
                        0.0, (self._t0 or time.monotonic())
                        - self._audio_start_est) * AUDIO_RATE))
                    for pos, block in pending:
                        output_pos = self._encode_audio_block(
                            stream, container, pos, block, skip, output_pos)
                    pending = []
                else:
                    output_pos = self._encode_audio_block(
                        stream, container, block_pos, array, skip, output_pos)
            for packet in stream.encode():
                container.mux(packet)
                self._audio_packets += 1
            self._audio_samples = output_pos
            container.close()
            self._audio_container = None
        except Exception:
            try:
                container.close()
            except Exception:
                pass
            self._audio_container = None
            raise
        finally:
            pending = []

    def _encode_audio_block(self, stream, container, block_pos, array,
                            skip, output_pos):
        import numpy as np
        count = len(array)
        if block_pos + count <= skip:
            return output_pos
        if block_pos < skip:
            array = array[skip - block_pos:]
        if not len(array):
            return output_pos
        pcm = np.clip(array, -1.0, 1.0)
        pcm = (pcm * 32767.0).astype(np.int16)
        frame = av_audio_frame(pcm)
        frame.sample_rate = AUDIO_RATE
        frame.pts = output_pos
        frame.time_base = Fraction(1, AUDIO_RATE)
        for packet in stream.encode(frame):
            container.mux(packet)
            self._audio_packets += 1
        return output_pos + len(array)

    # -- stop / cleanup ----------------------------------------------------
    def stop(self):
        if self.state == "idle":
            return self._result()
        if self.state == "starting":
            self._cleanup_after_failure()
            self.state = "idle"
            raise RecorderError(tr("录屏尚未开始，已取消。",
                                   "The recording had not started yet."))
        self.state = "stopping"
        self.stopped_at = time.time()
        stop_wall = time.monotonic()
        self._stopped_monotonic = stop_wall
        self._stop_event.set()
        if self._capture_control is not None:
            try:
                self._capture_control.stop()
            except Exception:
                pass
            try:
                self._capture_control.wait()
            except Exception:
                pass
        if self._audio_thread is not None and self._audio_thread.is_alive():
            self._audio_thread.join(timeout=4.0)
        if self._encoder_thread is not None and self._encoder_thread.is_alive():
            self._encoder_thread.join(timeout=20.0)
        self.ended_event.set()
        self.warnings = []
        if self.video_error:
            self.warnings.append(tr(
                "录制过程中出错，已保存之前录到的部分。",
                "The recorder hit an error; the part recorded so far was "
                "kept."))
        if self.include_audio:
            if self.audio_error:
                self.warnings.append(tr(
                    "系统声音不可用或中途中断。",
                    "System audio was unavailable or was interrupted."))
            elif self._audio_packets == 0:
                self.warnings.append(tr(
                    "系统声音不可用。", "System audio was unavailable."))
        video_ready = (os.path.exists(self.video_tmp)
                       and os.path.getsize(self.video_tmp) > 1024)
        if not video_ready:
            self._cleanup_temp_files()
            self.state = "idle"
            self.error = self.video_error or tr(
                "没有录到有效画面。", "No usable frames were recorded.")
            raise RecorderError(self.error)

        audio_ready = (self._audio_packets > 0 and self.audio_tmp
                       and os.path.exists(self.audio_tmp)
                       and os.path.getsize(self.audio_tmp) > 1024)
        merged = False
        try:
            if audio_ready:
                try:
                    mux_recordings(self.video_tmp, self.audio_tmp,
                                   self.mux_tmp)
                    os.replace(self.mux_tmp, self.final_path)
                    merged = True
                except Exception as exc:
                    self.warnings.append(tr(
                        "系统声音合并失败，已保存无声视频。",
                        "Could not merge system audio; saved a silent "
                        "video."))
                    self.audio_error = _error_text(exc)
            if not merged:
                os.replace(self.video_tmp, self.final_path)
            self.has_audio = merged
            self.bytes = os.path.getsize(self.final_path)
        except Exception as exc:
            self.error = _error_text(exc)
            self.state = "idle"
            self.ended_event.set()
            raise RecorderError(self.error)
        finally:
            self._cleanup_temp_files()
        self.state = "idle"
        self.finished = True
        self.ended_event.set()
        try:
            self.stopped_at = time.time()
        except Exception:
            pass
        return self._result(wall_elapsed=stop_wall - self._t0)

    def _result(self, wall_elapsed=None):
        duration = (self.duration if self.duration
                    else (self.frames / float(self.fps) if self.frames
                          else max(0.0, wall_elapsed or 0.0)))
        return {
            "ok": True,
            "path": self.final_path,
            "width": self.width,
            "height": self.height,
            "fps": self.fps,
            "frames": self.frames,
            "duration": round(duration, 3),
            "bytes": self.bytes,
            "audio_ok": bool(self.has_audio),
            "audio_requested": bool(self.include_audio),
            "warnings": list(self.warnings),
            "resolution": self.resolution,
            "size_text": _human_bytes(self.bytes),
        }

    def _cleanup_temp_files(self):
        for path in (self.video_tmp, self.audio_tmp, self.mux_tmp):
            if not path:
                continue
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass

    def _cleanup_after_failure(self):
        self._stop_event.set()
        self._audio_start.set()
        if self._capture_control is not None:
            try:
                self._capture_control.stop()
            except Exception:
                pass
            try:
                self._capture_control.wait()
            except Exception:
                pass
        if self._audio_thread is not None and self._audio_thread.is_alive():
            self._audio_thread.join(timeout=2.0)
        if self._encoder_thread is not None and self._encoder_thread.is_alive():
            self._encoder_thread.join(timeout=5.0)
        for container in (self._audio_container, self._video_container):
            if container is not None:
                try:
                    container.close()
                except Exception:
                    pass
        self._audio_container = None
        self._video_container = None
        self._cleanup_temp_files()


def _as_stereo_float(data):
    import numpy as np
    array = np.asarray(data, dtype=np.float32)
    if array.ndim == 1:
        array = array[:, None]
    if array.shape[1] == 1:
        array = np.repeat(array, 2, axis=1)
    elif array.shape[1] > 2:
        array = array[:, :2]
    return np.ascontiguousarray(array, dtype=np.float32)


def av_audio_frame(pcm):
    """Small indirection so tests can fake the PyAV encoder if needed."""
    import av
    return av.AudioFrame.from_ndarray(
        pcm.reshape(1, -1), format="s16", layout="stereo")


# ---------------------------------------------------------------------------
# on-screen "REC" indicator
# ---------------------------------------------------------------------------
class RecordingIndicator(QWidget):
    """Top-most REC pill that can be excluded from Windows screen capture.

    A translucent (per-pixel-alpha) Qt window cannot be excluded with
    ``SetWindowDisplayAffinity`` (the API rejects it), so this window paints
    an opaque pill and is shaped with a rounded window region instead.  That
    keeps the capture exclusion working while still looking like a floating
    dark pill.
    """

    HEIGHT = 46
    MARGIN_TOP = 18

    def __init__(self):
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWindowTitle("Melora REC")
        self.capture_excluded = False
        self._mode = "idle"
        self._started_mono = 0.0
        self._frozen_elapsed = 0.0
        self._audio_ok = True
        self._audio_requested = True
        self._screen_geometry = None
        self._available_geometry = None
        self._timer = QTimer(self)
        self._timer.setInterval(45)
        self._timer.timeout.connect(self._on_tick)
        self.resize(280, self.HEIGHT)

    # -- state -------------------------------------------------------------
    @property
    def mode(self):
        return self._mode

    def show_prepare(self, screen=None):
        self._remember_screen(screen)
        self._mode = "prepare"
        self._started_mono = 0.0
        self._frozen_elapsed = 0.0
        self._audio_ok = True
        self._audio_requested = True
        self._relayout()
        self.show()
        self.raise_()
        self._apply_capture_affinity()
        self._timer.start()

    def show_recording(self, started_mono, audio_ok=True,
                       audio_requested=True, screen=None):
        self._remember_screen(screen)
        self._mode = "recording"
        self._started_mono = float(started_mono or time.monotonic())
        self._audio_ok = bool(audio_ok)
        self._audio_requested = bool(audio_requested)
        self._relayout()
        if not self.isVisible():
            self.show()
        self.raise_()
        self._apply_capture_affinity()
        self._timer.start()
        self.update()

    def set_saving(self, elapsed=0.0):
        self._mode = "saving"
        self._frozen_elapsed = max(0.0, float(elapsed or 0.0))
        self._relayout()
        if self.isVisible():
            self.raise_()
            self.update()

    def hide_indicator(self):
        self._timer.stop()
        self._mode = "idle"
        self.hide()

    def _on_tick(self):
        if self._mode == "recording":
            self.update()

    def _remember_screen(self, screen):
        if screen is None:
            app = QApplication.instance()
            screen = app.primaryScreen() if app is not None else None
        if screen is None:
            return
        try:
            self._screen_geometry = screen.geometry()
            self._available_geometry = screen.availableGeometry()
        except Exception:
            pass

    def _apply_capture_affinity(self):
        self.capture_excluded = False
        if os.name != "nt":
            return False
        try:
            from ctypes import wintypes
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.SetWindowDisplayAffinity.argtypes = [
                wintypes.HWND, wintypes.DWORD]
            user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
            # A native handle and a mapped window are needed for WDA to
            # succeed; process pending show/mask events once.
            QApplication.processEvents()
            hwnd = int(self.winId())
            ok = bool(user32.SetWindowDisplayAffinity(
                hwnd, WDA_EXCLUDEFROMCAPTURE))
            self.capture_excluded = ok
            return ok
        except Exception:
            self.capture_excluded = False
            return False

    # -- geometry / paint --------------------------------------------------
    def _elapsed(self):
        if self._mode == "recording":
            return max(0.0, time.monotonic() - self._started_mono)
        if self._mode == "saving":
            return self._frozen_elapsed
        return 0.0

    def _audio_bad(self):
        return (self._mode == "recording" and self._audio_requested
                and not self._audio_ok)

    def _hint_text(self):
        if self._mode == "prepare":
            return tr("准备中…", "Preparing…")
        if self._mode == "saving":
            return tr("保存中…", "Saving…")
        return tr("Ctrl+Alt+R 结束", "Ctrl+Alt+R to stop")

    def _suffix_text(self):
        return ("  ·  " + tr("仅画面", "video only")) if self._audio_bad() else ""

    def _timer_text(self):
        if self._mode == "prepare":
            return "--:--"
        if self._mode == "saving":
            return format_duration(self._frozen_elapsed)
        return format_duration(self._elapsed())

    def _font(self, size, weight, mono=False):
        font = QFont()
        if mono:
            font.setFamilies(["Cascadia Mono", "Consolas",
                              "Microsoft YaHei UI", "Segoe UI"])
        else:
            font.setFamilies(["Microsoft YaHei UI", "Yu Gothic UI",
                              "Segoe UI"])
        font.setPointSizeF(size)
        font.setWeight(weight)
        return font

    def _metrics(self):
        rec_font = self._font(8.5, QFont.Weight.DemiBold)
        rec_font.setLetterSpacing(
            QFont.SpacingType.PercentageSpacing, 116.0)
        time_font = self._font(12.0, QFont.Weight.DemiBold, mono=True)
        hint_font = self._font(8.5, QFont.Weight.Normal)
        rec = "REC"
        timer = "00:00"
        hint = self._hint_text()
        suffix = self._suffix_text()
        rec_w = QFontMetricsF(rec_font).horizontalAdvance(rec)
        timer_w = QFontMetricsF(time_font).horizontalAdvance(timer)
        hint_metrics = QFontMetricsF(hint_font)
        hint_w = (hint_metrics.horizontalAdvance(hint)
                  + hint_metrics.horizontalAdvance(suffix))
        width = int(math.ceil(18 + 10 + 9 + rec_w + 8 + timer_w + 13 + 1
                              + 12 + hint_w + 18))
        return {
            "rec_font": rec_font, "time_font": time_font,
            "hint_font": hint_font, "rec": rec, "timer": timer,
            "hint": hint, "suffix": suffix, "rec_w": rec_w,
            "timer_w": timer_w, "width": max(240, width),
            "height": self.HEIGHT,
        }

    def _relayout(self):
        metrics = self._metrics()
        width = int(metrics["width"])
        if self.width() != width or self.height() != self.HEIGHT:
            self.resize(width, self.HEIGHT)
        self._apply_mask()
        self._reposition()

    def _apply_mask(self):
        width, height = self.width(), self.height()
        if os.name == "nt":
            # QRegion(QBitmap) did not clip this Qt tool window (the window
            # stayed rectangular and showed the default light background
            # around the pill), so clip it natively.  SetWindowRgn works on
            # the opaque, capture-excluded window and gives clean rounded
            # corners in screenshots and on screen.
            try:
                user32 = ctypes.WinDLL("user32", use_last_error=True)
                gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
                gdi32.CreateRoundRectRgn.argtypes = [ctypes.c_int] * 6
                gdi32.CreateRoundRectRgn.restype = ctypes.c_void_p
                gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
                gdi32.DeleteObject.restype = ctypes.c_int
                user32.SetWindowRgn.argtypes = [
                    ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool]
                user32.SetWindowRgn.restype = ctypes.c_int
                dpr = float(self.devicePixelRatioF() or 1.0)
                pixel_w = max(2, int(round(width * dpr)))
                pixel_h = max(2, int(round(height * dpr)))
                region = gdi32.CreateRoundRectRgn(
                    0, 0, pixel_w + 1, pixel_h + 1, pixel_h, pixel_h)
                if region and user32.SetWindowRgn(
                        int(self.winId()), region, True):
                    return
                if region:
                    gdi32.DeleteObject(region)
            except Exception:
                pass
        # Non-Windows fallback (the recorder itself is Windows-only): use a
        # Qt mask built from an explicit rounded region.
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, width, height),
                            height / 2.0, height / 2.0)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def _reposition(self):
        if self._available_geometry is not None:
            area = self._available_geometry
        elif self._screen_geometry is not None:
            area = self._screen_geometry
        else:
            return
        x = area.x() + (area.width() - self.width()) // 2
        y = area.y() + self.MARGIN_TOP
        self.move(int(x), int(y))

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            metrics = self._metrics()
            width, height = self.width(), self.height()
            radius = height / 2.0
            rect = QRectF(0.5, 0.5, width - 1.0, height - 1.0)

            background = QLinearGradient(0, 0, width, 0)
            background.setColorAt(0.0, QColor("#090f1b"))
            background.setColorAt(0.55, QColor("#0c1322"))
            background.setColorAt(1.0, QColor("#0e1527"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(background)
            painter.drawRoundedRect(rect, radius, radius)

            sheen = QLinearGradient(0, 0, 0, height)
            sheen.setColorAt(0.0, QColor(180, 220, 255, 18))
            sheen.setColorAt(0.45, QColor(180, 220, 255, 0))
            painter.setBrush(sheen)
            painter.drawRoundedRect(rect, radius, radius)

            border = QLinearGradient(0, 0, width, 0)
            border.setColorAt(0.0, QColor(105, 224, 244, 170))
            border.setColorAt(0.55, QColor(155, 140, 250, 130))
            border.setColorAt(1.0, QColor(255, 159, 196, 160))
            painter.setPen(QPen(border, 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(
                rect.adjusted(0.5, 0.5, -0.5, -0.5),
                radius - 0.5, radius - 0.5)

            x = 18.0
            center_y = height / 2.0
            now = time.monotonic()
            if self._mode == "recording":
                pulse = 0.5 + 0.5 * math.sin(
                    (now - self._started_mono) * 2.0 * math.pi / 1.8)
            else:
                pulse = 0.35
            if self._mode == "recording":
                dot_color = QColor("#ff5d7a")
            elif self._mode == "saving":
                dot_color = QColor("#ffce8a")
            else:
                dot_color = QColor("#6fe3f2")

            dot = QPointF(x + 5.0, center_y)
            glow = QRadialGradient(dot, 12.0)
            glow.setColorAt(0.0, QColor(dot_color.red(), dot_color.green(),
                                       dot_color.blue(), int(90 + 70 * pulse)))
            glow.setColorAt(0.45, QColor(dot_color.red(), dot_color.green(),
                                        dot_color.blue(),
                                        int(32 + 26 * pulse)))
            glow.setColorAt(1.0, QColor(dot_color.red(), dot_color.green(),
                                       dot_color.blue(), 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(glow)
            painter.drawEllipse(dot, 12.0, 12.0)
            painter.setBrush(dot_color)
            dot_radius = 4.1 + 0.45 * pulse
            painter.drawEllipse(dot, dot_radius, dot_radius)
            painter.setBrush(QColor(255, 255, 255, 120))
            painter.drawEllipse(QPointF(dot.x() - 1.2, dot.y() - 1.3),
                                1.0, 1.0)
            x += 10.0 + 9.0

            painter.setFont(metrics["rec_font"])
            painter.setPen(QColor("#ffb3c4"))
            painter.drawText(QPointF(x, center_y + 4.0), metrics["rec"])
            x += metrics["rec_w"] + 8.0

            painter.setFont(metrics["time_font"])
            painter.setPen(QColor("#f2f7ff"))
            painter.drawText(QPointF(x, center_y + 4.5),
                             self._timer_text())
            x += metrics["timer_w"] + 13.0

            painter.setPen(QPen(QColor(150, 175, 210, 70), 1))
            painter.drawLine(QPointF(x, center_y - 9.0),
                             QPointF(x, center_y + 9.0))
            x += 12.0

            painter.setFont(metrics["hint_font"])
            painter.setPen(QColor("#9fb0c8"))
            painter.drawText(QPointF(x, center_y + 4.0), metrics["hint"])
            if metrics["suffix"]:
                x += QFontMetricsF(metrics["hint_font"]).horizontalAdvance(
                    metrics["hint"])
                painter.setPen(QColor("#ffce8a"))
                painter.drawText(QPointF(x, center_y + 4.0),
                                 metrics["suffix"])
        finally:
            painter.end()
