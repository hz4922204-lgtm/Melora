# -*- coding: utf-8 -*-
"""Read-only helpers for players whose SMTC session is incomplete.

KuGou exposes the full song/cover through SMTC but leaves the timeline at
0:00.  Its visible player window does expose a UIA range-value slider whose
unit is 1/100 second.  We cache that slider in a background thread, so the
SMTC watcher only pays a lock-protected dictionary read.

Kuwo 9.6.0.0 has no SMTC at all.  Its KwService child hosts PlayerCore.dll;
the exported GetPlayerCore gives the singleton whose RID/duration/position
fields are read with ReadProcessMemory.  The read is version-gated and
fails closed.  No process is modified and no player controls are invoked.

NetEase Cloud Music 3.x can publish a minimal SMTC session without a usable
timeline (the installed 3.1.45.205680 build exposes no session at all until
it is playing, and window-title fallback has no position).  A read-only
signature scan of cloudmusic.dll locates the engine playback-time variable;
the process is opened only with PROCESS_VM_READ.  Signature failures fall
back to the window-title / monotonic clock path.

QQ Music normally exposes a complete SMTC timeline while playing.  When a
build has a title/play-state session but no usable timeline, its visible
window still shows the current and total time labels.  A lazy UIAutomation
reader caches those two labels and fills only the missing clock data; SMTC
keeps supplying the higher-precision position when it is valid.

Kuwo's PlayerCore layout and version gate were adapted from the MIT-licensed
VTB-LINK/Metabox-Nexus-PlayerCap project; this module is a read-only Python
reimplementation.  See docs/API.md for the source and optional CDP notes.

Both probes are optional and never raise into the UI thread.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import math
import struct
import threading
import time
from typing import Any, Dict, Optional


_started = False
_start_lock = threading.Lock()
_data_lock = threading.Lock()
_kugou: Dict[str, Any] = {}
_kuwo: Dict[str, Any] = {}
_netease: Dict[str, Any] = {}
_qq: Dict[str, Any] = {}


def start() -> None:
    global _started
    with _start_lock:
        if _started:
            return
        _started = True
        for target, name in ((_kugou_loop, "kugou-uia"),
                             (_kuwo_loop, "kuwo-core"),
                             (_netease_loop, "netease-mem"),
                             (_qq_loop, "qq-uia")):
            threading.Thread(target=target, daemon=True, name=name).start()


def _publish(box, value):
    if value:
        value = dict(value)
        value["ts"] = time.monotonic()
    with _data_lock:
        box.clear()
        if value:
            box.update(value)


def _fresh(box, max_age):
    with _data_lock:
        if not box:
            return None
        age = time.monotonic() - float(box.get("ts") or 0.0)
        if age > max_age:
            return None
        out = dict(box)
    out["age"] = age
    return out


def get_kugou_progress(max_age: float = 1.5) -> Optional[dict]:
    """Current position/duration from KuGou's UIA progress slider."""
    start()
    return _fresh(_kugou, max_age)


def get_kuwo_position(max_age: float = 1.5) -> Optional[dict]:
    """Current position/duration/playing from Kuwo's PlayerCore."""
    start()
    return _fresh(_kuwo, max_age)


def get_netease_position(max_age: float = 1.5) -> Optional[dict]:
    """Current position/playing from NetEase's read-only engine clock."""
    start()
    return _fresh(_netease, max_age)


def get_qq_progress(max_age: float = 1.5) -> Optional[dict]:
    """Current position/duration from QQ Music's visible time labels."""
    start()
    return _fresh(_qq, max_age)


def snapshot(max_age: float = 10.0) -> Dict[str, Optional[dict]]:
    """Diagnostic view used by the verification harness and diagnostics UI."""
    return {"kugou": get_kugou_progress(max_age),
            "kuwo": get_kuwo_position(max_age),
            "netease": get_netease_position(max_age),
            "qq": get_qq_progress(max_age)}


