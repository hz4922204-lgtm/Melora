# -*- coding: utf-8 -*-
"""Melora — borderless music visualizer window + lyric clock."""
import bisect
import colorsys
import json
import math
import os
import queue
import re
import sys
import threading
import time
import types

_sp = [p for p in sys.path if p.endswith("site-packages")]
for _p in _sp:
    if _p not in sys.path:
        sys.path.append(_p)

from PyQt6.QtCore import QObject, Qt, QRectF, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QBrush, QColor, QFont, QIcon, QImage, QLinearGradient, QPainter,
    QPainterPath, QPen, QPixmap, QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QMenu, QSystemTrayIcon, QWidget,
)

import audio
import diagnostics
import i18n
import lattice
import recorder
import updates
import widgets
from i18n import tr
from melora_version import APP_VERSION


_DEFAULT_GAINS = {
    "kick": 1.0, "bass": 1.0, "vocal": 1.0,
    "high": 1.0, "pluck": 1.0, "width": 1.0, "centroid": 1.0,
}
_crash_fp = None
_instance_mutex = None


def _song_key(title, artist):
    return f"{(title or '').strip()}|{(artist or '').strip()}"


_OUTPUT_LATENCY_LIMIT_MS = 1000.0


def _short_text(value, limit=78):
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[:max(1, limit - 1)] + "…"


def _clamp_output_latency_ms(value):
    """Global lyric delay in milliseconds; positive delays the lyrics.

    Player engines report their position before the audio has actually
    reached the speakers.  A positive value moves the displayed lyric clock
    back so lines appear later, in step with what is heard.  Zero keeps the
    old behaviour.
    """
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(v):
        return 0.0
    return max(-_OUTPUT_LATENCY_LIMIT_MS,
               min(_OUTPUT_LATENCY_LIMIT_MS, v))


def _base_dir():
    """Writable app directory: next to Melora.exe when frozen."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _app_icon_path():
    return os.path.join(_base_dir(), "assets", "melora.ico")


def _app_icon_png_path():
    return os.path.join(_base_dir(), "assets", "melora.png")


def _load_app_icon():
    """Load the shared Melora icon; an empty QIcon means use the fallback."""
    try:
        path = _app_icon_path()
        if os.path.exists(path):
            icon = QIcon(path)
            if not icon.isNull():
                return icon
    except Exception:
        pass
    return QIcon()


def _set_app_user_model_id():
    """Give the taskbar a stable identity so it groups under Melora's icon."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "hz4922204.Melora")
    except Exception:
        pass


def _activate_existing_window():
    """Bring the already-running Melora window to the foreground."""
    if os.name != "nt":
        return
    try:
        import ctypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
        user32.FindWindowW.restype = ctypes.c_void_p
        user32.IsIconic.argtypes = [ctypes.c_void_p]
        user32.IsIconic.restype = ctypes.c_int
        user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
        for _ in range(80):
            hwnd = user32.FindWindowW(None, "Melora")
            if hwnd:
                user32.ShowWindow(hwnd, 9 if user32.IsIconic(hwnd) else 5)
                user32.SetForegroundWindow(hwnd)
                return
            time.sleep(0.1)
    except Exception:
        pass


def _acquire_single_instance():
    """Only one Melora process may own the visualizer at a time.

    A second shortcut click wakes the existing window instead of creating
    another 10-thread OpenMP renderer and another audio-capture loop.
    """
    global _instance_mutex
    if os.name != "nt":
        return True
    try:
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        handle = kernel32.CreateMutexW(None, False, "Local\\Melora_SingleInstance")
        err = ctypes.get_last_error()
        if not handle:
            return True
        if err == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle(handle)
            _activate_existing_window()
            return False
        _instance_mutex = handle
        return True
    except Exception:
        return True


def _estimate_line_seconds(text):
    """Rough time needed to sing one line (used to cut long interludes)."""
    s = str(text or "").strip()
    cjk = len(re.findall(r"[\u3400-\u9fff]", s))
    words = len(re.findall(r"[A-Za-z0-9]+(?:'[A-Za-z]+)?", s))
    other = len(re.findall(r"[^\sA-Za-z0-9\u3400-\u9fff]", s))
    est = 1.10 + 0.22 * cjk + 0.34 * words + 0.04 * other
    return max(2.2, min(7.0, est))


class _FetchBridge(QObject):
    """Carries worker-thread results back to the GUI thread."""

    sig_lyrics = pyqtSignal(str, object, str, object)   # key, lines, status, resolved
    sig_cover = pyqtSignal(str, object, str)           # key, bytes or None, source
    sig_variants = pyqtSignal(str, object)             # key, candidate list


class _FallbackWidget(QWidget):
    """Error surface shown when the OpenGL galaxy renderer cannot start."""

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(7, 10, 24))
        p.setPen(QColor(190, 200, 230))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                   "Melora\nOpenGL required")
        p.end()

    def set_audio(self, *args, **kwargs):
        pass

    def set_palette(self, colors):
        pass

    def set_cover_image(self, image):
        pass