class _PlaybackTracker:
    """Infer pause/resume and count explicit seeks from position samples.

    KuGou's SMTC session normally supplies the playing flag, but Kuwo has no
    SMTC and PlayerCore exposes no pause flag.  Comparing consecutive position
    samples is therefore the reliable fallback for both local providers.

    A seek is a position change that normal playback cannot explain.  Keeping
    the current play/pause state across that change is important: a paused
    user dragging the seek bar must stay paused, while a seek during playback
    must not interrupt the clock.  Resume requires two samples that advance at
    roughly 1x wall-clock speed, so a single paused seek is not mistaken for
    playback.
    """

    def __init__(self, pause_after: float = 0.45,
                 seek_tolerance: float = 0.55,
                 settle_after: float = 1.0):
        self.pause_after = float(pause_after)
        self.seek_tolerance = float(seek_tolerance)
        self.settle_after = float(settle_after)
        self.identity = None
        self.last_pos = None
        self.last_ts = None
        self.last_move_ts = None
        self.settle_until = 0.0
        self.settling = False
        self.playing = False
        self.seek_seq = 0
        self.resume_streak = 0

    @staticmethod
    def _looks_like_playback(delta: float, dt: float) -> bool:
        """True for a step consistent with 1x playback between polls."""
        low = max(0.04, dt * 0.45)
        high = dt * 1.9 + 0.08
        return low <= delta <= high

    def update(self, pos: float, identity, now: float):
        pos = float(pos)
        if self.identity != identity or self.last_pos is None:
            self.identity = identity
            self.last_pos = pos
            self.last_ts = now
            self.last_move_ts = now
            self.settle_until = 0.0
            self.settling = False
            self.playing = False
            self.resume_streak = 0
            return self.playing, self.seek_seq

        dt = max(0.05, now - self.last_ts)
        delta = pos - self.last_pos
        expected = dt if self.playing else 0.0
        discontinuity = (
            abs(delta - expected) > max(self.seek_tolerance, dt * 0.9))

        if self.settling:
            # Kuwo's PlayerCore keeps settling for up to about a second
            # after a paused seek (the UI is already showing the new
            # timestamp).  Do not let that transient look like playback.
            if discontinuity:
                self.seek_seq += 1
                self.settle_until = now + self.settle_after
            if now < self.settle_until:
                self.last_pos = pos
                self.last_ts = now
                return self.playing, self.seek_seq
            self.settling = False
            self.seek_seq += 1          # final re-anchor after settling
            self.resume_streak = 0
            self.last_move_ts = now
            self.last_pos = pos
            self.last_ts = now
            return self.playing, self.seek_seq

        if discontinuity:
            # A real discontinuity.  Preserve play/pause while the player
            # finishes its seek, and tell the UI to re-anchor immediately.
            self.seek_seq += 1
            self.settling = True
            self.settle_until = now + self.settle_after
            self.resume_streak = 0
            if self.playing:
                self.last_move_ts = now
            self.last_pos = pos
            self.last_ts = now
            return self.playing, self.seek_seq
        elif self.playing:
            if delta > 0.02:
                self.last_move_ts = now
            elif now - self.last_move_ts > self.pause_after:
                self.playing = False
                self.resume_streak = 0
        else:
            if self._looks_like_playback(delta, dt):
                self.resume_streak += 1
                if self.resume_streak >= 2:
                    self.playing = True
                    self.last_move_ts = now
                    self.resume_streak = 0
            else:
                self.resume_streak = 0

        self.last_pos = pos
        self.last_ts = now
        return self.playing, self.seek_seq


# ------------------------------------------------------------------ KuGou ---
def _find_kugou_window() -> int:
    try:
        import win32gui
        import win32process
    except Exception:
        return 0
    pids = {pid for pid, _parent, name in _toolhelp_process_table()
            if name == "kugou.exe"}
    if not pids:
        return 0
    found = []

    def visit(hwnd, _):
        try:
            _thread, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid not in pids:
                return True
            title = str(win32gui.GetWindowText(hwnd) or "").strip()
            if not title or title.startswith("桌面歌词"):
                return True
            cls = str(win32gui.GetClassName(hwnd) or "")
            if cls == "kugou_ui" and ("酷狗音乐" in title or title == "酷狗音乐"):
                # A KuGou window hidden to the tray (or minimised before the
                # probe first looked) still exposes its UIA slider.  Keep it
                # as a candidate instead of requiring IsWindowVisible, which
                # used to drop the clock after hiding the main window.
                visible = 1 if win32gui.IsWindowVisible(hwnd) else 0
                iconic = 1 if win32gui.IsIconic(hwnd) else 0
                found.append((visible * 4 + (0 if iconic else 1),
                              1 if title == "酷狗音乐" else 0, hwnd))
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(visit, None)
    except Exception:
        return 0
    if not found:
        return 0
    found.sort(reverse=True)
    return int(found[0][2])


def _uia_percent(value) -> float:
    """Convert KuGou's UIA position (1/100 s) to seconds."""
    return float(value) / 100.0