class VizWindow(QMainWindow):
    """Borderless translucent visualizer window."""

    def __init__(self):
        super().__init__()
        self._icon_path = _app_icon_path()
        self._app_icon = _load_app_icon()
        if not self._app_icon.isNull():
            self.setWindowIcon(self._app_icon)
        # Background calls (update check, media keys) return through this
        # queue and are delivered on the GUI thread by _drain_bg.
        self._bg_queue = queue.Queue()
        self._bg_timer = QTimer(self)
        self._bg_timer.timeout.connect(self._drain_bg)
        self._bg_timer.start(150)
        self._update_inflight = False
        self._update_checked_once = False
        self._update_result = None
        self.renderer = None
        self.palette = None
        self.capture = None
        self.click_through = False
        self._is_fullscreen = False
        self._drag = None
        self._prev_level = 0.0
        self._beat = 0.0
        self._t = 0.0

        # lyric / clock state
        self._lyrics = []
        self._lyric_times = []
        self._lyric_words = []
        self._lyric_variants = []
        self._lyric_variant_index = 0
        self._lyric_variant_loading = False
        self._lyric_idx = -2
        self._lyric_key = ""
        self._lyric_offset = 0.0
        self._pos_sec = 0.0
        self._clock_anchored = False
        self._clock_at = None
        self._clock_base = 0.0
        self._clock_running = False
        self._sound_hold_until = 0.0
        self._jump_streak = 0
        self._jump_dir = 0.0
        self._seek_seq = 0
        self._last_tick = None
        self._media_playing = False
        self._was_playing = False
        self._media_key = ""
        self._media_duration = 0.0
        self._song_changed_at = 0.0
        self._fetch_status = ""
        self._fetch_retries = 0
        self._fetch_inflight = set()
        self._loading_since = 0.0
        self._hint_hold_until = 0.0
        self._fetch_bridge = _FetchBridge(self)
        self._fetch_bridge.sig_lyrics.connect(self._on_fetch_lyrics)
        self._fetch_bridge.sig_cover.connect(self._on_fetch_cover)
        self._fetch_bridge.sig_variants.connect(self._on_lyric_variants)
        # cover state for the current track
        self._cover_key = ""
        self._cover_placeholder = False
        self._smtc_art_key = ""
        # NetEase / QQ / Kugou / Kuwo can ship different artwork for the
        # same recording; covers follow the active player's catalogue.
        self._cover_source = ""
        self._artist = ""
        self._title = ""
        self._channel_values = {}
        self._tuner = None
        self._config_path = os.path.join(_base_dir(), "viz_config.json")
        self._layer_gains = dict(_DEFAULT_GAINS)
        self._audio_device_pref = ""
        self._low_power = False
        self._output_latency_ms = 0.0
        self._low_power_last_tick = 0.0
        self._lyric_sources = ["netease", "kugou", "kuwo", "qq",
                               "lrclib", "spotify", "apple", "amazon"]
        # Built-in recorder settings (persisted with the rest of the config).
        self._record_dir = recorder.default_output_dir()
        self._record_resolution = "source"
        self._record_audio = True
        try:
            if os.path.exists(self._config_path):
                cfg = json.load(open(self._config_path, encoding="utf-8"))
                if isinstance(cfg, dict):
                    gains = cfg.get("gains")
                    if isinstance(gains, dict):
                        for k in self._layer_gains:
                            if k in gains:
                                self._layer_gains[k] = max(
                                    0.0, min(2.0, float(gains[k])))
                    self._audio_device_pref = str(
                        cfg.get("audio_device") or "")
                    self._low_power = bool(cfg.get("low_power"))
                    self._output_latency_ms = _clamp_output_latency_ms(
                        cfg.get("output_latency_ms", 0.0))
                    src = cfg.get("lyric_sources")
                    if isinstance(src, list):
                        self._lyric_sources = [str(x) for x in src]
                    if "record_dir" in cfg:
                        self._record_dir = recorder.normalize_output_dir(
                            cfg.get("record_dir"))
                    if "record_resolution" in cfg:
                        self._record_resolution = (
                            recorder.normalize_resolution(
                                cfg.get("record_resolution")))
                    if "record_audio" in cfg:
                        self._record_audio = bool(cfg.get("record_audio"))
        except Exception:
            pass
        try:
            import netease
            self._lyric_sources = netease.set_enabled_providers(
                self._lyric_sources)
        except Exception:
            pass

        # --- window chrome ---
        # The OpenGL galaxy is the only renderer; the window stays opaque.
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
        )
        self.setStyleSheet("background: #04060c;")
        self.setWindowTitle("Melora")
        self.resize(1280, 720)

        # --- renderer ---
        try:
            self.renderer = lattice.LatticeRenderer(22, 12)
        except Exception as e:
            self.renderer = types.SimpleNamespace(ok=False, error=e)

        # --- palette ---
        try:
            import palette as _pal
            self.palette = _pal.Palette()
        except Exception as e:
            self.palette = types.SimpleNamespace(
                ok=False, error=e, colors=[(90, 190, 255)])

        # --- surface: OpenGL galaxy only ---
        try:
            import gl_viz
            self.widget = gl_viz.create_visualizer(self)
            print("GPU mode:", type(self.widget).__name__, file=sys.stderr)
        except Exception as e:
            print("GPU init failed:", e, file=sys.stderr)
            self.widget = _FallbackWidget(self)
        self.setCentralWidget(self.widget)
        try:
            if hasattr(self.widget, "set_layer_gains"):
                self.widget.set_layer_gains(self._layer_gains)
            if hasattr(self.widget, "set_low_power"):
                self.widget.set_low_power(self._low_power)
        except Exception:
            pass

        # --- control bar ---
        self.bar = None
        try:
            self.bar = widgets.TopBar(self)
            if isinstance(self.bar, QWidget):
                self.bar.setParent(self)
                self.bar.hide()          # immersive by default
                self.bar.raise_()
            if self.bar is not None:
                if hasattr(self.bar, "on_lock"):
                    self.bar.on_lock = self._toggle_lock
                if hasattr(self.bar, "on_quit"):
                    self.bar.on_quit = self.close
                if hasattr(self.bar, "on_fullscreen"):
                    self.bar.on_fullscreen = self._toggle_fullscreen
                if hasattr(self.bar, "on_settings"):
                    self.bar.on_settings = self._toggle_tuner
        except Exception:
            self.bar = None

        # --- lyric / now-playing HUD (top-level overlay window) ---
        try:
            self.hud = LyricHud(self)
            self._place_hud()
            self.hud.show()
        except Exception:
            self.hud = None

        # Lyric offsets are stored PER SONG. A single global file used to leak
        # one calibration (e.g. +210 s) into every other track; it is ignored.
        self._lyric_offset = 0.0
        self._offsets = {}
        self._offset_path = os.path.join(_base_dir(), "lyric_offsets.json")
        try:
            if os.path.exists(self._offset_path):
                raw = json.load(open(self._offset_path, encoding="utf-8"))
                if isinstance(raw, dict):
                    for k, v in raw.items():
                        try:
                            self._offsets[str(k)] = max(-600.0, min(600.0,
                                                                  float(v)))
                        except Exception:
                            continue
        except Exception:
            self._offsets = {}

        # bar + debug UI float in on mouse move / key press, fade after idle
        self.setMouseTracking(True)
        self._bar_timer = QTimer(self)
        self._bar_timer.setSingleShot(True)
        self._bar_timer.timeout.connect(self._hide_ui)

        # --- system audio (WASAPI loopback) ---
        try:
            self.capture = audio.SpectrumCapture()
            if hasattr(self.capture, "device_pref"):
                self.capture.device_pref = self._audio_device_pref
        except Exception as e:
            self.capture = types.SimpleNamespace(ok=False, error=e)

        self._tick_count = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(16)

        try:
            if self.capture is not None and hasattr(self.capture, "start"):
                self.capture.start()
        except Exception:
            pass

        # Palette worker is now a pure art->palette converter. The duplicate
        # SMTC polling thread it used to start is intentionally gone: all
        # now-playing metadata comes from smtc_state, one source of truth.
        self._palette_worker = None
        try:
            import palette as _pal
            if hasattr(_pal, "PaletteWorker") and self.palette is not None:
                self._palette_worker = _pal.PaletteWorker(
                    self.palette, callback=self._on_palette)
                if hasattr(self._palette_worker, "sig_cover"):
                    self._palette_worker.sig_cover.connect(self._on_cover)
                if hasattr(self._palette_worker, "sig_art"):
                    self._palette_worker.sig_art.connect(self._on_art)
        except Exception:
            self._palette_worker = None

        try:
            self._setup_safety()
        except Exception:
            self._tray = None
            self._rescue_timer = None
        self._cleanup_caches()
        self._prune_timer = QTimer(self)
        self._prune_timer.timeout.connect(self._cleanup_caches)
        self._prune_timer.start(6 * 60 * 60 * 1000)
        # One quiet update check shortly after startup.  Only a newer release
        # produces a short HUD hint; offline/errors stay silent.
        self._update_timer = QTimer(self)
        self._update_timer.setSingleShot(True)
        self._update_timer.timeout.connect(
            lambda: self._check_for_updates(False))
        self._update_timer.start(6000)
        # Recording state lives on the GUI thread; the capture/encode threads
        # and the sidecar mux are owned by recorder.ScreenRecorder.
        self._rec_state = "idle"
        self._recorder = None
        self._rec_indicator = None
        self._rec_excluded = False
        self._rec_output_path = ""
        self._rec_message = ""
        self._rec_audio_ok = False
        self._rec_audio_requested = True
        self._rec_screen = None
        self._rec_tuner_was_visible = False
        self._rec_last_result = {}
        self._close_after_record = False
        self._rec_watch_timer = QTimer(self)
        self._rec_watch_timer.timeout.connect(self._rec_watchdog)
        self._rec_watch_timer.start(300)
        # The lyric HUD is a separate transparent window, so it is rendered
        # to an image on the GUI thread and handed to the encoder while the
        # recorder captures only Melora's main window.
        self._rec_overlay_timer = QTimer(self)
        self._rec_overlay_timer.setInterval(33)
        self._rec_overlay_timer.timeout.connect(self._push_rec_overlay)

    # ---------------- safety: global rescue keys + tray + no topmost ----
    def _setup_safety(self):
        """Always leave a way out: never rely on clicking a locked window."""
        self._rescue_prev = {}
        self._rescue_timer = QTimer(self)
        self._rescue_timer.timeout.connect(self._poll_rescue_keys)
        self._rescue_timer.start(75)
        self._tray = None
        self._tray_menu = None
        try:
            if not QSystemTrayIcon.isSystemTrayAvailable():
                return
            tray_icon = self._app_icon
            if tray_icon.isNull():
                # Fallback only: the shipped asset is assets/melora.ico.
                pm = QPixmap(64, 64)
                pm.fill(Qt.GlobalColor.transparent)
                p = QPainter(pm)
                p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                g = QRadialGradient(32, 32, 30)
                g.setColorAt(0.0, QColor(255, 208, 180))
                g.setColorAt(0.45, QColor(226, 126, 92))
                g.setColorAt(1.0, QColor(38, 30, 78))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(g)
                p.drawEllipse(6, 6, 52, 52)
                p.setPen(QColor(24, 18, 34))
                f = QFont("Segoe UI", 23, QFont.Weight.Bold)
                p.setFont(f)
                p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, "♪")
                p.end()
                tray_icon = QIcon(pm)
            self._tray = QSystemTrayIcon(tray_icon, self)
            self._tray.setToolTip("Melora · " + tr("音乐可视化",
                                                   "Music Visualizer"))
            menu = QMenu()
            act_show = menu.addAction(tr("显示并解除锁定",
                                         "Show and unlock"))
            act_show.triggered.connect(self._rescue_unlock_show)
            act_tuner = menu.addAction(tr("设置 / 调音台", "Settings"))
            act_tuner.triggered.connect(self._toggle_tuner)
            act_fetch = menu.addAction(tr("重新获取歌词/封面 (R)",
                                          "Fetch lyrics + cover (R)"))
            act_fetch.triggered.connect(self._manual_retry)
            act_full = menu.addAction(tr("退出全屏", "Exit fullscreen"))
            act_full.triggered.connect(self.exit_fullscreen)
            menu.addSeparator()
            act_quit = menu.addAction(tr("退出", "Quit"))
            act_quit.triggered.connect(self.close)
            self._tray.setContextMenu(menu)
            self._tray_menu = menu
            self._tray.activated.connect(self._tray_activated)
            self._tray.show()
        except Exception:
            self._tray = None

    def _tray_activated(self, reason):
        try:
            R = QSystemTrayIcon.ActivationReason
            if reason in (R.Trigger, R.DoubleClick):
                self._rescue_unlock_show()
        except Exception:
            pass

    def _rescue_unlock_show(self):
        if self.click_through:
            self._toggle_lock(False)
        if self._is_fullscreen:
            self.exit_fullscreen()
        try:
            self.showNormal()
            self.raise_()
            self.activateWindow()
            self._wake_ui()
            if self.hud is not None:
                self.hud.show()
                self._place_hud()
        except Exception:
            pass

    def _rescue_toggle_lock(self):
        if self.click_through:
            self._toggle_lock(False)
        else:
            self._toggle_lock(True)

    def _poll_rescue_keys(self):
        """Global rescue keys, polled with GetAsyncKeyState:
           Ctrl+Alt+L = toggle click-through, Ctrl+Alt+Q = quit,
           Ctrl+Alt+G = tuner panel, Ctrl+Alt+Y = next lyric version,
           Ctrl+Alt+Space = play/pause, Ctrl+Alt+numpad 4/6 = prev/next,
           Ctrl+Alt+R = start/stop screen recording,
           Esc = leave fullscreen and unlock when the app is locked/overlaid.
        """
        if os.name != "nt":
            return
        try:
            import ctypes
            u = ctypes.windll.user32

            def down(vk):
                return bool(u.GetAsyncKeyState(vk) & 0x8000)

            ctrl, alt = down(0x11), down(0x12)
            combo_l = ctrl and alt and down(0x4C)
            combo_q = ctrl and alt and down(0x51)
            combo_g = ctrl and alt and down(0x47)
            combo_y = ctrl and alt and down(0x59)
            combo_r = ctrl and alt and down(0x52)
            combo_space = ctrl and alt and down(0x20)
            # With NumLock off the numpad 4/6 keys report as Left/Right.
            numlock_off = not (u.GetKeyState(0x90) & 1)
            numpad_prev = down(0x64) or (numlock_off and down(0x25))
            numpad_next = down(0x66) or (numlock_off and down(0x27))
            combo_prev = ctrl and alt and numpad_prev
            combo_next = ctrl and alt and numpad_next
            esc = down(0x1B)
            prev = self._rescue_prev
            if combo_l and not prev.get("l"):
                self._rescue_toggle_lock()
            if combo_q and not prev.get("q"):
                self.close()
            if combo_g and not prev.get("g"):
                self._toggle_tuner()
            if combo_y and not prev.get("y"):
                self._cycle_lyric_variant()
            if combo_r and not prev.get("r"):
                self._toggle_recording()
            if combo_space and not prev.get("space"):
                self._media_action("toggle")
            if combo_prev and not prev.get("prev"):
                self._media_action("prev")
            if combo_next and not prev.get("next"):
                self._media_action("next")
            if (esc and not prev.get("esc")
                    and (self._is_fullscreen or self.click_through)):
                if self.click_through:
                    self._toggle_lock(False)
                if self._is_fullscreen:
                    self.exit_fullscreen()
            prev["l"] = combo_l
            prev["q"] = combo_q
            prev["g"] = combo_g
            prev["y"] = combo_y
            prev["r"] = combo_r
            prev["space"] = combo_space
            prev["prev"] = combo_prev
            prev["next"] = combo_next
            prev["esc"] = esc
        except Exception:
            pass

    def _set_temp_hint(self, text, seconds=7.0):
        self._hint_hold_until = time.monotonic() + seconds
        try:
            if self.hud is not None:
                self.hud.set_hint(text)
                self.hud.update()
        except Exception:
            pass

    # ---------------- background worker / media keys / updates ---------------
    def _bg_call(self, fn, callback):
        """Run fn off the GUI thread and deliver its result via _drain_bg."""
        def work():
            try:
                result = fn()
            except Exception as exc:
                result = exc
            self._bg_queue.put((callback, (result,)))

        threading.Thread(target=work, daemon=True, name="melora-bg").start()

    def _drain_bg(self):
        while True:
            try:
                callback, args = self._bg_queue.get_nowait()
            except queue.Empty:
                break
            try:
                callback(*args)
            except Exception:
                pass

    def _media_action(self, action):
        """Play/pause, previous and next through the Windows media session.

        Only the current session is controlled; there is no playlist UI and
        no extra button.  The player itself decides whether a command is
        supported, and a brief HUD hint reports the outcome.
        """
        if action not in ("toggle", "prev", "next"):
            return
        try:
            import smtc_state
        except Exception:
            return
        state = smtc_state.get_state() or {}
        if not (state.get("title") or "").strip() and not (
                state.get("app") or "").strip():
            self._set_temp_hint(tr("没有正在播放的歌曲",
                                   "Nothing is playing"), 2.2)
            return

        def work():
            before = bool((smtc_state.get_state() or {}).get("playing"))
            ok = bool(smtc_state.control(action))
            playing = None
            if ok and action == "toggle":
                # Confirm the new state when the clock updates quickly.  Some
                # players' local fallback needs a couple of seconds to infer a
                # pause, so an unconfirmed toggle still reports success instead
                # of showing the wrong "playing" state.
                deadline = time.monotonic() + 1.0
                while time.monotonic() < deadline:
                    time.sleep(0.12)
                    now_playing = bool(
                        (smtc_state.get_state() or {}).get("playing"))
                    if now_playing != before:
                        playing = now_playing
                        break
            return {"ok": ok, "playing": playing, "action": action}

        self._bg_call(work, self._on_media_result)

    def _on_media_result(self, result):
        if isinstance(result, Exception) or not isinstance(result, dict) \
                or not result.get("ok"):
            self._set_temp_hint(self._media_failure_hint(), 2.6)
            return
        action = result.get("action")
        if action == "toggle":
            if result.get("playing") is True:
                text = tr("已播放", "Playing")
            elif result.get("playing") is False:
                text = tr("已暂停", "Paused")
            else:
                text = tr("已切换播放状态", "Playback toggled")
        elif action == "prev":
            text = tr("上一首", "Previous track")
        else:
            text = tr("下一首", "Next track")
        self._set_temp_hint(text, 1.6)

    def _media_failure_hint(self):
        return tr("当前播放器没有响应媒体控制",
                  "The current player did not accept media control")

    def _check_for_updates(self, manual=False):
        """Quiet GitHub release check; results land in Settings → About."""
        if self._update_inflight:
            if manual and self._tuner is not None:
                try:
                    self._tuner.set_update_checking()
                except Exception:
                    pass
            return
        if not manual and self._update_checked_once:
            return
        self._update_inflight = True
        self._update_checked_once = True
        if manual and self._tuner is not None:
            try:
                self._tuner.set_update_checking()
            except Exception:
                pass

        def done(result):
            self._update_inflight = False
            if not isinstance(result, dict):
                result = {
                    "ok": False, "current": APP_VERSION, "latest": "",
                    "tag": "", "name": "", "url": updates.RELEASES_URL,
                    "published_at": "", "newer": False,
                    "error": repr(result), "error_kind": "error",
                    "error_detail": "",
                }
            self._update_result = result
            if self._tuner is not None:
                try:
                    self._tuner.set_update_result(result)
                except Exception:
                    pass
            if (not manual and result.get("ok") and result.get("newer")):
                latest = result.get("latest") or ""
                self._set_temp_hint(
                    tr(f"发现新版本 {latest} · 设置 → 关于 查看",
                       f"Update {latest} available · Settings → About"),
                    6.0)

        self._bg_call(lambda: updates.check_for_update(APP_VERSION), done)

    def _diagnostics_payload(self):
        """Safe in-process snapshot for Settings → Diagnostics and export."""
        try:
            import smtc_state
            import player_local
            smtc = smtc_state.get_state() or {}
            local = player_local.snapshot(2.5)
        except Exception:
            smtc, local = {}, {}
        ui = {
            "title": self._title,
            "artist": self._artist,
            "app": smtc.get("app") or "",
            "lyric_lines": len(self._lyrics),
            "lyric_idx": self._lyric_idx,
            "lyric_offset": round(float(self._lyric_offset), 3),
            "output_latency_ms": round(float(self._output_latency_ms), 2),
            "playing": bool(self._media_playing),
            "pos_sec": round(float(self._pos_sec), 3),
            "fullscreen": bool(self._is_fullscreen),
            "click_through": bool(self.click_through),
            "cover_placeholder": bool(self._cover_placeholder),
            "fps": round(float(getattr(self.widget, "fps", 0.0) or 0.0), 1),
        }
        config = {
            "gains": dict(self._layer_gains),
            "audio_device": self._audio_device_pref,
            "low_power": bool(self._low_power),
            "output_latency_ms": round(float(self._output_latency_ms), 2),
            "lyric_sources": list(self._lyric_sources),
        }
        tokens = {}
        try:
            import netease
            tokens = {
                "netease": bool(netease.token_configured()),
                "spotify": bool(netease.spotify_token_configured()),
            }
        except Exception:
            pass
        extra = {}
        try:
            cache_dir = os.path.join(_base_dir(), "lrc_cache")
            count = 0
            for _root, _dirs, files in os.walk(cache_dir):
                count += len(files)
            extra["lyric_cache_files"] = count
        except Exception:
            pass
        try:
            if self._icon_path and os.path.exists(self._icon_path):
                extra["icon_bytes"] = os.path.getsize(self._icon_path)
        except Exception:
            pass
        try:
            rec = self._recording_ui_state()
            extra["recording"] = {
                "state": rec.get("state"),
                "dir": rec.get("dir"),
                "resolution": rec.get("resolution"),
                "target_w": rec.get("target_w"),
                "target_h": rec.get("target_h"),
                "audio": rec.get("audio"),
                "audio_ok": rec.get("audio_ok"),
                "output": rec.get("output"),
            }
        except Exception:
            pass
        return diagnostics.collect_diagnostics(
            APP_VERSION, _base_dir(), smtc=smtc, local=local, ui=ui,
            config=config, tokens=tokens, extra=extra)

    def _open_data_dir(self):
        try:
            os.startfile(_base_dir())
        except Exception:
            pass

    # ---------------- built-in screen recording -----------------------------
    def _screen_for_monitor(self, monitor):
        try:
            device = str((monitor or {}).get("device") or "")
            for screen in QApplication.screens():
                if device and screen.name().lower() == device.lower():
                    return screen
            if self.isVisible():
                screen = QApplication.screenAt(self.frameGeometry().center())
                if screen is not None:
                    return screen
            return QApplication.primaryScreen()
        except Exception:
            return None

    def _get_rec_indicator(self):
        if self._rec_indicator is None:
            self._rec_indicator = recorder.RecordingIndicator()
        return self._rec_indicator

    def _recording_ui_state(self):
        """Snapshot used by Settings → Recording and diagnostics."""
        try:
            # The recorder captures Melora's own window, so its physical
            # (device-pixel) size drives the source frame and resolution
            # choices, not the monitor.
            dpr = float(self.devicePixelRatioF() or 1.0)
            window_w = max(2, int(round(self.width() * dpr)))
            window_h = max(2, int(round(self.height() * dpr)))
        except Exception:
            window_w, window_h = 1280, 720
        active = (self._recorder
                  if self._rec_state in ("starting", "recording", "stopping")
                  else None)
        if active is not None:
            src_w, src_h = active.source_size or (window_w, window_h)
            target_w, target_h = active.target_size or recorder.target_size(
                src_w, src_h, active.resolution)
            resolution = active.resolution
            directory = active.output_dir
            include_audio = active.include_audio
            output = active.final_path
            audio_ok = bool(active.audio_ok)
            elapsed = (active.elapsed()
                       if self._rec_state in ("recording", "stopping") else 0.0)
        else:
            resolution = recorder.effective_resolution(
                self._record_resolution, window_h)
            target_w, target_h = recorder.target_size(
                window_w, window_h, resolution)
            directory = self._record_dir
            include_audio = bool(self._record_audio)
            output = ""
            audio_ok = False
            elapsed = 0.0
        return {
            "state": self._rec_state,
            "dir": directory,
            "default_dir": recorder.default_output_dir(),
            "resolution": resolution,
            "configured_resolution": self._record_resolution,
            "target_w": int(target_w),
            "target_h": int(target_h),
            "audio": include_audio,
            "audio_ok": audio_ok,
            "audio_requested": include_audio if active is None else bool(
                active.include_audio),
            "source_w": int(src_w) if active is not None else int(window_w),
            "source_h": int(src_h) if active is not None else int(window_h),
            "source_label": tr("Melora 窗口", "Melora window"),
            "window_w": int(window_w),
            "window_h": int(window_h),
            "output": output,
            "elapsed": max(0.0, float(elapsed)),
            "last_error": self._rec_message,
        }

    def _notify_rec_ui(self):
        if self._tuner is None:
            return
        refresh = getattr(self._tuner, "refresh_recording", None)
        if callable(refresh):
            try:
                refresh()
            except Exception:
                pass

    def _apply_record_dir(self, value):
        self._record_dir = recorder.normalize_output_dir(value)
        self._rec_message = ""
        self._save_config()
        return self._record_dir

    def _apply_record_resolution(self, value):
        self._record_resolution = recorder.normalize_resolution(value)
        self._rec_message = ""
        self._save_config()

    def _apply_record_audio(self, value):
        self._record_audio = bool(value)
        self._rec_message = ""
        self._save_config()

    def _reset_record_dir(self):
        self._record_dir = recorder.default_output_dir()
        self._rec_message = ""
        self._save_config()
        return self._record_dir

    def _open_record_dir(self):
        try:
            os.makedirs(self._record_dir, exist_ok=True)
            os.startfile(self._record_dir)
        except Exception as exc:
            self._set_temp_hint(
                tr("无法打开输出文件夹：", "Could not open the output folder: ")
                + _short_text(exc), 5.0)

    def _toggle_recording(self):
        """Ctrl+Alt+R: idle starts, recording stops and saves."""
        if self._rec_state == "idle":
            self._start_recording()
        elif self._rec_state == "recording":
            self._stop_recording()
        # starting/stopping: ignore the repeated press instead of queuing a
        # second start or cutting off the save.

    def _start_recording(self):
        if self._rec_state != "idle":
            return
        self._rec_state = "starting"
        self._rec_message = ""
        self._rec_audio_ok = False
        self._rec_audio_requested = bool(self._record_audio)
        self._rec_output_path = ""
        self._rec_last_result = {}
        try:
            hwnd = int(self.winId())
            monitor = (recorder.monitor_for_window(hwnd)
                       or recorder.default_monitor())
            screen = self._screen_for_monitor(monitor)
            self._rec_screen = screen
            self._recorder = recorder.ScreenRecorder(
                self._record_dir, self._record_resolution,
                self._record_audio, hwnd=hwnd, monitor=monitor,
                audio_device=self._audio_device_pref)
        except Exception as exc:
            self._recorder = None
            self._rec_state = "idle"
            self._rec_message = _short_text(exc)
            self._set_temp_hint(
                tr("无法开始录屏：", "Could not start recording: ")
                + self._rec_message, 6.0)
            self._notify_rec_ui()
            return

        self._rec_excluded = False
        try:
            indicator = self._get_rec_indicator()
            indicator.show_prepare(screen)
            self._rec_excluded = bool(indicator.capture_excluded)
        except Exception as exc:
            self._rec_message = _short_text(exc)
            try:
                self._recorder._cleanup_after_failure()
            except Exception:
                pass
            self._recorder = None
            self._rec_state = "idle"
            self._set_temp_hint(
                tr("无法显示录屏提示，未开始录制：",
                   "Could not show the REC indicator; not recording: ")
                + self._rec_message, 6.0)
            self._notify_rec_ui()
            return
        self._notify_rec_ui()
        # Window capture never includes the separate REC window; the display
        # affinity flag is only a second line of defence for screen captures.
        QTimer.singleShot(180, self._begin_recording_worker)

    def _abort_recording_start(self):
        """Closing the window while the prompt is still showing."""
        try:
            if self._recorder is not None:
                self._recorder._cleanup_after_failure()
        except Exception:
            pass
        self._recorder = None
        self._rec_state = "idle"
        self._rec_overlay_timer.stop()
        if self._rec_indicator is not None:
            try:
                self._rec_indicator.hide_indicator()
            except Exception:
                pass
        self._notify_rec_ui()
        if self._close_after_record:
            self._close_after_record = False
            QTimer.singleShot(0, self.close)

    def _begin_recording_worker(self):
        if self._rec_state != "starting" or self._recorder is None:
            return
        if self._close_after_record:
            self._abort_recording_start()
            return
        # The settings panel is a top-most window; leaving it open would put
        # it into a full-screen recording.  Tuck it away and bring it back
        # after the save (or after a failed start).
        self._rec_tuner_was_visible = bool(
            self._tuner is not None and self._tuner.isVisible())
        if self._rec_tuner_was_visible:
            try:
                self._tuner.hide()
            except Exception:
                pass
        rec = self._recorder

        def work():
            try:
                return {"ok": True, "info": rec.start()}
            except Exception as exc:
                return {"ok": False, "error": _short_text(exc)}

        self._bg_call(work, self._on_recorder_started)

    def _on_recorder_started(self, result):
        if self._rec_state != "starting":
            return
        indicator = self._rec_indicator
        if not isinstance(result, dict) or not result.get("ok"):
            error = ""
            if isinstance(result, dict):
                error = str(result.get("error") or "")
            else:
                error = _short_text(result)
            self._rec_state = "idle"
            self._recorder = None
            self._rec_message = error or tr("录屏启动失败",
                                            "Could not start recording")
            self._rec_last_result = {}
            if indicator is not None:
                try:
                    indicator.hide_indicator()
                except Exception:
                    pass
            self._set_temp_hint(
                tr("无法开始录屏：", "Could not start recording: ")
                + _short_text(self._rec_message, 70), 7.0)
            self._rec_overlay_timer.stop()
            self._restore_tuner_after_recording()
            self._notify_rec_ui()
            if self._close_after_record:
                self._close_after_record = False
                QTimer.singleShot(0, self.close)
            return
        info = result.get("info") or {}
        self._rec_last_result = dict(info)
        self._rec_state = "recording"
        self._rec_output_path = str(info.get("path") or "")
        self._rec_audio_ok = bool(info.get("audio"))
        self._rec_audio_requested = bool(info.get("audio_requested"))
        self._rec_message = ""
        if indicator is not None:
            try:
                indicator.show_recording(
                    info.get("started_monotonic"), audio_ok=self._rec_audio_ok,
                    audio_requested=self._rec_audio_requested,
                    screen=self._rec_screen)
            except Exception:
                pass
        self._push_rec_overlay()
        if self._rec_overlay_timer is not None:
            self._rec_overlay_timer.start()
        self._notify_rec_ui()
        if self._close_after_record:
            self._stop_recording()

    def _stop_recording(self):
        if self._rec_state != "recording" or self._recorder is None:
            return
        self._rec_state = "stopping"
        rec = self._recorder
        if self._rec_overlay_timer is not None:
            self._rec_overlay_timer.stop()
        if self._rec_indicator is not None:
            try:
                self._rec_indicator.set_saving(rec.elapsed())
            except Exception:
                pass
        self._notify_rec_ui()

        def work():
            try:
                return {"ok": True, "info": rec.stop()}
            except Exception as exc:
                return {"ok": False, "error": _short_text(exc)}

        self._bg_call(work, self._on_recorder_stopped)

    def _on_recorder_stopped(self, result):
        self._rec_state = "idle"
        self._recorder = None
        if self._rec_overlay_timer is not None:
            self._rec_overlay_timer.stop()
        if self._rec_indicator is not None:
            try:
                self._rec_indicator.hide_indicator()
            except Exception:
                pass
        if not isinstance(result, dict) or not result.get("ok"):
            self._rec_last_result = {}
            error = (str(result.get("error") or "")
                     if isinstance(result, dict) else _short_text(result))
            self._rec_message = error or tr("录屏保存失败",
                                            "Could not save the recording")
            self._set_temp_hint(
                tr("录屏保存失败：", "Could not save recording: ")
                + _short_text(self._rec_message, 70), 7.0)
        else:
            info = result.get("info") or {}
            self._rec_last_result = dict(info)
            path = str(info.get("path") or "")
            self._rec_output_path = path
            warnings = [str(w) for w in (info.get("warnings") or [])]
            self._rec_message = "; ".join(warnings)
            name = os.path.basename(path) if path else tr(
                "未命名文件", "unnamed file")
            silent = any(("无声" in w or "silent" in w.lower())
                         for w in warnings)
            if silent:
                text = tr("录屏已保存（无声）：", "Recording saved (silent): ")
            else:
                text = tr("录屏已保存：", "Recording saved: ")
            self._set_temp_hint(text + name, 6.0)
        self._notify_rec_ui()
        self._restore_tuner_after_recording()
        if self._close_after_record:
            self._close_after_record = False
            QTimer.singleShot(0, self.close)

    def _restore_tuner_after_recording(self):
        was_visible = bool(getattr(self, "_rec_tuner_was_visible", False))
        self._rec_tuner_was_visible = False
        if not was_visible or self._close_after_record or self._tuner is None:
            return
        try:
            self._tuner.show()
            self._tuner.raise_()
            self._tuner.activateWindow()
            self._notify_rec_ui()
        except Exception:
            pass

    def _push_rec_overlay(self):
        """Render the lyric HUD to a transparent image for the encoder.

        The HUD is a separate top-level window, so WGC window capture of the
        main window cannot see it.  Rendering it to premultiplied BGRA and
        compositing it in the encoder keeps Melora's lyrics in the recording
        while the capture itself stays strictly window-only.
        """
        if (self._rec_state != "recording" or self._recorder is None
                or self.hud is None):
            return
        try:
            if not self.hud.isVisible():
                self._recorder.clear_overlay()
                return
            import numpy as np
            img = self.hud.grab().toImage().convertToFormat(
                QImage.Format.Format_ARGB32_Premultiplied)
            w, h = img.width(), img.height()
            if w <= 0 or h <= 0:
                return
            ptr = img.constBits()
            ptr.setsize(img.sizeInBytes())
            stride = img.bytesPerLine() // 4
            rgba = np.frombuffer(ptr, dtype=np.uint8).reshape(
                h, stride, 4)[:, :w, :].copy()
            main_w = max(1, int(self.width()))
            main_h = max(1, int(self.height()))
            rect = ((self.hud.x() - self.x()) / float(main_w),
                    (self.hud.y() - self.y()) / float(main_h),
                    float(self.hud.width()) / float(main_w),
                    float(self.hud.height()) / float(main_h))
            self._recorder.set_overlay(rgba, rect)
        except Exception:
            pass

    def _rec_watchdog(self):
        if self._rec_state != "recording" or self._recorder is None:
            return
        try:
            ended = self._recorder.capture_ended()
        except Exception:
            ended = True
        if ended:
            self._stop_recording()

    # ---------------- tuner panel / persisted configuration ----------------
    def _save_config(self):
        try:
            data = {
                "gains": {k: round(float(v), 3)
                          for k, v in self._layer_gains.items()},
                "audio_device": self._audio_device_pref,
                "low_power": bool(self._low_power),
                "output_latency_ms": round(float(self._output_latency_ms), 2),
                "lyric_sources": list(self._lyric_sources),
                "record_dir": getattr(self, "_record_dir",
                                      recorder.default_output_dir()),
                "record_resolution": getattr(self, "_record_resolution",
                                             "source"),
                "record_audio": bool(getattr(self, "_record_audio", True)),
            }
            tmp = self._config_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self._config_path)
        except Exception:
            pass

    def _apply_gains(self, gains, save=False):
        try:
            for k in self._layer_gains:
                if k in gains:
                    self._layer_gains[k] = max(0.0, min(2.0,
                                                        float(gains[k])))
            if self.widget is not None and hasattr(self.widget,
                                                   "set_layer_gains"):
                self.widget.set_layer_gains(self._layer_gains)
            if save:
                self._save_config()
        except Exception:
            pass

    def _apply_audio_device(self, value):
        self._audio_device_pref = str(value or "").strip()
        try:
            if self.capture is not None and hasattr(self.capture,
                                                    "set_device"):
                self.capture.set_device(self._audio_device_pref)
        except Exception:
            pass
        self._save_config()
        self._set_temp_hint(tr("音频输出已切换，正在重连",
                               "Audio output changed, reconnecting"), 2.5)

    def _apply_low_power(self, on):
        self._low_power = bool(on)
        self._low_power_last_tick = 0.0
        try:
            if self.widget is not None and hasattr(self.widget,
                                                   "set_low_power"):
                self.widget.set_low_power(self._low_power)
        except Exception:
            pass
        self._save_config()

    def _apply_output_latency(self, value):
        """Set the global lyric delay (ms, positive = lyrics later) and save."""
        self._output_latency_ms = _clamp_output_latency_ms(value)
        # Force the HUD to pick a lyric line again from the shifted clock.
        self._lyric_idx = -2
        self._save_config()
        try:
            ms = int(round(self._output_latency_ms))
            self._set_temp_hint(
                tr("全局歌词延迟补偿 %+d 毫秒", "Global lyric delay %+d ms")
                % ms, 2.0)
        except Exception:
            pass

    def _apply_lyric_sources(self, ids):
        try:
            import netease
            self._lyric_sources = netease.set_enabled_providers(ids)
        except Exception:
            pass
        self._save_config()

    def _toggle_tuner(self):
        try:
            # Keep the import unconditional: putting it inside the
            # ``self._tuner is None`` branch makes ``tuner`` a local name that
            # is only bound on the first call, so every later call raised
            # UnboundLocalError (silently swallowed below) and the settings
            # window could not be reopened after being closed.
            import tuner
            if self._tuner is None:
                self._tuner = tuner.LayerTuner(
                    self, self._layer_gains,
                    {"audio_device": self._audio_device_pref,
                     "low_power": self._low_power,
                     "output_latency_ms": self._output_latency_ms},
                    self._apply_gains, self._save_config,
                    self._apply_audio_device, self._apply_low_power,
                    self._apply_lyric_sources, on_refresh=self._manual_retry,
                    on_output_latency=self._apply_output_latency,
                    on_check_updates=self._check_for_updates,
                    on_diagnostics=self._diagnostics_payload,
                    on_open_data_dir=self._open_data_dir,
                    on_record_dir=self._apply_record_dir,
                    on_record_resolution=self._apply_record_resolution,
                    on_record_audio=self._apply_record_audio,
                    on_record_toggle=self._toggle_recording,
                    on_record_open_dir=self._open_record_dir,
                    on_record_default_dir=self._reset_record_dir,
                    on_record_state=self._recording_ui_state)
                try:
                    if self._update_result is not None:
                        self._tuner.set_update_result(self._update_result)
                    elif self._update_inflight:
                        self._tuner.set_update_checking()
                except Exception:
                    pass
            if self._tuner.isVisible():
                self._tuner.hide()
            else:
                self._tuner.show()
                self._tuner.raise_()
                self._tuner.activateWindow()
        except Exception:
            pass

    def _cleanup_caches(self):
        def work():
            try:
                import netease
                if hasattr(netease, "prune_cache"):
                    netease.prune_cache()
            except Exception:
                pass
        threading.Thread(target=work, daemon=True,
                         name="cache-prune").start()

    # ---------------- immersive UI (bar + debug meters on demand) ----------
    def _wake_ui(self):
        if self.bar is not None and isinstance(self.bar, QWidget):
            self.bar.setGeometry(0, 0, self.width(), 56)
            self.bar.show()
            self.bar.raise_()
        if self.widget is not None and hasattr(self.widget, "set_ui_hint"):
            self.widget.set_ui_hint(True)
        self._bar_timer.start(2600)

    def _hide_ui(self):
        if self.bar is not None and self.bar.underMouse():
            self._bar_timer.start(2600)
            return
        if self.bar is not None and isinstance(self.bar, QWidget):
            self.bar.hide()
        if self.widget is not None and hasattr(self.widget, "set_ui_hint"):
            self.widget.set_ui_hint(False)

    # ---------------- fullscreen ----------------
    def enter_fullscreen(self):
        if self._is_fullscreen:
            return
        self._hide_ui()
        self._is_fullscreen = True
        if self.bar is not None and hasattr(self.bar, "set_fullscreen"):
            self.bar.set_fullscreen(True)
        self._fs_geometry = (self.x(), self.y(), self.width(), self.height())
        # The desktop work area excludes the taskbar. Let Qt enter the
        # native fullscreen state on the window's current monitor instead.
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        if self.hud is not None:
            self.hud.show()
            QTimer.singleShot(150, self._place_hud)

    def exit_fullscreen(self):
        if not self._is_fullscreen:
            return
        self._is_fullscreen = False
        if self.bar is not None and hasattr(self.bar, "set_fullscreen"):
            self.bar.set_fullscreen(False)
        try:
            self.showNormal()
        except Exception:
            pass
        geo = getattr(self, "_fs_geometry", None)
        if geo:
            self.setGeometry(*geo)
        else:
            self.resize(1280, 720)
        if self.hud is not None:
            self.hud.show()
            QTimer.singleShot(80, self._place_hud)
        self._layout_bar()
        self.raise_()
        self.activateWindow()

    def _toggle_fullscreen(self):
        if self._is_fullscreen:
            self.exit_fullscreen()
        else:
            self.enter_fullscreen()

    def _layout_bar(self):
        if self._is_fullscreen:
            return
        if self.bar is not None and isinstance(self.bar, QWidget):
            try:
                self.bar.setGeometry(0, 0, self.width(), 56)
                self.bar.raise_()
            except Exception:
                pass

    # ---------------- lock (click-through) ----------------
    def _toggle_lock(self, locked):
        was = self.click_through
        self.click_through = bool(locked)
        if self.click_through:
            self._wake_ui()
            self._set_temp_hint(
                tr("已锁定 · 按 Ctrl+Alt+L 或 Esc 解锁",
                   "Locked - press Ctrl+Alt+L or Esc to unlock"), 9.0)
        elif was:
            self._hint_hold_until = 0.0
            try:
                if self.hud is not None:
                    self.hud.set_hint("")
                    self.hud.update()
            except Exception:
                pass
        QTimer.singleShot(0, self._apply_lock_flag)

    def _apply_lock_flag(self):
        try:
            flags = self.windowFlags()
            if self.click_through:
                flags |= Qt.WindowType.WindowTransparentForInput
            else:
                flags &= ~Qt.WindowType.WindowTransparentForInput
            self.setWindowFlags(flags)
            if self._is_fullscreen:
                # Changing input transparency can recreate the window.
                self.showFullScreen()
                if self.hud is not None:
                    self.hud.show()
                    self._place_hud()
            else:
                self.show()
                if self.bar is not None:
                    self.bar.raise_()
            if self.bar is not None and hasattr(self.bar, "set_locked"):
                self.bar.set_locked(self.click_through)
            if not self.click_through:
                self.raise_()
                self.activateWindow()
                self._wake_ui()
            if self._tray is not None:
                self._tray.setToolTip(
                    "Melora · " + tr("已锁定（Ctrl+Alt+L 解锁）",
                                     "Locked (Ctrl+Alt+L to unlock)")
                    if self.click_through
                    else "Melora · " + tr("音乐可视化", "Music Visualizer"))
        except Exception:
            pass

    def _on_palette(self, colors):
        try:
            if self.widget is not None and hasattr(self.widget, "set_palette"):
                self.widget.set_palette(colors)
            if self.bar is not None and hasattr(self.bar, "set_palette_preview"):
                hexes = ["#%02x%02x%02x" % tuple(int(c) for c in col[:3])
                         for col in colors]
                self.bar.set_palette_preview(hexes)
        except Exception:
            pass

    def _on_art(self, data):
        """Create a pre-blurred cover wash for the GL background."""
        try:
            if self.widget is None or not hasattr(self.widget,
                                                 "set_art_background"):
                return
            import io
            from PIL import Image, ImageFilter
            im = Image.open(io.BytesIO(bytes(data))).convert("RGB")
            w, h = im.size
            side = min(w, h)
            im = im.crop(((w - side) // 2, (h - side) // 2,
                          (w - side) // 2 + side, (h - side) // 2 + side))
            im = im.resize((96, 96), Image.Resampling.LANCZOS)
            im = im.filter(ImageFilter.GaussianBlur(8))
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            img = QImage()
            if img.loadFromData(buf.getvalue()):
                self.widget.set_art_background(img)
        except Exception:
            pass

    def _on_cover(self, qimage):
        """Album cover arrived — hand it to the GL vinyl disc."""
        try:
            if self.widget is not None and hasattr(self.widget, "set_cover_image"):
                self.widget.set_cover_image(qimage)
        except Exception:
            pass

    def _apply_cover_bytes(self, data):
        """Use the palette worker so palette + cover always update together."""
        try:
            if not data:
                return False
            if self._palette_worker is not None:
                self._palette_worker._apply(bytes(data))
                self._cover_placeholder = False
                return True
            from PyQt6.QtGui import QImage as _QI
            img = _QI()
            if img.loadFromData(bytes(data)) and not img.isNull():
                self._on_cover(img)
                self._cover_placeholder = False
                return True
        except Exception:
            pass
        return False

    def _make_placeholder_cover(self, title, artist):
        """Artful fallback cover for tracks with no artwork anywhere."""
        img = QImage(512, 512, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor(10, 13, 34))
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        try:
            cols = []
            if self.palette is not None:
                for c in getattr(self.palette, "colors", [])[:4]:
                    cols.append(QColor(int(c[0]), int(c[1]), int(c[2])))
            if not cols:
                cols = [QColor(92, 122, 255), QColor(80, 208, 255),
                        QColor(178, 116, 255), QColor(255, 138, 188)]
            g = QLinearGradient(0, 0, 512, 512)
            g.setColorAt(0.0, QColor(cols[0].red() // 3, cols[0].green() // 3,
                                     cols[0].blue() // 3))
            g.setColorAt(0.5, QColor(16, 18, 46))
            g.setColorAt(1.0, QColor(cols[2 % len(cols)].red() // 3,
                                     cols[2 % len(cols)].green() // 3,
                                     cols[2 % len(cols)].blue() // 3))
            p.fillRect(img.rect(), g)
            for i, c in enumerate(cols):
                rg = QRadialGradient(110 + i * 110, 150 + (i % 2) * 190, 240)
                c2 = QColor(c)
                c2.setAlpha(105)
                rg.setColorAt(0.0, c2)
                c2b = QColor(c)
                c2b.setAlpha(0)
                rg.setColorAt(1.0, c2b)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(rg)
                p.drawEllipse(QRectF(-80 + i * 90, 50 + (i % 2) * 130,
                                     460, 460))
            p.setBrush(Qt.BrushStyle.NoBrush)
            for r, a in ((205, 40), (160, 28), (118, 22)):
                p.setPen(QPen(QColor(220, 232, 255, a), 1.2))
                p.drawEllipse(QRectF(256 - r, 256 - r, r * 2, r * 2))
            ch = (title or "♪").strip()[:1] or "♪"
            f = QFont()
            f.setFamilies(["Microsoft YaHei UI", "Segoe UI"])
            f.setPointSize(150)
            f.setWeight(QFont.Weight.DemiBold)
            p.setFont(f)
            p.setPen(QColor(255, 255, 255, 205))
            p.drawText(img.rect().adjusted(0, -26, 0, -26),
                       Qt.AlignmentFlag.AlignCenter, ch)
            f2 = QFont()
            f2.setFamilies(["Segoe UI", "Microsoft YaHei UI"])
            f2.setPointSize(12)
            f2.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 130)
            p.setFont(f2)
            p.setPen(QColor(225, 233, 255, 160))
            p.drawText(QRectF(0, 438, 512, 30),
                       Qt.AlignmentFlag.AlignCenter, "MELORA")
        finally:
            p.end()
        return img

    def _apply_fallback_cover(self, key, title, artist):
        if key != self._lyric_key:
            return
        try:
            img = self._make_placeholder_cover(title, artist)
            if self.widget is not None and hasattr(self.widget, "set_cover_image"):
                self.widget.set_cover_image(img)
            self._cover_key = key
            self._cover_placeholder = True
        except Exception:
            pass

    # ---------------- now playing / fetching ----------------
    def _set_media_labels(self, title, artist):
        try:
            if self.bar is not None and hasattr(self.bar, "set_nowplaying"):
                self.bar.set_nowplaying(title, artist)
        except Exception:
            pass
        try:
            if self.hud is not None:
                self.hud.set_media(title or "", artist or "")
        except Exception:
            pass
        self._title = (title or "").strip()
        self._artist = (artist or "").strip()
        try:
            if self.widget is not None and hasattr(self.widget, "set_nowplaying"):
                self.widget.set_nowplaying(self._title, self._artist)
        except Exception:
            pass

    def _adopt_resolved_labels(self, resolved):
        """Fill only missing fields from a provider's resolved metadata.

        The player is the source of truth for what is currently playing.
        Lyric providers often shorten collaborative credits ("Jasr / Mking"
        -> "Jasr"); replacing the HUD labels with that made the displayed
        artist disagree with the player and made a different edition's cover
        look plausible.  Keep the player's title and artist; only fill an
        artist the player did not supply.
        """
        try:
            if not resolved:
                return
            t = str(resolved[0] or "").strip() if len(resolved) > 0 else ""
            a = str(resolved[1] or "").strip() if len(resolved) > 1 else ""
            if not self._title and t:
                self._set_media_labels(t, a or self._artist)
            elif not self._artist and a:
                self._set_media_labels(self._title, a)
        except Exception:
            pass

    def _on_media(self, title, artist, duration=0.0, app=""):
        """Called on the GUI thread when the track identity changes."""
        title = (title or "").strip()
        artist = (artist or "").strip()
        if not title:
            return
        key = _song_key(title, artist)
        self._media_key = key
        self._lyric_key = key
        # let the galaxy do its 1–1.5 s gravitational relaxation while the
        # next cover/palette arrives; macro evolution and genesis stay intact
        try:
            if self.widget is not None and hasattr(self.widget,
                                                   "set_track_change"):
                self.widget.set_track_change()
        except Exception:
            pass
        self._lyric_offset = float(self._offsets.get(key, 0.0))
        try:
            d = float(duration or 0.0)
            self._media_duration = d if 20.0 <= d <= 3600.0 else 0.0
        except Exception:
            self._media_duration = 0.0
        self._lyrics = []
        self._lyric_times = []
        self._lyric_words = []
        self._lyric_variants = []
        self._lyric_variant_index = 0
        self._lyric_variant_loading = False
        self._lyric_idx = -2
        self._pos_sec = 0.0
        self._clock_anchored = False
        self._clock_at = None
        self._clock_base = 0.0
        self._clock_running = False
        self._sound_hold_until = 0.0
        self._jump_streak = 0
        self._jump_dir = 0.0
        self._seek_seq = 0
        self._song_changed_at = time.monotonic()
        self._fetch_status = ""
        self._fetch_retries = 0
        self._loading_since = time.monotonic()
        self._cover_key = ""
        self._cover_placeholder = False
        self._smtc_art_key = ""
        try:
            import netease
            self._cover_source = netease.cover_source_for_app(app)
        except Exception:
            self._cover_source = ""
        self._set_media_labels(title, artist)
        if self.hud is not None:
            self.hud.set_lyric("")
            self.hud.set_hint("")
            self.hud.set_progress(0.0)
            self.hud.set_song_progress(0.0)

        # 1) instant, offline-safe cache peek on the GUI thread
        try:
            import netease
            cached = netease.get_cached_song(
                title, artist, duration=self._media_duration or None,
                preferred_source=self._cover_source)
        except Exception:
            cached = {"lines": [], "cover": None, "resolved": None,
                      "status": "missing", "duration": 0.0}
        try:
            cdur = float(cached.get("duration") or 0.0)
            if self._media_duration <= 0.0 and 20.0 <= cdur <= 3600.0:
                self._media_duration = cdur
        except Exception:
            pass
        if cached.get("resolved"):
            self._adopt_resolved_labels(cached["resolved"])
        if cached.get("lines"):
            self._install_lyrics(key, cached["lines"], cached.get("resolved"))
        if cached.get("cover"):
                if self._apply_cover_bytes(cached["cover"]):
                    self._cover_key = key
        cached_instrumental = cached.get("status") == "instrumental"
        need_lines = not bool(self._lyrics) and not cached_instrumental
        need_cover = self._cover_key != key
        if need_cover:
            # Never leave the sleeve blank while the network race runs.  A
            # real thumbnail/cover replaces this generated sleeve as soon as
            # any source answers; pressing R can retry a failed lookup.
            self._apply_fallback_cover(key, title, artist)
        if need_lines or need_cover:
            self._start_fetch(key, title, artist, self._media_duration)
        if not need_lines:
            self._fetch_status = "instrumental" if cached_instrumental else "ok"
            self._update_hud_hint(True)

    def _start_fetch(self, key, title, artist, duration=0.0):
        if key in self._fetch_inflight:
            return
        self._fetch_inflight.add(key)
        cover_source = self._cover_source

        def _work_lyrics():
            lines = []
            status = "error"
            resolved = None
            try:
                import netease
                lines = netease.get_lyrics_for(
                    title, artist, duration=duration) or []
                status = netease.last_status()
                resolved = netease.last_hit()
            except Exception:
                pass
            try:
                self._fetch_bridge.sig_lyrics.emit(
                    key, lines, status, resolved)
            except Exception:
                pass

        def _work_cover():
            data = None
            try:
                import netease
                data = netease.get_cover_bytes(
                    title, artist, duration=duration,
                    preferred_source=cover_source)
            except Exception:
                data = None
            try:
                self._fetch_bridge.sig_cover.emit(key, data, cover_source)
            except Exception:
                pass

        # Cover and lyrics are independent network jobs.  Keeping them in
        # one worker made the cover wait behind slow lyric providers, which
        # showed up as a 5-10 second delay on a track change.
        threading.Thread(target=_work_cover, daemon=True,
                         name="cover-fetch").start()
        threading.Thread(target=_work_lyrics, daemon=True,
                         name="lyric-fetch").start()

    def _install_lyrics(self, key, lines, resolved=None):
        if key != self._lyric_key:
            return
        clean = []
        for item in lines or []:
            try:
                t, text = float(item[0]), str(item[1]).strip()
            except Exception:
                continue
            words = None
            if len(item) > 2 and item[2]:
                words = []
                for w in item[2]:
                    try:
                        words.append((float(w[0]), float(w[1]),
                                      str(w[2]))
                                     )
                    except Exception:
                        continue
                if not words:
                    words = None
            if text:
                clean.append((t, text, words))
        clean.sort(key=lambda x: x[0])
        self._lyrics = [(t, text) for t, text, _w in clean]
        self._lyric_words = [w for _t, _text, w in clean]
        self._lyric_times = [t for t, _ in self._lyrics]
        self._lyric_idx = -2
        # Network lyric lookups can finish several seconds into the song.
        # Force the next tick to re-anchor the clock to the freshest player
        # position instead of letting an old/pre-fetch clock phase drift.
        self._clock_anchored = False
        if resolved:
            self._adopt_resolved_labels(resolved)

    def _on_fetch_lyrics(self, key, lines, status, resolved):
        try:
            self._fetch_inflight.discard(key)
        except Exception:
            pass
        if key != self._lyric_key:
            return
        self._fetch_status = status
        try:
            if self._media_duration <= 0.0:
                import netease
                kt, _, ka = key.partition("|")
                cd = netease.get_cached_song(kt, ka).get("duration") or 0.0
                if 20.0 <= float(cd) <= 3600.0:
                    self._media_duration = float(cd)
        except Exception:
            pass
        if lines:
            self._install_lyrics(key, lines, resolved)
            self._update_hud_hint(False)
        else:
            # bounded auto-retry for transient errors only; "not_found" is a
            # definitive answer from both lyric sources
            if status in ("rate_limited", "error") and self._fetch_retries < 3:
                if status == "rate_limited":
                    delay = (10.0, 22.0, 38.0)[self._fetch_retries]
                else:
                    delay = (2.0, 5.0, 10.0)[self._fetch_retries]
                self._fetch_retries += 1
                title, artist = self._title, self._artist
                QTimer.singleShot(
                    int(delay * 1000),
                    lambda k=key, t=title, a=artist: self._retry_fetch(k, t, a))
            self._update_hud_hint(False)

    def _on_lyric_variants(self, key, candidates):
        if key != self._lyric_key:
            return
        self._lyric_variant_loading = False
        self._lyric_variants = list(candidates or [])
        if not self._lyric_variants:
            self._set_temp_hint(tr("没有找到其他歌词版本",
                                   "No other lyric versions found"), 2.5)
            return
        self._lyric_variant_index = 0
        self._set_temp_hint(
            tr(f"找到 {len(self._lyric_variants)} 个歌词版本，"
               "按 Ctrl+Alt+Y 切换",
               f"{len(self._lyric_variants)} lyric versions found - "
               "press Ctrl+Alt+Y to cycle"), 3.5)

    def _cycle_lyric_variant(self):
        if not self._media_key:
            return
        if not self._lyric_variants:
            if self._lyric_variant_loading:
                return
            self._lyric_variant_loading = True
            self._set_temp_hint(tr("正在加载候选歌词版本…",
                                   "Loading lyric versions..."), 2.5)
            key = self._lyric_key
            title, artist = self._title, self._artist
            dur = self._media_duration or None

            def work():
                try:
                    import netease
                    cands = netease.get_lyrics_candidates(
                        title, artist, dur)
                except Exception:
                    cands = []
                try:
                    self._fetch_bridge.sig_variants.emit(key, cands)
                except Exception:
                    pass

            threading.Thread(target=work, daemon=True,
                             name="lyric-variants").start()
            return
        self._lyric_variant_index = (
            self._lyric_variant_index + 1) % len(self._lyric_variants)
        cand = self._lyric_variants[self._lyric_variant_index]
        lines = cand.get("lines") or []
        if lines:
            self._install_lyrics(self._lyric_key, lines,
                                 cand.get("resolved"))
            self._fetch_status = "ok"
            self._update_hud_hint(False)
            label = cand.get("label") or tr("候选", "Candidate")
            self._set_temp_hint(
                tr(f"歌词版本 {self._lyric_variant_index + 1}/"
                   f"{len(self._lyric_variants)} · {label} · "
                   f"偏移 {self._lyric_offset:+.2f}s",
                   f"Lyrics {self._lyric_variant_index + 1}/"
                   f"{len(self._lyric_variants)} · {label} · "
                   f"offset {self._lyric_offset:+.2f}s"), 5.0)

    def _retry_fetch(self, key, title, artist):
        if key != self._lyric_key or self._lyrics:
            return
        if key in self._fetch_inflight:
            return
        self._start_fetch(key, title, artist, self._media_duration)

    def _on_fetch_cover(self, key, data, source=""):
        if key != self._lyric_key:
            return
        if str(source or "") != self._cover_source:
            return
        if self._smtc_art_key == key:
            # The player's own thumbnail is authoritative; never replace it
            # with a web-search cover that may belong to another edition.
            return
        if data:
            if self._apply_cover_bytes(data):
                self._cover_key = key
        else:
            # no art from either web source: keep the SMTC thumbnail if we
            # already have it, otherwise draw a designed fallback sleeve
            if self._smtc_art_key != key and self._cover_key != key:
                self._apply_fallback_cover(key, self._title, self._artist)

    def _apply_smtc_art(self, key, data):
        if key != self._lyric_key or not data:
            return
        if self._smtc_art_key == key:
            return
        if self._apply_cover_bytes(data):
            self._smtc_art_key = key
            self._cover_key = key

    # ---------------- audio tick ----------------
    def _read_capture(self):
        spec = None
        level = 0.0
        bass = mid = treble = energy = vocal = 0.0
        width = envelope = 0.0
        brightness = 0.4
        bass_slow = 0.0
        low_transient = high_transient = 0.0
        mid_transient = 0.0
        if self.capture is not None:
            try:
                s = getattr(self.capture, "spectrum", None)
                if callable(s):
                    s = s()
                if s is not None:
                    spec = s
            except Exception:
                spec = None
            for name in ("level", "bass", "mid", "treble", "energy", "vocal",
                         "width", "envelope", "brightness", "bass_slow",
                         "low_transient", "high_transient", "mid_transient"):
                try:
                    lv = getattr(self.capture, name, 0.0)
                    if callable(lv):
                        lv = lv()
                    val = float(lv)
                except Exception:
                    val = 0.0
                if name == "level":
                    level = val
                elif name == "bass":
                    bass = val
                elif name == "mid":
                    mid = val
                elif name == "treble":
                    treble = val
                elif name == "energy":
                    energy = val
                elif name == "vocal":
                    vocal = val
                elif name == "width":
                    width = val
                elif name == "envelope":
                    envelope = val
                elif name == "brightness":
                    brightness = val
                elif name == "bass_slow":
                    bass_slow = val
                elif name == "low_transient":
                    low_transient = val
                elif name == "high_transient":
                    high_transient = val
                elif name == "mid_transient":
                    mid_transient = val
        return (spec, level, bass, mid, treble, energy, vocal, width,
                envelope, brightness, bass_slow, low_transient,
                high_transient, mid_transient)

    def _lyric_display_pos(self):
        """Position used to choose and fill lyric lines.

        Per-song calibration (``_lyric_offset``) is layered on the engine
        clock, then the global output-latency compensation is subtracted.
        Positive latency therefore shows lyrics later, matching audio that
        reaches the speakers after the player reports it.
        """
        return (self._pos_sec + self._lyric_offset
                - float(self._output_latency_ms) / 1000.0)

    def _advance_lyric_clock(self, st, now, dt, sounding):
        """Advance the lyric clock from one player snapshot.

        Kept separate from the audio/render tick so these timing rules can be
        exercised deterministically by tests.  Between samples the clock is
        monotonic; fresh authoritative positions re-anchor it, and samples
        older than two seconds are ignored until the next poll.
        """
        self._media_playing = bool(st.get("playing"))
        try:
            pos_raw = float(st.get("pos") or 0.0)
            pos_age = max(0.0, float(st.get("pos_age") or 0.0))
            sampled_at = float(st.get("sampled_at") or 0.0)
        except Exception:
            pos_raw, pos_age, sampled_at = 0.0, 0.0, 0.0
        if sounding:
            self._sound_hold_until = now + 2.0
        source = str(st.get("source") or "")
        trusted_clock = source in ("smtc", "local") and sampled_at > 0
        if trusted_clock:
            # An authoritative timeline/state is present: other apps making
            # sound must not advance the lyric clock while music is paused.
            playing = self._media_playing
        else:
            # Window-title fallback has no playback flag.  Bridge short quiet
            # gaps so soft interludes do not freeze the lyric clock.
            playing = sounding or now < self._sound_hold_until

        sample_age = max(0.0, now - sampled_at) if sampled_at > 0 else 0.0
        stale = pos_age > 20.0
        sample_fresh = sampled_at > 0 and sample_age <= 2.0
        # Some players (notably KuGou) expose a playing SMTC session and
        # artwork but leave its timeline at 0:00/0:00.  Treating that as a
        # live position pins the lyric clock to 0 and repeatedly selects the
        # first line.  Only anchor to a timeline marked usable.
        timeline_ok = bool(st.get("timeline_ok"))
        try:
            seek_seq = int(st.get("seek_seq") or 0)
        except Exception:
            seek_seq = 0
        explicit_seek = (trusted_clock and timeline_ok and seek_seq > 0
                         and seek_seq != self._seek_seq)
        position_live = (playing and trusted_clock
                         and bool(self._media_playing)
                         and sample_fresh and not stale and timeline_ok)
        # Extrapolate the sample's full age within the freshness window.
        # Capping it at 1.5 s while still accepting 2 s old samples made the
        # live target lag by up to half a second when a player API poll was
        # slow, which is exactly when a late lyric fetch needs to re-anchor.
        live = pos_raw + pos_age + sample_age

        if self._media_key:
            if playing:
                # Position is anchored to monotonic wall time, not summed
                # frame dt.  A slow paint frame can never make lyrics run
                # slow or stretch an instrumental interlude.
                if not self._clock_running or self._clock_at is None:
                    self._clock_base = self._pos_sec
                    self._clock_at = now
                    self._clock_running = True
                self._pos_sec = self._clock_base + (now - self._clock_at)
                if position_live:
                    if not self._clock_anchored or not self._was_playing:
                        # App started mid-song, the clock source just became
                        # available, playback just resumed, or new lyrics
                        # arrived after the fetch delay: snap to the freshest
                        # absolute position instead of slewing from an old
                        # paused/pre-fetch anchor.
                        self._pos_sec = live
                        self._clock_base = live
                        self._clock_at = now
                        self._clock_anchored = True
                        self._jump_streak = 0
                        self._jump_dir = 0.0
                    elif explicit_seek:
                        # The local probe saw a position step that normal
                        # playback cannot explain (seek bar drag/jump).  The
                        # sample is already fresh, so re-anchor immediately
                        # instead of waiting for two polls.
                        self._pos_sec = live
                        self._clock_base = live
                        self._clock_at = now
                        self._jump_streak = 0
                        self._jump_dir = 0.0
                    else:
                        diff = live - self._pos_sec
                        if abs(diff) > 0.85:
                            # possible user seek: require two consistent polls
                            sign = 1.0 if diff > 0 else -1.0
                            self._jump_streak += 1
                            self._jump_dir = sign
                            if self._jump_streak >= 2 or abs(diff) > 2.5:
                                self._pos_sec = live
                                self._clock_base = live
                                self._clock_at = now
                                self._jump_streak = 0
                                self._jump_dir = 0.0
                        else:
                            # Sub-second phase error: nudge the anchor, but
                            # ignore tiny sampling jitter.  The gain is per
                            # second (not per tick), so 30 and 60 fps converge
                            # at the same wall-clock rate.  Previously a 0.5 s
                            # lag took several seconds to disappear.
                            if abs(diff) > 0.05:
                                self._clock_base += diff * min(0.25,
                                                               dt * 3.0)
                                self._pos_sec = (self._clock_base
                                                 + (now - self._clock_at))
                            self._jump_streak = 0
                            self._jump_dir = 0.0
                else:
                    self._jump_streak = 0
            else:
                # paused: freeze at the exact position and stop the anchor
                if self._clock_running:
                    self._pos_sec = (self._clock_base
                                     + max(0.0, now - self._clock_at))
                    self._clock_base = self._pos_sec
                    self._clock_at = now
                    self._clock_running = False
                # Keep the displayed lyric line at the player's reported
                # position while paused.  For SMTC this is the frozen
                # position; for local providers it is a fresh absolute
                # sample.  Do not extrapolate while paused.
                if (trusted_clock and timeline_ok and sampled_at > 0
                        and sample_fresh and not stale):
                    self._pos_sec = pos_raw
                    self._clock_base = pos_raw
                    self._clock_at = now
        if trusted_clock and timeline_ok and seek_seq > 0:
            # Remember paused seeks too, so resuming does not replay the
            # same explicit-seek event as a second jump.
            self._seek_seq = seek_seq
        self._was_playing = playing
        return playing

    def _tick(self):
        now = time.monotonic()
        if self._low_power:
            # The 16 ms timer stays on so a frame that renders slightly longer
            # than a frame period can start again immediately.  Frame pacing
            # is gated by wall time instead of by a 33 ms timer, which added
            # an idle gap after every paint and dropped 29 fps to about 21.
            if now - self._low_power_last_tick < 0.030:
                return
            self._low_power_last_tick = now
        if self._last_tick is None:
            self._last_tick = now
        dt = min(0.1, max(0.0, now - self._last_tick))
        self._last_tick = now
        self._t += dt
        self._tick_count = getattr(self, "_tick_count", 0) + 1

        (spec, level, bass, mid, treble, energy, vocal, width,
         envelope, brightness, bass_slow, low_transient,
         high_transient, mid_transient) = self._read_capture()
        intensity = 0.35
        try:
            if self.capture is not None:
                iv = getattr(self.capture, "intensity", 0.35)
                if callable(iv):
                    iv = iv()
                intensity = float(iv)
        except Exception:
            intensity = 0.35

        # beat: low-end rising edge + the spectrum capture's onset detector;
        # decay is time-based, so it feels the same at any frame rate
        try:
            beat_sensor = 0.0
            if self.capture is not None:
                b = getattr(self.capture, "low_transient", None)
                if b is None:
                    b = getattr(self.capture, "beat", 0.0)
                if callable(b):
                    b = b()
                beat_sensor = float(b)
            if beat_sensor < 0.12:
                beat_sensor = 0.0
            delta = max(0.0, bass - self._prev_level)
            # ignore small level flutter on sustained notes; only clear
            # attacks / the spectral-flux detector may launch a pulse
            onset = max(max(0.0, delta - 0.025) * 4.0, beat_sensor)
            onset = max(0.0, min(1.0, onset))
            self._beat = max(self._beat * math.exp(-dt * 6.2), onset)
            self._prev_level = bass
        except Exception:
            self._beat = 0.0

        bands = _to_bands(spec, 64)
        self._channel_values = {
            "kick": float(self._beat),
            "bass": float(bass_slow),
            "vocal": float(vocal),
            "high": float(high_transient),
            "pluck": float(mid_transient),
            "width": float(width),
            "centroid": float(brightness),
        }

        # ---- one SMTC snapshot per frame: media identity + playback clock ----
        st = {}
        try:
            import smtc_state
            st = smtc_state.get_state() or {}
        except Exception:
            st = {}

        title = (st.get("title") or "").strip()
        artist = (st.get("artist") or "").strip()
        try:
            dur = float(st.get("duration") or 0.0)
            self._media_duration = dur if 20.0 <= dur <= 3600.0 else 0.0
        except Exception:
            self._media_duration = 0.0
        if title:
            key = _song_key(title, artist)
            app = st.get("app") or ""
            try:
                import netease
                cover_source = netease.cover_source_for_app(app)
            except Exception:
                cover_source = ""
            if key != self._media_key:
                self._on_media(title, artist, self._media_duration, app=app)
            elif cover_source != self._cover_source:
                # Same song, different player: its catalogue/artwork may
                # differ. Drop the previous player's cover and re-fetch from
                # the newly active player's catalogue.
                self._cover_source = cover_source
                self._cover_key = ""
                self._smtc_art_key = ""
                self._apply_fallback_cover(
                    key, self._title or title, self._artist or artist)
                self._start_fetch(
                    key, self._title or title, self._artist or artist,
                    self._media_duration)
            # the thumbnail may arrive one poll after the title
            ak = st.get("art_key") or ""
            if ak and ak == self._lyric_key and st.get("art"):
                self._apply_smtc_art(ak, st.get("art"))
        sounding = level > 0.006 or bass > 0.010
        playing = self._advance_lyric_clock(st, now, dt, sounding)

        if self.hud is not None:
            try:
                self.hud.set_audio_env(treble, vocal)
                dur = self._media_duration
                if dur <= 0 and self._lyrics:
                    dur = max(60.0, self._lyrics[-1][0] + 20.0)
                frac = (max(0.0, min(1.0, self._pos_sec / dur))
                        if dur > 0 else 0.0)
                self.hud.set_song_progress(frac)
            except Exception:
                pass

        # ---- lyric timeline ----
        if self._lyrics:
            pos = self._lyric_display_pos()
            idx = bisect.bisect_right(self._lyric_times, pos) - 1
            if idx != self._lyric_idx:
                self._lyric_idx = idx
                if self.hud is not None:
                    if idx < 0:
                        self.hud.set_lyric("", "", self._lyrics[0][1],
                                           start=0.0, end=self._lyrics[0][0])
                    else:
                        prev = self._lyrics[idx - 1][1] if idx > 0 else ""
                        nxt = (self._lyrics[idx + 1][1]
                               if idx + 1 < len(self._lyrics) else "")
                        start = self._lyrics[idx][0]
                        est = _estimate_line_seconds(self._lyrics[idx][1])
                        if idx + 1 < len(self._lyrics):
                            nxt_t = self._lyrics[idx + 1][0]
                            gap = nxt_t - start
                            # An instrumental interlude should not stretch the
                            # karaoke fill of this line: finish by its natural
                            # sung length, then hold the completed line.
                            end = (start + est
                                   if gap > max(4.8, est * 1.45) else nxt_t)
                        else:
                            end = start + est
                        words = (self._lyric_words[idx]
                                 if idx < len(self._lyric_words) else None)
                        self.hud.set_lyric(self._lyrics[idx][1], prev, nxt,
                                           start=start, end=end, words=words)
            if self.hud is not None:
                self.hud.set_progress(pos)
                self.hud.update()
        elif self.hud is not None:
            self.hud.update()

        self._update_hud_hint(playing and bool(self._lyrics))

        if self.renderer is not None:
            try:
                upd = getattr(self.renderer, "update", None)
                if callable(upd):
                    upd(dt, bands, level)
            except Exception:
                pass

        w = self.widget
        if w is not None:
            try:
                sa = getattr(w, "set_audio", None)
                if callable(sa):
                    sa(bands, self._beat, bass=bass, mid=mid, treble=treble,
                       energy=energy, intensity=intensity, vocal=vocal,
                       width=width, envelope=envelope, brightness=brightness,
                       low=bass_slow, high=high_transient,
                       pluck=mid_transient)
            except Exception:
                pass
            try:
                sp = getattr(w, "set_playing", None)
                if callable(sp):
                    sp(playing)
            except Exception:
                pass
            try:
                tk = getattr(w, "_tick", None)
                if callable(tk):
                    tk()
                else:
                    w.update()
            except Exception:
                try:
                    w.update()
                except Exception:
                    pass

    def _update_hud_hint(self, has_lyrics):
        if self.hud is None:
            return
        if time.monotonic() < self._hint_hold_until:
            return
        note = ""
        if self._lyrics:
            if not self._clock_anchored and self._was_playing:
                note = tr("按 L 以当前句对齐歌词  ·  +/- 微调",
                          "Press L to sync lyrics to the current line"
                          "  ·  +/- fine-tune")
            elif (self._cover_placeholder
                  and time.monotonic() - self._loading_since > 16.0):
                note = tr("封面未找到，按 R 重新获取歌词与封面",
                          "No cover found - press R to fetch again")
        else:
            status = self._fetch_status
            if self._media_key:
                if status == "instrumental":
                    note = tr("纯音乐 · 请欣赏", "Instrumental")
                elif status == "not_found":
                    note = tr("未找到同步歌词，保留封面与可视化",
                              "No synced lyrics found")
                elif status == "rate_limited":
                    if self._fetch_retries < 3:
                        note = tr("歌词服务繁忙，正在自动重试…",
                                  "Lyric service busy, retrying...")
                    else:
                        note = tr("歌词服务繁忙，按 R 重新获取",
                                  "Lyric service busy - press R to retry")
                elif status == "error":
                    if self._fetch_retries < 3:
                        note = tr("正在连接歌词服务…",
                                  "Connecting to lyric service...")
                    else:
                        note = tr("歌词获取失败，按 R 重新获取",
                                  "Lyric fetch failed - press R to retry")
                elif time.monotonic() - self._loading_since > 1.2:
                    note = tr("正在匹配同步歌词…",
                              "Matching synced lyrics...")
        self.hud.set_hint(note)
        self.hud.update()

    # ---------------- events ----------------
    def _place_hud(self):
        """Anchor the lyric overlay at the bottom-left of the app window."""
        if self.hud is None:
            return
        hh = min(self.hud.HEIGHT, max(150, self.height() - 30))
        ww = min(1180, max(420, self.width() - 96))
        self.hud.setGeometry(self.x() + 48,
                             self.y() + max(0, self.height() - hh - 8),
                             ww, hh)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_hud()
        self._layout_bar()

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._place_hud)

    def moveEvent(self, event):
        super().moveEvent(event)
        self._place_hud()

    def mousePressEvent(self, event):
        try:
            if event.button() == Qt.MouseButton.LeftButton:
                self._drag = (event.globalPosition().toPoint()
                              - self.frameGeometry().topLeft())
        except Exception:
            pass

    def mouseMoveEvent(self, event):
        try:
            self._wake_ui()
            if (event.buttons() & Qt.MouseButton.LeftButton
                    and self._drag is not None and not self._is_fullscreen):
                self.move(event.globalPosition().toPoint() - self._drag)
        except Exception:
            pass

    def mouseReleaseEvent(self, event):
        self._drag = None

    def keyPressEvent(self, event):
        try:
            self._wake_ui()
            k = event.key()
            mods = event.modifiers()
            ctrl_alt = bool(
                mods & (Qt.KeyboardModifier.ControlModifier
                        | Qt.KeyboardModifier.AltModifier
                        | Qt.KeyboardModifier.MetaModifier))
            keypad = bool(mods & Qt.KeyboardModifier.KeypadModifier)
            if not event.isAutoRepeat():
                # Media keys only while Melora has focus; the global variants
                # require Ctrl+Alt so typing a space elsewhere is never taken.
                if k == Qt.Key.Key_Space and not ctrl_alt:
                    self._media_action("toggle")
                    return
                if keypad and k in (Qt.Key.Key_4, Qt.Key.Key_Left):
                    self._media_action("prev")
                    return
                if keypad and k in (Qt.Key.Key_6, Qt.Key.Key_Right):
                    self._media_action("next")
                    return
            if k == Qt.Key.Key_Escape:
                if self.click_through:
                    self._toggle_lock(False)
                elif self._is_fullscreen:
                    self.exit_fullscreen()
                else:
                    self.close()
            elif k in (Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3):
                idx = int(event.text() or "1") - 1
                if self.widget is not None and hasattr(self.widget, "_preset"):
                    self.widget._preset = max(0, min(2, idx))
            elif k in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
                self._nudge_offset(+0.25)
            elif k == Qt.Key.Key_Minus:
                self._nudge_offset(-0.25)
            elif k == Qt.Key.Key_L:
                self._tap_sync()
            elif k == Qt.Key.Key_R and not ctrl_alt:
                self._manual_retry()
            elif k == Qt.Key.Key_Y:
                self._cycle_lyric_variant()
            elif k == Qt.Key.Key_0:
                self._lyric_offset = 0.0
                self._save_offset()
                self._lyric_idx = -2
                self._set_temp_hint(tr("已重置本曲歌词偏移",
                                       "Lyric offset reset"), 2.5)
        except Exception:
            pass

    def _save_offset(self):
        try:
            key = self._lyric_key
            if not key:
                return
            val = round(float(self._lyric_offset), 3)
            if abs(val) < 0.001:
                self._offsets.pop(key, None)
            else:
                self._offsets[key] = val
            tmp = self._offset_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._offsets, f, ensure_ascii=False,
                          separators=(",", ":"))
            os.replace(tmp, self._offset_path)
        except Exception:
            pass

    def _tap_sync(self):
        """Press L when the highlighted line starts: shift the lyric clock."""
        if not (self._lyrics and 0 <= self._lyric_idx < len(self._lyrics)):
            return
        ts = self._lyrics[self._lyric_idx][0]
        # Re-anchor the effective lyric position to the start of this line.
        # Assigning (rather than adding to the previous offset) keeps repeated
        # taps from drifting further ahead.  The global output delay is part
        # of the effective position, so cancel it here as well.
        self._lyric_offset = (ts - self._pos_sec
                              + float(self._output_latency_ms) / 1000.0)
        self._lyric_offset = max(-600.0, min(600.0, self._lyric_offset))
        self._clock_anchored = True
        self._save_offset()
        # force the HUD to re-evaluate immediately
        self._lyric_idx = -2
        if self.bar is not None and hasattr(self.bar, "set_status"):
            self.bar.set_status(device="lyric synced (offset %+.1fs)"
                                % self._lyric_offset)

    def _nudge_offset(self, delta):
        self._lyric_offset = max(-30.0, min(30.0,
                                            self._lyric_offset + delta))
        self._save_offset()
        self._lyric_idx = -2
        if self.bar is not None and hasattr(self.bar, "set_status"):
            self.bar.set_status(device="lyric offset %+.2fs"
                                % self._lyric_offset)
        if self.hud is not None:
            self.hud.set_hint(tr("歌词偏移 %+.2f 秒",
                                 "Lyric offset %+.2f s")
                              % self._lyric_offset)
            self.hud.update()
        self._hint_hold_until = time.monotonic() + 1.6

    def _manual_retry(self):
        """One-key/one-click: forget failure caches and re-fetch BOTH jobs."""
        if not self._lyric_key or not self._media_key:
            self._set_temp_hint(tr("先播放一首歌，再按 R 重新获取",
                                   "Start a track, then press R to fetch"),
                                2.5)
            return False
        if self._lyric_key in self._fetch_inflight:
            self._set_temp_hint(tr("正在获取当前歌词与封面，请稍候…",
                                   "Lyrics and cover are already loading..."),
                                2.5)
            return False
        orig_title, _, orig_artist = self._media_key.partition("|")
        try:
            import netease
            netease.forget_song(orig_title or self._title,
                                orig_artist or self._artist)
        except Exception:
            pass
        self._fetch_retries = 0
        self._fetch_status = ""
        self._loading_since = time.monotonic()
        self._start_fetch(self._lyric_key, orig_title or self._title,
                          orig_artist or self._artist,
                          self._media_duration)
        self._update_hud_hint(False)
        self._set_temp_hint(tr("正在重新获取歌词与封面…",
                               "Fetching lyrics and cover again..."), 2.5)
        return True

    def closeEvent(self, event):
        # Finish an active recording before tearing down the audio/capture
        # threads.  The window closes itself again from the stop callback.
        try:
            if self._rec_state in ("starting", "recording", "stopping"):
                self._close_after_record = True
                if self._rec_state == "recording":
                    self._stop_recording()
                event.ignore()
                return
        except Exception:
            pass
        try:
            if getattr(self, "_rescue_timer", None) is not None:
                self._rescue_timer.stop()
            if getattr(self, "_bg_timer", None) is not None:
                self._bg_timer.stop()
            if getattr(self, "_update_timer", None) is not None:
                self._update_timer.stop()
            if getattr(self, "_rec_watch_timer", None) is not None:
                self._rec_watch_timer.stop()
        except Exception:
            pass
        try:
            if self._rec_indicator is not None:
                self._rec_indicator.hide_indicator()
        except Exception:
            pass
        try:
            if getattr(self, "_tray", None) is not None:
                self._tray.hide()
        except Exception:
            pass
        try:
            if self.capture is not None and hasattr(self.capture, "stop"):
                self.capture.stop()
        except Exception:
            pass
        try:
            if self.hud is not None:
                self.hud.close()
        except Exception:
            pass
        try:
            if self._tuner is not None:
                self._tuner.close()
        except Exception:
            pass
        super().closeEvent(event)
        try:
            QTimer.singleShot(0, QApplication.instance().quit)
        except Exception:
            pass


def _to_bands(spec, n=24):
    """Normalize any spectrum source into a finite float list of length n."""
    if spec is None:
        return [0.0] * n
    try:
        import numpy as np
        arr = np.asarray(spec, dtype=np.float32).reshape(-1)
    except Exception:
        try:
            arr = [float(x) for x in spec]
        except Exception:
            return [0.0] * n
        if not arr:
            return [0.0] * n
        out = []
        m = len(arr)
        for i in range(n):
            out.append(max(0.0, min(1.0, float(arr[int(i * m / n)]))))
        return out

    arr = arr.astype(float)
    m = arr.size
    if m == 0:
        return [0.0] * n
    out = []
    for i in range(n):
        a = int(i * m / n)
        b = max(a + 1, int((i + 1) * m / n))
        chunk = arr[a:b]
        v = float(chunk.mean()) if chunk.size else 0.0
        if not math.isfinite(v):
            v = 0.0
        out.append(max(0.0, min(1.0, v)))
    return out


class LyricHud(QWidget):
    """Translucent bottom-left lyric plate. A top-level overlay (not a child
    of the GL widget) so it never causes GL surface composition issues."""

    FONT_UI = ("Microsoft YaHei UI", "Yu Gothic UI", "Segoe UI")
    HEIGHT = 250

    def __init__(self, owner):
        super().__init__(
            owner,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._owner = owner
        self._title = ""
        self._artist = ""
        self._hint = ""
        self._lyric = self._prev = self._next = ""
        self._change_t = time.monotonic()
        self._line_start = 0.0
        self._line_end = 0.0
        self._words = None
        self._line_progress = 0.0
        self._pos = 0.0
        self._song_progress = 0.0
        self._treble = 0.0
        self._vocal = 0.0
        self._treble_s = 0.0
        self._vocal_s = 0.0
        self._last_paint_t = time.monotonic()
        self._k_cur = None
        self.resize(1100, self.HEIGHT)

    def set_media(self, title, artist):
        self._title = (title or "").strip()
        self._artist = (artist or "").strip()
        self.update()

    def set_lyric(self, text, prev="", nxt="", start=None, end=None,
                  words=None):
        cur = (text or "").strip()
        if cur != self._lyric:
            self._change_t = time.monotonic()
        self._lyric = cur
        self._prev = (prev or "").strip()
        self._next = (nxt or "").strip()
        self._line_start = float(start if start is not None else 0.0)
        self._line_end = float(end if end is not None else 0.0)
        self._words = None
        if words:
            parsed = []
            for w in words:
                try:
                    parsed.append((float(w[0]), float(w[1]), str(w[2])))
                except Exception:
                    continue
            self._words = parsed or None
        self._line_progress = 0.0
        self.update()

    def set_progress(self, pos):
        """Absolute lyric-clock position (seconds)."""
        self._pos = float(pos or 0.0)
        span = self._line_end - self._line_start
        if self._lyric and self._words:
            total = 0.0
            done = 0.0
            for ws, wd, wt in self._words:
                inner = wt.strip()
                if not inner:
                    continue
                n = max(1, len(inner))
                total += n
                if self._pos >= ws + wd:
                    done += n
                elif self._pos > ws:
                    frac = (self._pos - ws) / max(0.02, wd)
                    done += n * max(0.0, min(1.0, frac))
            self._line_progress = (max(0.0, min(1.0, done / total))
                                   if total > 0 else 0.0)
        elif self._lyric and span > 0.05:
            k = (self._pos - self._line_start) / span
            self._line_progress = max(0.0, min(1.0, k))
        else:
            self._line_progress = 0.0

    def set_song_progress(self, frac):
        self._song_progress = max(0.0, min(1.0, float(frac or 0.0)))

    def set_audio_env(self, treble, vocal):
        try:
            self._treble = max(0.0, min(1.0, float(treble or 0.0)))
            self._vocal = max(0.0, min(1.0, float(vocal or 0.0)))
        except Exception:
            self._treble = 0.0
            self._vocal = 0.0

    def set_hint(self, msg):
        msg = (msg or "").strip()
        if self._hint != msg:
            self._hint = msg
            self.update()

    def _font(self, pt, weight, spacing=0.0):
        f = QFont()
        f.setFamilies(list(self.FONT_UI))
        f.setPointSizeF(pt)
        f.setWeight(weight)
        if spacing:
            f.setLetterSpacing(QFont.SpacingType.PercentageSpacing,
                               100.0 + spacing)
        return f

    def _fit_font(self, p, text, max_w, pt, weight, min_pt=12, spacing=0.0):
        while pt > min_pt:
            f = self._font(pt, weight, spacing)
            p.setFont(f)
            if p.fontMetrics().horizontalAdvance(text) <= max_w:
                return f, text
            pt -= 0.5
        f = self._font(min_pt, weight, spacing)
        p.setFont(f)
        elided = p.fontMetrics().elidedText(
            text, Qt.TextElideMode.ElideRight, max_w)
        return f, elided

    def _accent(self, alpha=255):
        c = QColor(255, 160, 196)
        try:
            cols = getattr(self._owner.palette, "colors", None) or []
            if cols:
                # prefer the warm accent member of the triad; it reads
                # beautifully against the cool particle field
                best = max(cols, key=lambda x: (x[0] - 0.32 * x[1]
                                                - 0.16 * x[2]
                                                + 0.18 * (max(x[:3])
                                                          - min(x[:3]))))
                r, g, b = [int(v) for v in best[:3]]
                # lift for readability on the dark plate
                m = max(r, g, b, 1)
                if m < 150:
                    k = 150.0 / m
                    r, g, b = [min(255, int(v * k)) for v in (r, g, b)]
                c = QColor(r, g, b)
        except Exception:
            pass
        c.setAlpha(alpha)
        return c

    def _karaoke_colors(self, dt=0.016):
        """Two shades of the album's dominant hue (monochrome gradient)."""
        h, s, v = 0.06, 0.62, 0.96
        try:
            cols = getattr(self._owner.palette, "colors", None) or []
            if cols:
                # palette.py order: [deep, MAIN/outer, inner, warm accent]
                base = cols[1] if len(cols) > 1 else cols[0]
                r, g, b = [float(x) / 255.0 for x in base[:3]]
                h, s, v = colorsys.rgb_to_hsv(r, g, b)
                s = max(0.42, min(0.95, s))
                v = max(0.72, min(1.0, v))
        except Exception:
            pass
        c0 = QColor.fromHsvF(h, s, max(0.66, min(0.94, v - 0.08)))
        c1 = QColor.fromHsvF(h, max(0.26, s * 0.58), min(1.0, v + 0.06))
        if self._k_cur is None:
            self._k_cur = [c0, c1]
        else:
            f = 1.0 - math.exp(-max(0.001, dt) / 0.50)
            for i, target in enumerate((c0, c1)):
                cur = self._k_cur[i]
                cur.setRgb(
                    int(cur.red() + (target.red() - cur.red()) * f),
                    int(cur.green() + (target.green() - cur.green()) * f),
                    int(cur.blue() + (target.blue() - cur.blue()) * f))
        return QColor(self._k_cur[0]), QColor(self._k_cur[1])

    def _soft_text(self, p, x, y, text, color, shadow=True):
        if shadow:
            p.setPen(QColor(0, 0, 0, 130))
            p.drawText(x + 1, y + 2, text)
        p.setPen(color)
        p.drawText(x, y, text)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        w, h = self.width(), self.height()
        x0 = 62
        max_w = max(120, w - x0 - 36)
        accent = self._accent(235)
        accent_soft = self._accent(70)
        now = time.monotonic()
        dt = min(0.1, max(0.001, now - self._last_paint_t))
        self._last_paint_t = now
        k_main, k_light = self._karaoke_colors(dt)
        kf = 1.0 - math.exp(-dt * 7.0)
        self._treble_s += (self._treble - self._treble_s) * kf
        self._vocal_s += (self._vocal - self._vocal_s) * kf

        # No track identified yet: stay completely out of the artwork's way
        # instead of showing a bare "NOW PLAYING" marker.
        if not (self._title or self._artist or self._lyric
                or self._prev or self._next):
            if self._hint:
                p.setFont(self._font(9.5, QFont.Weight.Light))
                p.setPen(QColor(198, 210, 238, 140))
                p.drawText(x0, 52, self._hint)
            p.end()
            return

        # The thin left rule doubles as the song progress bar. It also
        # behaves like a plucked string: treble/vocal add a tiny (≤4 px)
        # horizontal sine displacement anchored at both ends.
        line_x = 35.0
        line_top, line_bot = 34.0, h - 52.0
        line_len = max(1.0, line_bot - line_top)
        vib_amp = min(4.0, 3.6 * self._treble_s + 1.8 * self._vocal_s)
        vib_phase = now * 6.5

        def _string_point(frac):
            yy = line_top + line_len * frac
            env = math.sin(math.pi * max(0.0, min(1.0, frac)))
            dx = vib_amp * env * math.sin(vib_phase + yy * 0.15)
            return line_x + dx, yy

        def _string_path(frac0, frac1, steps=22):
            path = QPainterPath()
            for i in range(steps + 1):
                fr = frac0 + (frac1 - frac0) * i / steps
                px, py = _string_point(fr)
                if i == 0:
                    path.moveTo(px, py)
                else:
                    path.lineTo(px, py)
            return path

        # dim full-length rail
        rail_col = QColor(k_main.red(), k_main.green(), k_main.blue(), 48)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(rail_col, 1.8, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap))
        p.drawPath(_string_path(0.0, 1.0))
        # highlighted played portion, from top to current progress
        prog = max(0.0, min(1.0, self._song_progress))
        if prog > 0.002:
            glow = QColor(k_light.red(), k_light.green(), k_light.blue(), 32)
            p.setPen(QPen(glow, 4.5, Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap))
            p.drawPath(_string_path(0.0, prog))
            hi = QColor(k_light.red(), k_light.green(), k_light.blue(), 220)
            p.setPen(QPen(hi, 2.0, Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap))
            p.drawPath(_string_path(0.0, prog))

        # eyebrow: NOW PLAYING + artist, small and airy
        y_eye = 52
        f_eye = self._font(9.0, QFont.Weight.DemiBold, 150)
        p.setFont(f_eye)
        p.setPen(QColor(accent.red(), accent.green(), accent.blue(), 205))
        p.drawText(x0, y_eye, "NOW PLAYING")
        eye_w = p.fontMetrics().horizontalAdvance("NOW PLAYING")
        if self._artist:
            p.setFont(self._font(9.5, QFont.Weight.Medium, 45))
            p.setPen(QColor(205, 216, 244, 190))
            p.drawText(x0 + eye_w + 16, y_eye, self._artist[:48])

        # title
        if self._title:
            f_t, title_txt = self._fit_font(
                p, self._title[:70], max_w, 19, QFont.Weight.DemiBold, 13)
            p.setFont(f_t)
            self._soft_text(p, x0, 86, title_txt, QColor(244, 247, 255, 238))

        # lyric block
        k_scroll = min(1.0, max(0.0, (now - self._change_t) / 0.55))
        ease = 1.0 - (1.0 - k_scroll) ** 3       # ease-out cubic, damped
        if self._prev:
            f_p, prev_txt = self._fit_font(
                p, self._prev, max_w, 12.5, QFont.Weight.Light, 10)
            p.setFont(f_p)
            prev_y = int(128 + (1.0 - ease) * 56)
            prev_a = int(68 + 28 * ease + 84 * (1.0 - ease))
            self._soft_text(p, x0, prev_y, prev_txt,
                            QColor(190, 202, 232, min(220, prev_a)),
                            shadow=False)
        if self._lyric:
            f_l, lyr_txt = self._fit_font(
                p, self._lyric, max_w, 29, QFont.Weight.DemiBold, 15.5)
            p.setFont(f_l)
            y_draw = 184 + int((1.0 - ease) * 38)
            # barely perceptible opacity breathing tied to the vocal band
            breath = 1.0 + 0.030 * math.sin(now * 2.7) \
                * (0.35 + 0.65 * self._vocal_s)
            breath = max(0.94, min(1.04, breath))
            # unlit base
            self._soft_text(p, x0, y_draw, lyr_txt,
                            QColor(224, 232, 255,
                                   int(min(255, (130 + 70 * ease) * breath))))
            # karaoke fill clipped to the line's time progress
            frac = self._line_progress if self._line_end > self._line_start else 1.0
            if frac > 0.0:
                tw = p.fontMetrics().horizontalAdvance(lyr_txt)
                p.save()
                p.setClipRect(QRectF(x0, y_draw - 44, tw * frac, 62))
                g = QLinearGradient(x0, 0, x0 + max(1.0, tw), 0)
                c0 = QColor(k_main)
                c1 = QColor(k_light)
                c0.setAlpha(max(0, min(255, int(255 * breath))))
                c1.setAlpha(255)
                g.setColorAt(0.0, c0)
                g.setColorAt(1.0, c1)
                p.setFont(f_l)
                p.setPen(QPen(QBrush(g), 1.0))
                p.drawText(x0, y_draw, lyr_txt)
                p.restore()
        if self._next:
            f_n, next_txt = self._fit_font(
                p, self._next, max_w, 12.5, QFont.Weight.Light, 10)
            p.setFont(f_n)
            next_y = int(222 + (1.0 - ease) * 8)
            next_a = int(40 + 26 * ease)
            self._soft_text(p, x0, next_y, next_txt,
                            QColor(190, 202, 232, next_a), shadow=False)

        # hint / status — quiet, top-right, never fights the lyric
        if self._hint:
            p.setFont(self._font(9.5, QFont.Weight.Light))
            p.setPen(QColor(198, 210, 238, 140))
            tw_h = p.fontMetrics().horizontalAdvance(self._hint)
            p.drawText(max(x0, w - 36 - tw_h), 51, self._hint)

        # progress rail under the lyric block
        rail_x, rail_y, rail_w = x0, h - 21, min(320, max(120, max_w * 0.34))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 24))
        p.drawRoundedRect(QRectF(rail_x, rail_y, rail_w, 2.2), 1.1, 1.1)
        frac = self._line_progress if self._lyric else 0.0
        if frac > 0:
            p.setBrush(k_main)
            p.drawRoundedRect(QRectF(rail_x, rail_y, rail_w * frac, 2.2),
                              1.1, 1.1)
            p.setBrush(QColor(k_light.red(), k_light.green(),
                              k_light.blue(), 230))
            p.drawEllipse(QRectF(rail_x + rail_w * frac - 2.2,
                                 rail_y - 1.1, 4.4, 4.4))
        # end marker dot
        p.setBrush(accent_soft)
        p.drawEllipse(QRectF(x0 + 18, y_eye - 8, 4, 4))
        p.end()


def _run_probe():
    """Diagnostic mode: sample the live player for 10 s and write JSON.

    Usage: Melora.exe --probe [output.json]
    No window is created.  The report contains SMTC state plus the KuGou UIA,
    Kuwo PlayerCore, NetEase read-only engine-clock and QQ window-time
    snapshots, which makes packaged-build regressions visible without
    attaching a debugger.
    """
    if "--probe" not in sys.argv:
        return None
    idx = sys.argv.index("--probe")
    out_path = (sys.argv[idx + 1]
                if idx + 1 < len(sys.argv)
                and not sys.argv[idx + 1].startswith("--")
                else "melora_probe.json")
    try:
        import smtc_state
        import player_local
        smtc_state.start()
        time.sleep(10.0)
        state = smtc_state.get_state()
        if isinstance(state.get("art"), (bytes, bytearray)):
            state["art"] = "<%d bytes>" % len(state["art"])
        payload = diagnostics.collect_diagnostics(
            APP_VERSION, _base_dir(), smtc=state,
            local=player_local.snapshot())
        tmp = out_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, out_path)
        return 0
    except Exception:
        return 1