def _kugou_loop() -> None:
    # Keep the UIA/pywinauto import lazy.  Most machines have no KuGou
    # window; loading pywinauto/pythonwin/MFC unconditionally adds startup
    # cost and drags a second GUI automation stack into the process for no
    # benefit.  Only construct the UIA snapshot once KuGou is actually found.
    Desktop = None
    hwnd = 0
    slider = None
    tracker = _PlaybackTracker()
    while True:
        try:
            if slider is not None and hwnd and _window_alive(hwnd):
                try:
                    rv = slider.iface_range_value
                    current = float(rv.CurrentValue)
                    maximum = float(rv.CurrentMaximum)
                    if 300.0 <= maximum <= 24 * 3600 * 100.0:
                        now = time.monotonic()
                        pos = _uia_percent(current)
                        duration = _uia_percent(maximum)
                        ident = (int(hwnd), int(round(duration * 100.0)))
                        playing, seek_seq = tracker.update(pos, ident, now)
                        _publish(_kugou, {
                            "pos": pos,
                            "duration": duration,
                            "playing": bool(playing),
                            "seek_seq": seek_seq,
                        })
                        time.sleep(0.2)
                        continue
                except Exception:
                    pass

            # Slow path: locate the visible KuGou window and its widest slider.
            # The volume slider is only ~20 px wide; the progress slider is the
            # full-width one, so no localized control name is required.
            hwnd = _find_kugou_window()
            if not hwnd:
                _publish(_kugou, None)
                slider = None
                hwnd = 0
                tracker = _PlaybackTracker()
                time.sleep(1.0)
                continue
            if Desktop is None:
                try:
                    from pywinauto import Desktop as _Desktop
                    Desktop = _Desktop
                except Exception:
                    _publish(_kugou, None)
                    time.sleep(5.0)
                    continue
            win = Desktop(backend="uia").window(handle=hwnd)
            best = None
            best_width = 0.0
            # Native UIA filtering avoids materializing ~950 KuGou controls
            # just to find the two sliders (2.7 s -> ~0.7 s on the test PC).
            for ctrl in win.descendants(control_type="Slider"):
                try:
                    info = ctrl.element_info
                    rect = info.rectangle
                    width = float(rect.right - rect.left)
                    if width >= 200.0 and width > best_width:
                        best = ctrl
                        best_width = width
                except Exception:
                    continue
            if best is None:
                _publish(_kugou, None)
                slider = None
                hwnd = 0
                tracker = _PlaybackTracker()
                time.sleep(1.0)
                continue
            slider = best
            tracker = _PlaybackTracker()
            time.sleep(0.2)
        except Exception:
            slider = None
            tracker = _PlaybackTracker()
            try:
                _publish(_kugou, None)
            except Exception:
                pass
            time.sleep(0.8)


def _window_alive(hwnd: int) -> bool:
    try:
        import win32gui
        return bool(win32gui.IsWindow(hwnd))
    except Exception:
        return False


# ------------------------------------------------------------------- Kuwo ---
_PROCESS_QUERY_INFORMATION = 0x0400
_PROCESS_VM_READ = 0x0010
_CORE_SIZE = 0x2AC
_CORE_RID = 0x84
_CORE_DURATION = 0xA8
_CORE_BACKEND = 0x188
_CORE_POSITION = 0x2A0


def _u16(buf: bytes, off: int) -> int:
    return struct.unpack_from("<H", buf, off)[0]


def _u32(buf: bytes, off: int) -> int:
    return struct.unpack_from("<I", buf, off)[0]


def _i32(buf: bytes, off: int) -> int:
    return struct.unpack_from("<i", buf, off)[0]


class _KwCore:
    """One read-only binding to the verified 9.6.0.0 PlayerCore singleton."""

    def __init__(self):
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        self.kernel.OpenProcess.restype = wt.HANDLE
        self.kernel.ReadProcessMemory.argtypes = [
            wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
            ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
        self.kernel.ReadProcessMemory.restype = wt.BOOL
        self.kernel.CloseHandle.argtypes = [wt.HANDLE]
        self.handle = 0
        self.pid = 0
        self.base = 0
        self.image_size = 0
        self.singleton = 0

    def open(self) -> bool:
        try:
            import psutil
        except Exception:
            return False
        self.close()
        try:
            procs = _toolhelp_process_table()
            main_pids = {pid for pid, _parent, name in procs
                         if name == "kwmusic.exe"}
            services = [pid for pid, parent, name in procs
                        if name == "kwservice.exe" and parent in main_pids]
            if not services:
                return False
            service_pid = services[0]
            process = psutil.Process(service_pid)
            mappings = [m for m in process.memory_maps(grouped=False)
                        if (m.path or "").lower().endswith("playercore.dll")]
            if not mappings:
                return False
            path = mappings[0].path or ""
            if "9.6.0.0_" not in path.lower():
                return False
            base = min(int(m.addr, 16) for m in mappings)
            h = self.kernel.OpenProcess(
                _PROCESS_QUERY_INFORMATION | _PROCESS_VM_READ,
                False, int(service_pid))
            if not h:
                return False
            self.handle = h
            self.pid = int(service_pid)
            self.base = base
            if not self._resolve_singleton(base):
                self.close()
                return False
            return True
        except Exception:
            self.close()
            return False

    def close(self) -> None:
        if self.handle:
            try:
                self.kernel.CloseHandle(self.handle)
            except Exception:
                pass
        self.handle = 0
        self.pid = 0
        self.base = 0
        self.singleton = 0

    def _read(self, addr: int, n: int) -> bytes:
        if not self.handle or n <= 0:
            raise OSError("no handle")
        out = ctypes.create_string_buffer(n)
        got = ctypes.c_size_t()
        if not self.kernel.ReadProcessMemory(
                self.handle, ctypes.c_void_p(addr), out, n,
                ctypes.byref(got)):
            raise OSError(ctypes.get_last_error())
        if got.value != n:
            raise OSError("short read")
        return out.raw

    def _resolve_singleton(self, base: int) -> bool:
        hdr = self._read(base, 0x1000)
        if hdr[:2] != b"MZ":
            return False
        pe = _u32(hdr, 0x3C)
        if pe < 0x40 or pe > 0x1000 - 0x108 or hdr[pe:pe + 4] != b"PE\0\0":
            return False
        if _u16(hdr, pe + 4) != 0x14C:
            return False
        size_image = _u32(hdr, pe + 80)
        if not (0x4000 <= size_image <= 4 * 1024 * 1024):
            return False
        opt = pe + 24
        if _u16(hdr, opt) != 0x10B:
            return False
        export_rva = _u32(hdr, opt + 96)
        export_size = _u32(hdr, opt + 100)
        if (export_rva + export_size > size_image
                or export_size < 40 or export_size > 65536):
            return False
        self.image_size = size_image

        exp = self._read(base + export_rva, export_size)
        num_funcs = _u32(exp, 20)
        num_names = _u32(exp, 24)
        if not (1 <= num_names <= 256 and 1 <= num_funcs <= 4096):
            return False
        funcs_rva = _u32(exp, 28)
        names_rva = _u32(exp, 32)
        ords_rva = _u32(exp, 36)
        funcs = self._read(base + funcs_rva, num_funcs * 4)
        names = self._read(base + names_rva, num_names * 4)
        ords = self._read(base + ords_rva, num_names * 2)
        func_rva = None
        for i in range(num_names):
            nrva = _u32(names, i * 4)
            raw = self._read(base + nrva, 64)
            if raw.split(b"\0", 1)[0] == b"GetPlayerCore":
                ordinal = _u16(ords, i * 2)
                if ordinal < num_funcs:
                    func_rva = _u32(funcs, ordinal * 4)
                break
        if func_rva is None:
            return False
        code = self._read(base + func_rva, 6)
        if code[0] != 0xB8 or code[5] != 0xC3:
            return False
        singleton = _u32(code, 1)
        lo = base + 0x1000
        if not (lo <= singleton < base + size_image - _CORE_SIZE):
            return False
        self.singleton = singleton
        return True

    def _core_string(self, buf: bytes, off: int) -> str:
        v = buf[off:off + 24]
        if len(v) != 24:
            raise ValueError("short string header")
        n = _u32(v, 16)
        capacity = _u32(v, 20)
        if n > 64 or capacity < n or capacity > 1 << 20:
            raise ValueError("bad string size")
        # Local files have no MUSIC_<rid>; the metadata lives in the player's
        # window/SMTC.  An empty inline string is a valid local-play state.
        if n == 0:
            return ""
        if capacity < 16:
            if n > 15:
                raise ValueError("bad inline string")
            raw = v[:n + 1]
        else:
            ptr = _u32(v, 0)
            if ptr < 0x10000 or ptr > 0xFFFFFFFF:
                raise ValueError("bad string pointer")
            raw = self._read(ptr, n + 1)
        if len(raw) != n + 1 or raw[n] != 0:
            raise ValueError("unterminated string")
        return raw[:n].decode("ascii")

    @staticmethod
    def _valid_rid(rid: str) -> bool:
        return (len(rid) > 6 and rid.startswith("MUSIC_")
                and rid[6:].isdigit())

    def sample(self) -> Optional[dict]:
        if not self.handle or not self.singleton:
            return None
        try:
            a = self._read(self.singleton, _CORE_SIZE)
            rid = self._core_string(a, _CORE_RID)
            if rid and not self._valid_rid(rid):
                return None
            backend = _u32(a, _CORE_BACKEND)
            duration = _u32(a, _CORE_DURATION)
            position = _i32(a, _CORE_POSITION)
            if backend != 1 or duration < 3 or duration > 24 * 3600:
                return None
            if position < 0 or position > duration * 1000:
                return None
            # Reject torn song-transition samples: identity and duration must
            # agree across two reads, and position may only advance a little.
            b = self._read(self.singleton, _CORE_SIZE)
            if a[_CORE_RID:_CORE_RID + 24] != b[_CORE_RID:_CORE_RID + 24]:
                return None
            if (_u32(a, _CORE_DURATION) != _u32(b, _CORE_DURATION)
                    or _u32(a, _CORE_BACKEND) != _u32(b, _CORE_BACKEND)):
                return None
            end = _i32(b, _CORE_POSITION)
            if end < position or end - position > 1000:
                return None
            return {"rid": rid, "pos": position / 1000.0,
                    "duration": float(duration)}
        except Exception:
            return None


def _kuwo_loop() -> None:
    core = _KwCore()
    tracker = _PlaybackTracker()
    misses = 0
    while True:
        try:
            if not core.handle:
                if not core.open():
                    _publish(_kuwo, None)
                    tracker = _PlaybackTracker()
                    time.sleep(1.0)
                    continue
                tracker = _PlaybackTracker()
            sample = core.sample()
            if not sample:
                # A transition can reject a sample; keep the handle and retry.
                misses += 1
                if misses >= 25:
                    core.close()
                    _publish(_kuwo, None)
                    tracker = _PlaybackTracker()
                    misses = 0
                time.sleep(0.2)
                continue
            misses = 0
            now = time.monotonic()
            rid = sample["rid"] or ("LOCAL:%d" % int(sample["duration"]))
            playing, seek_seq = tracker.update(
                sample["pos"], rid, now)
            _publish(_kuwo, {
                "rid": rid,
                "pos": sample["pos"],
                "duration": sample["duration"],
                "playing": bool(playing),
                "seek_seq": seek_seq,
            })
            time.sleep(0.18)
        except Exception:
            core.close()
            _publish(_kuwo, None)
            time.sleep(0.8)


# ----------------------------------------------------------------- NetEase ---
_NCM_MODULE = "cloudmusic.dll"
# Writer of the engine playback-time double, verified against the installed
# NetEase Cloud Music 3.1.45.205680 (x64).  The four-byte RIP displacements
# are wildcards; the scan must match exactly once or the fallback is disabled.
_NCM_AOB = bytes.fromhex(
    "66 0F 2E 15 00 00 00 00 7A 06 0F 84 C9 00 00 00 "
    "F2 0F 11 3D 00 00 00 00 F2 0F 11 35 00 00 00 00")
_NCM_AOB_MASK = "xxxx????xxxxxxxxxxxx????xxxx????"
_NCM_WRITE_OFFSET = 16
_NCM_INSTRUCTION_SIZE = 8
_NCM_MAX_POSITION = 24.0 * 3600.0
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_TH32CS_SNAPMODULE = 0x18
_TH32CS_SNAPPROCESS = 0x2


class _ModuleEntry32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD), ("th32ModuleID", wt.DWORD),
        ("th32ProcessID", wt.DWORD), ("GlblcntUsage", wt.DWORD),
        ("ProccntUsage", wt.DWORD), ("modBaseAddr", ctypes.c_void_p),
        ("modBaseSize", wt.DWORD), ("hModule", wt.HMODULE),
        ("szModule", wt.WCHAR * 256), ("szExePath", wt.WCHAR * 260),
    ]