def run() -> int:
    probe = _run_probe()
    if probe is not None:
        return probe
    if not _acquire_single_instance():
        return 0
    # Melora uses the OpenGL galaxy renderer only.
    os.environ["MUSICVIZ_GL"] = "1"
    try:
        import faulthandler
        global _crash_fp
        _crash_fp = open(os.path.join(_base_dir(), "melora_crash.log"),
                         "w", encoding="utf-8", buffering=1)
        faulthandler.enable(_crash_fp, all_threads=True)
    except Exception:
        _crash_fp = None
    from PyQt6.QtGui import QSurfaceFormat
    fmt = QSurfaceFormat()
    fmt.setSwapInterval(1)          # vsync → steady 60fps
    QSurfaceFormat.setDefaultFormat(fmt)
    _set_app_user_model_id()
    app = QApplication(sys.argv)
    lang = os.environ.get("MELORA_LANG", "").strip()
    if "--lang" in sys.argv:
        try:
            lang = sys.argv[sys.argv.index("--lang") + 1]
        except Exception:
            pass
    i18n.set_language(lang) if lang else i18n.detect_language()
    app.setApplicationName("Melora")
    _icon = _load_app_icon()
    if not _icon.isNull():
        app.setWindowIcon(_icon)
    win = VizWindow()
    win.show()
    # Start media/player watchers only after the main window exists.  This
    # keeps WinRT and UIA initialization out of the critical startup path.
    try:
        import smtc_state
        smtc_state.start()
    except Exception:
        pass
    return app.exec()


if __name__ == "__main__":
    sys.exit(run())