class _ProcessEntry32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD), ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD), ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", wt.LONG),
        ("dwFlags", wt.DWORD), ("szExeFile", wt.WCHAR * 260),
    ]


def _toolhelp_process_table():
    """Return (pid, parent_pid, lower-case exe name) for all processes."""
    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
        kernel.CreateToolhelp32Snapshot.restype = wt.HANDLE
        kernel.Process32FirstW.argtypes = [
            wt.HANDLE, ctypes.POINTER(_ProcessEntry32W)]
        kernel.Process32FirstW.restype = wt.BOOL
        kernel.Process32NextW.argtypes = [
            wt.HANDLE, ctypes.POINTER(_ProcessEntry32W)]
        kernel.Process32NextW.restype = wt.BOOL
        kernel.CloseHandle.argtypes = [wt.HANDLE]
        snap = kernel.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
        if not snap:
            return []
        out = []
        try:
            entry = _ProcessEntry32W()
            entry.dwSize = ctypes.sizeof(entry)
            ok = kernel.Process32FirstW(snap, ctypes.byref(entry))
            while ok:
                out.append((int(entry.th32ProcessID),
                            int(entry.th32ParentProcessID),
                            (entry.szExeFile or "").lower()))
                ok = kernel.Process32NextW(snap, ctypes.byref(entry))
        finally:
            kernel.CloseHandle(snap)
        return out
    except Exception:
        return []


def _scan_netease_signature(data: bytes) -> Optional[int]:
    """Return the unique offset of the playback-time writer, else None."""
    if len(data) < len(_NCM_AOB):
        return None
    hits = []
    anchor = _NCM_AOB[:4]
    start = 0
    while len(hits) <= 1:
        idx = data.find(anchor, start)
        if idx < 0 or idx + len(_NCM_AOB) > len(data):
            break
        ok = True
        for j, flag in enumerate(_NCM_AOB_MASK):
            if flag == "x" and data[idx + j] != _NCM_AOB[j]:
                ok = False
                break
        if ok:
            hits.append(idx)
        start = idx + 1
    return hits[0] if len(hits) == 1 else None


def _resolve_netease_target(base: int, data: bytes, offset: int) -> int:
    """Resolve the RIP-relative ``movsd`` target inside cloudmusic.dll."""
    ins = offset + _NCM_WRITE_OFFSET
    if ins < 0 or ins + _NCM_INSTRUCTION_SIZE > len(data):
        raise ValueError("instruction out of range")
    if data[ins:ins + 4] != b"\xF2\x0F\x11\x3D":
        raise ValueError("unexpected writer instruction")
    disp = struct.unpack_from("<i", data, ins + 4)[0]
    return base + ins + _NCM_INSTRUCTION_SIZE + disp


def _valid_netease_position(value: float) -> bool:
    return math.isfinite(value) and 0.0 <= value <= _NCM_MAX_POSITION


class _NcmTimeline:
    """One read-only binding to the NetEase engine playback-time double."""

    def __init__(self):
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        self.kernel.OpenProcess.restype = wt.HANDLE
        self.kernel.ReadProcessMemory.argtypes = [
            wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
            ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
        self.kernel.ReadProcessMemory.restype = wt.BOOL
        self.kernel.CloseHandle.argtypes = [wt.HANDLE]
        self.kernel.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
        self.kernel.CreateToolhelp32Snapshot.restype = wt.HANDLE
        self.kernel.Module32FirstW.argtypes = [
            wt.HANDLE, ctypes.POINTER(_ModuleEntry32W)]
        self.kernel.Module32FirstW.restype = wt.BOOL
        self.kernel.Module32NextW.argtypes = [
            wt.HANDLE, ctypes.POINTER(_ModuleEntry32W)]
        self.kernel.Module32NextW.restype = wt.BOOL
        self.handle = 0
        self.pid = 0
        self.base = 0
        self.size = 0
        self.timeline = 0
        self.read_failed = False

    def _find_module(self, pid: int):
        snap = self.kernel.CreateToolhelp32Snapshot(_TH32CS_SNAPMODULE, pid)
        if not snap:
            return None
        try:
            entry = _ModuleEntry32W()
            entry.dwSize = ctypes.sizeof(entry)
            ok = self.kernel.Module32FirstW(snap, ctypes.byref(entry))
            while ok:
                if (entry.szModule or "").lower() == _NCM_MODULE:
                    return (int(entry.modBaseAddr or 0),
                            int(entry.modBaseSize or 0))
                ok = self.kernel.Module32NextW(snap, ctypes.byref(entry))
            return None
        finally:
            self.kernel.CloseHandle(snap)

    def _read_with(self, handle, addr: int, n: int) -> bytes:
        if not handle or n <= 0:
            raise OSError("no handle")
        out = ctypes.create_string_buffer(n)
        got = ctypes.c_size_t()
        if not self.kernel.ReadProcessMemory(
                handle, ctypes.c_void_p(addr), out, n,
                ctypes.byref(got)):
            raise OSError(ctypes.get_last_error())
        if got.value != n:
            raise OSError("short read")
        return out.raw

    def _read(self, addr: int, n: int) -> bytes:
        return self._read_with(self.handle, addr, n)

    def _open_pid(self, pid: int) -> bool:
        module = self._find_module(pid)
        if not module:
            return False
        base, size = module
        if not (1024 * 1024 <= size <= 256 * 1024 * 1024):
            return False
        handle = self.kernel.OpenProcess(
            _PROCESS_QUERY_LIMITED_INFORMATION | _PROCESS_VM_READ,
            False, pid)
        if not handle:
            return False
        try:
            data = self._read_with(handle, base, size)
            offset = _scan_netease_signature(data)
            if offset is None:
                raise ValueError("signature not unique")
            target = _resolve_netease_target(base, data, offset)
            if not (base <= target <= base + size - 8):
                raise ValueError("target outside cloudmusic.dll")
            # Reading the target also verifies that the address is accessible.
            # The value may be a -1 sentinel while no track is loaded; keep the
            # binding and let sample() report that state instead of rescanning.
            self._read_with(handle, target, 8)
        except Exception:
            self.kernel.CloseHandle(handle)
            return False
        self.handle = handle
        self.pid = pid
        self.base = base
        self.size = size
        self.timeline = target
        return True

    def open(self) -> bool:
        self.close()
        procs = [(pid, parent) for pid, parent, name
                 in _toolhelp_process_table() if name == "cloudmusic.exe"]
        all_pids = {pid for pid, _parent in procs}
        # The main process owns the engine clock.  Renderer/GPU children are
        # parented by it and load their own -1 copy of the variable; try them
        # last in case the parent chain is unavailable.
        mains = [pid for pid, parent in procs if parent not in all_pids]
        other = [pid for pid, _parent in procs if pid not in mains]
        for pid in mains + other:
            if self._open_pid(pid):
                return True
        return False

    def close(self) -> None:
        if self.handle:
            try:
                self.kernel.CloseHandle(self.handle)
            except Exception:
                pass
        self.handle = 0
        self.pid = 0
        self.base = 0
        self.size = 0
        self.timeline = 0
        self.read_failed = False

    def sample(self) -> Optional[float]:
        if not self.handle or not self.timeline:
            return None
        self.read_failed = False
        try:
            raw = self._read(self.timeline, 8)
            value = struct.unpack("<d", raw)[0]
        except Exception:
            self.read_failed = True
            return None
        return float(value) if _valid_netease_position(value) else None


def _netease_loop() -> None:
    reader = _NcmTimeline()
    tracker = _PlaybackTracker()
    misses = 0
    while True:
        try:
            if not reader.handle:
                if not reader.open():
                    _publish(_netease, None)
                    tracker = _PlaybackTracker()
                    time.sleep(1.0)
                    continue
                tracker = _PlaybackTracker()
            pos = reader.sample()
            if pos is None:
                if reader.read_failed:
                    misses += 1
                    if misses >= 25:
                        reader.close()
                        _publish(_netease, None)
                        tracker = _PlaybackTracker()
                        misses = 0
                else:
                    misses = 0
                time.sleep(0.15)
                continue
            misses = 0
            now = time.monotonic()
            playing, seek_seq = tracker.update(
                pos, ("netease", reader.pid), now)
            _publish(_netease, {
                "pos": pos,
                "playing": bool(playing),
                "seek_seq": seek_seq,
                "pid": reader.pid,
            })
            time.sleep(0.15)
        except Exception:
            reader.close()
            _publish(_netease, None)
            tracker = _PlaybackTracker()
            time.sleep(0.8)


# -------------------------------------------------------------------- QQ ---
def _parse_clock_label(text) -> Optional[float]:
    """Parse "mm:ss" or "hh:mm:ss" from a visible player time label."""
    s = str(text or "").strip()
    if s.count(":") not in (1, 2):
        return None
    parts = s.split(":")
    if any(not part.isdigit() for part in parts):
        return None
    if len(parts) == 2:
        if not (1 <= len(parts[0]) <= 3 and len(parts[1]) == 2):
            return None
    elif not (1 <= len(parts[0]) <= 3 and len(parts[1]) == 2
              and len(parts[2]) == 2):
        return None
    vals = [int(part) for part in parts]
    if len(vals) == 2:
        return float(vals[0] * 60 + vals[1])
    return float(vals[0] * 3600 + vals[1] * 60 + vals[2])


def _find_qq_window() -> int:
    try:
        import win32gui
        import win32process
    except Exception:
        return 0
    pids = {pid for pid, _parent, name in _toolhelp_process_table()
            if name == "qqmusic.exe"}
    if not pids:
        return 0
    found = []

    def visit(hwnd, _):
        try:
            title = str(win32gui.GetWindowText(hwnd) or "").strip()
            if not title or title.startswith("桌面歌词"):
                return True
            _thread, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid not in pids:
                return True
            if str(win32gui.GetClassName(hwnd) or "") != "TXGuiFoundation":
                return True
            visible = bool(win32gui.IsWindowVisible(hwnd))
            iconic = bool(win32gui.IsIconic(hwnd))
            # A minimised or tray-hidden window reports an off-screen 160x28
            # rect on Windows.  Its normal placement still has the real size;
            # UIA keeps exposing the time labels on that window, so accept it
            # as a fallback candidate and rank visible restored windows first.
            try:
                place = win32gui.GetWindowPlacement(hwnd)
                normal = place[4]
                width = normal[2] - normal[0]
                height = normal[3] - normal[1]
            except Exception:
                left, top, right, bottom = win32gui.GetWindowRect(hwnd)
                width, height = right - left, bottom - top
            if width < 600 or height < 300:
                return True
            found.append((1 if (visible and not iconic) else 0,
                          1 if " - " in title else 0,
                          width * height, hwnd))
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(visit, None)
    except Exception:
        return 0
    if not found:
        return 0
    found.sort(reverse=True)
    return int(found[0][3])


class _LabelTracker:
    """Infer playback from whole-second UI time labels.

    QQ's visible labels only change once a second, so the generic 1x per-poll
    tracker can never see two consecutive advancing samples.  Two distinct
    advances inside three seconds mean playback; no advance for 2.2 seconds
    means pause.  Large jumps are seeks and preserve the current play state.
    """

    def __init__(self, window: float = 3.0, pause_after: float = 2.2,
                 seek_min: float = 2.0):
        self.window = float(window)
        self.pause_after = float(pause_after)
        self.seek_min = float(seek_min)
        self.identity = None
        self.last_pos = None
        self.last_ts = None
        self.playing = False
        self.seek_seq = 0
        self.advances = []
        self.last_advance_ts = 0.0

    def update(self, pos, identity, now):
        pos = float(pos)
        if self.identity != identity or self.last_pos is None:
            self.identity = identity
            self.last_pos = pos
            self.last_ts = now
            self.playing = False
            self.seek_seq = 0
            self.advances = []
            self.last_advance_ts = now
            return self.playing, self.seek_seq
        dt = max(0.05, now - float(self.last_ts or now))
        delta = pos - self.last_pos
        if abs(delta) > max(self.seek_min, dt * 2.5 + 0.5):
            self.seek_seq += 1
            self.last_pos = pos
            self.last_ts = now
            self.last_advance_ts = now
            self.advances = []
            return self.playing, self.seek_seq
        if delta > 0.0:
            self.advances = [t for t in self.advances
                             if now - t <= self.window]
            self.advances.append(now)
            self.last_advance_ts = now
            if len(self.advances) >= 2:
                self.playing = True
        elif now - self.last_advance_ts > self.pause_after:
            self.playing = False
            self.advances = []
        self.last_pos = pos
        self.last_ts = now
        return self.playing, self.seek_seq


def _qq_tracker():
    # QQ's visible time labels only change once per second.
    return _LabelTracker()


def _qq_loop() -> None:
    Desktop = None
    hwnd = 0
    labels = None
    tracker = _qq_tracker()
    while True:
        try:
            if labels and hwnd and _window_alive(hwnd):
                try:
                    cur = _parse_clock_label(labels[0].window_text())
                    dur = _parse_clock_label(labels[1].window_text())
                    if (cur is not None and dur is not None
                            and 3.0 <= dur <= 7200.0
                            and -1.0 <= cur <= dur + 2.0):
                        pos = max(0.0, cur)
                        now = time.monotonic()
                        playing, seek_seq = tracker.update(
                            pos, round(dur, 2), now)
                        _publish(_qq, {
                            "pos": pos,
                            "duration": dur,
                            "playing": bool(playing),
                            "seek_seq": seek_seq,
                        })
                        time.sleep(0.25)
                        continue
                except Exception:
                    pass

            labels = None
            hwnd = _find_qq_window()
            if not hwnd:
                _publish(_qq, None)
                tracker = _qq_tracker()
                time.sleep(1.0)
                continue
            if Desktop is None:
                try:
                    from pywinauto import Desktop as _Desktop
                except Exception:
                    _publish(_qq, None)
                    time.sleep(5.0)
                    continue
                Desktop = _Desktop
            win = Desktop(backend="uia").window(handle=hwnd)
            rect = win.rectangle()
            height = rect.bottom - rect.top
            width = rect.right - rect.left
            # Hidden/minimised windows can report a 0x0 UIA rect with
            # off-screen label coordinates.  In that case the two time
            # labels are still readable and unique, so skip the relative
            # bottom-of-window filter and rely on the clock pattern.
            geom_ok = height >= 100 and width >= 200
            rows = {}
            for ctrl in win.descendants(control_type="Text"):
                try:
                    text = (ctrl.window_text() or "").strip()
                    if _parse_clock_label(text) is None:
                        continue
                    rr = ctrl.rectangle()
                    if geom_ok and rr.top < rect.top + 0.6 * height:
                        continue
                    row = int((rr.top + rr.bottom) / 12)
                    rows.setdefault(row, []).append((rr.left, ctrl))
                except Exception:
                    continue
            chosen = None
            for row in sorted(rows, reverse=True):
                items = sorted(rows[row], key=lambda item: item[0])
                if len(items) >= 2:
                    chosen = (items[0][1], items[-1][1])
                    break
            if chosen is None:
                _publish(_qq, None)
                tracker = _qq_tracker()
                time.sleep(1.0)
                continue
            labels = list(chosen)
            tracker = _qq_tracker()
            time.sleep(0.25)
        except Exception:
            labels = None
            hwnd = 0
            tracker = _qq_tracker()
            try:
                _publish(_qq, None)
            except Exception:
                pass
            time.sleep(0.8)
