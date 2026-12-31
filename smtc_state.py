# -*- coding: utf-8 -*-
"""Single-thread SMTC watcher: title/artist/playing/position/thumbnail.

One watcher for the whole app (the palette worker no longer polls SMTC).
The state carries a monotonic sample timestamp so the UI can extrapolate the
live playback position without depending on wall-clock adjustments.
"""
import threading
import time
import re
import os

_state = {
    "title": "", "artist": "", "playing": False, "pos": 0.0,
    "pos_age": 0.0, "app": "", "key": "", "art": None, "art_key": "",
    "sampled_at": 0.0, "duration": 0.0, "timeline_ok": False,
    "source": "", "seek_seq": 0,
}
_lock = threading.Lock()
_thread = None
_art_lock = threading.Lock()
_poll_lock = threading.Lock()
_art_cache = {}
_art_busy = set()
_art_fail = {}
_local_key = ""
_local_key_at = 0.0


def get_state():
    with _lock:
        return dict(_state)


_MEDIA_KEYS = {"toggle": 0xB3, "next": 0xB0, "prev": 0xB1}
_CONTROL_MEMORY = 900.0
_last_control = {"app": "", "key": "", "kind": "", "at": 0.0}


def _send_media_key(action):
    """System media key fallback for builds that publish no media session."""
    if os.name != "nt":
        return False
    key = _MEDIA_KEYS.get(action)
    if not key:
        return False
    try:
        import ctypes
        user32 = ctypes.windll.user32
        user32.keybd_event(key, 0, 0, 0)
        time.sleep(0.06)
        user32.keybd_event(key, 0, 2, 0)
        return True
    except Exception:
        return False


def _state_has_track():
    state = get_state()
    return bool((state.get("title") or "").strip()
                or (state.get("app") or "").strip())


def control(action, lock_timeout=2.5):
    """Play/pause, previous or next on the player Melora is tracking.

    Players that expose transport controls through their Windows media session
    are controlled directly.  Some builds (NetEase 3.1.45 in my testing) play
    without publishing any media session at all; when there is no session to
    target, a system media key is sent instead.  The media-key fallback is
    skipped when another player's session is actively playing, so a keypress
    cannot silently control a different player.  Returns True when a command
    was delivered.
    Safe to call from a worker thread.
    """
    if action not in ("toggle", "next", "prev"):
        return False
    if os.name != "nt":
        return False
    try:
        import asyncio
    except Exception:
        return False
    if not _poll_lock.acquire(timeout=lock_timeout):
        return False
    try:
        result = asyncio.run(_control_async(action))
    except Exception:
        return False
    finally:
        _poll_lock.release()
    if not result:
        return False
    ok, app, key, kind = result
    if ok:
        with _lock:
            _last_control.update({"app": app or "", "key": key or "",
                                  "kind": kind or "", "at": time.monotonic()})
    return bool(ok)


def _session_playing(session):
    try:
        status = str(session.get_playback_info().playback_status)
        return "PLAYING" in status.upper() or status.strip() == "4"
    except Exception:
        return False


def _best_session(metas, app, key):
    """Pick the session matching the app and/or track; never guess."""
    app = (app or "").strip().lower()
    key = (key or "").strip()
    best = None
    best_score = 0
    for meta in metas:
        score = 0
        if app and meta["app"].lower() == app:
            score += 2
        if key and meta["key"] == key:
            score += 4
        if score > best_score:
            best_score = score
            best = meta
    return best


def _local_provider_alive(app):
    """Whether a local-only player (no SMTC session) still reports a sample."""
    low = (app or "").strip().lower()
    if not low:
        return False
    try:
        import player_local
        if "cloudmusic" in low:
            return player_local.get_netease_position(6.0) is not None
        if "qqmusic" in low:
            return player_local.get_qq_progress(6.0) is not None
        if "kugou" in low:
            return player_local.get_kugou_progress(6.0) is not None
        if "kuwo" in low or "kwservice" in low:
            return player_local.get_kuwo_position(6.0) is not None
    except Exception:
        pass
    return False


async def _invoke_session(session, action):
    try:
        if action == "toggle":
            return bool(await session.try_toggle_play_pause_async())
        if action == "next":
            return bool(await session.try_skip_next_async())
        if action == "prev":
            return bool(await session.try_skip_previous_async())
    except Exception:
        pass
    return False


async def _control_async(action):
    try:
        import winsdk.windows.media.control as wmc
    except Exception:
        wmc = None
    sessions = []
    if wmc is not None:
        try:
            mgr = await wmc.GlobalSystemMediaTransportControlsSessionManager \
                .request_async()
            sessions = list(mgr.get_sessions())
        except Exception:
            sessions = []

    state = get_state()
    state_app = (state.get("app") or "").strip()
    state_key = (state.get("key") or "").strip()
    state_playing = bool(state.get("playing"))
    now = time.monotonic()
    last = dict(_last_control)
    last_fresh = bool(last.get("app")
                      and (now - float(last.get("at") or 0.0))
                      <= _CONTROL_MEMORY)

    metas = []
    for session in sessions:
        try:
            app = (session.source_app_user_model_id or "").strip()
        except Exception:
            app = ""
        key = ""
        try:
            props = await session.try_get_media_properties_async()
            key = ((getattr(props, "title", "") or "").strip()
                   + "|"
                   + (getattr(props, "artist", "") or "").strip())
            if key == "|":
                key = ""
        except Exception:
            pass
        metas.append({"session": session, "app": app, "key": key,
                      "playing": _session_playing(session)})
    any_playing = any(meta["playing"] for meta in metas)

    def key_result(app, key):
        if not (app or key):
            return None
        if not _send_media_key(action):
            return None
        return (True, app or "", key or "", "media_key")

    async def use(meta):
        ok = await _invoke_session(meta["session"], action)
        return (True, meta["app"], meta["key"], "smtc") if ok else None

    if not sessions:
        # No media session at all: a system media key still reaches the
        # tracked local player (verified with NetEase 3.1.45).  Keep the
        # player we last controlled if it is still around; otherwise use the
        # player Melora is currently showing.
        if (last_fresh and last.get("kind") == "media_key"
                and _local_provider_alive(last.get("app"))):
            return key_result(last.get("app"), last.get("key"))
        if _state_has_track():
            return key_result(state_app, state_key)
        return None

    state_meta = _best_session(metas, state_app, state_key)
    if state_playing:
        if state_meta is not None:
            res = await use(state_meta)
            if res:
                return res
            # The matching session refused; a media key is safe only when
            # no other player is playing.
            if not any_playing:
                return key_result(state_app, state_key)
            return None
        # A local-only player is actually playing.  Send a media key only if
        # no other session is playing; paused sessions (QQ left open) do not
        # block it.  In testing the media key still reached playing NetEase
        # while QQ held a paused session.
        if not any_playing and state_app:
            return key_result(state_app, state_key)
        return None

    # Melora is showing a paused player.  Prefer the player we last
    # controlled: after pausing NetEase, another player's paused SMTC session
    # may become the "current" state, and Space should resume the player the
    # user was actually using, not start the other one.
    if last_fresh:
        if (last.get("kind") == "media_key"
                and _local_provider_alive(last.get("app"))
                and not any_playing):
            res = key_result(last.get("app"), last.get("key"))
            if res:
                return res
        if last.get("kind") == "smtc":
            meta = _best_session(metas, last.get("app"), last.get("key"))
            if meta is not None:
                res = await use(meta)
                if res:
                    return res
    if state_meta is not None:
        return await use(state_meta)
    if not any_playing and state_app:
        return key_result(state_app, state_key)
    return None


def start(on_change=None, interval=0.35):
    global _thread
    if _thread and _thread.is_alive():
        return
    try:
        import player_local
        player_local.start()
    except Exception:
        pass

    def loop():
        last_report = None
        while True:
            try:
                s = _poll_once(with_art=False)
            except Exception:
                s = None
            if s is not None:
                # Commit title/artist/position FIRST. Thumbnail I/O runs on
                # its own short-lived thread so a slow player thumbnail can
                # never stall metadata, position or lyric timing.
                key = s.get("key") or ""
                art = _get_art(key)
                s["art"] = art
                s["art_key"] = key if art else ""
                with _lock:
                    _state.update(s)
                # Only a real SMTC session can supply thumbnail bytes.
                # Window-title fallbacks have no artwork and spawning the
                # art thread for them just creates a second WinRT poll.
                if s.get("source") == "smtc" and key and art is None:
                    _start_art_fetch(key)
                if on_change is not None and s != last_report:
                    last_report = s
                    try:
                        on_change(dict(s))
                    except Exception:
                        pass
            time.sleep(interval)

    _thread = threading.Thread(target=loop, daemon=True,
                               name="smtc-watcher")
    _thread.start()


def _get_art(key):
    if not key:
        return None
    with _art_lock:
        return _art_cache.get(key)


def _start_art_fetch(key):
    """Fetch the player-provided album art once, off the metadata thread."""
    with _art_lock:
        if (key in _art_cache or key in _art_busy
                or _art_fail.get(key, 0.0) > time.time()):
            return
        _art_busy.add(key)

    def work():
        try:
            got = _poll_once(with_art=True)
            ok = False
            if (got and got.get("key") == key
                    and isinstance(got.get("art"), (bytes, bytearray))
                    and len(got["art"]) > 512):
                with _art_lock:
                    _art_cache[key] = bytes(got["art"])
                    _art_fail.pop(key, None)
                    while len(_art_cache) > 6:
                        _art_cache.pop(next(iter(_art_cache)))
                    ok = True
            if not ok:
                with _art_lock:
                    _art_fail[key] = time.time() + 30.0
        except Exception:
            pass
        finally:
            with _art_lock:
                _art_busy.discard(key)

    threading.Thread(target=work, daemon=True,
                     name="smtc-art").start()


async def _read_one(session, with_art=False):
    import datetime as _dt
    title = artist = app = ""
    playing = False
    pos = 0.0
    pos_age = 0.0
    duration = 0.0
    timeline_ok = False
    art = None
    try:
        info = await session.try_get_media_properties_async()
        title = (getattr(info, "title", "") or "") if info else ""
        artist = (getattr(info, "artist", "") or "") if info else ""
    except Exception:
        info = None
    try:
        app = session.source_app_user_model_id or ""
    except Exception:
        app = ""
    try:
        pi = session.get_playback_info()
        st = str(pi.playback_status)
        # winsdk may stringify the enum as "4" (Playing) or as the full
        # "<...PLAYING: 4>" text — handle both.
        playing = "PLAYING" in st.upper() or st.strip() == "4"
    except Exception:
        pass
    try:
        tl = session.get_timeline_properties()
        if tl is not None:
            pos = float(tl.position.total_seconds())
            try:
                start_s = float(tl.start_time.total_seconds())
                end_s = float(tl.end_time.total_seconds())
                d = end_s - start_s
                if 20.0 <= d <= 3600.0:
                    duration = d
            except Exception:
                duration = 0.0
            try:
                lu = tl.last_updated_time
                lu_dt = getattr(lu, "datetime", lu)
                if lu_dt.tzinfo is None:
                    lu_dt = lu_dt.replace(tzinfo=_dt.timezone.utc)
                age = (_dt.datetime.now(_dt.timezone.utc) - lu_dt) \
                    .total_seconds()
                if 0.0 <= age <= 7200.0:
                    pos_age = float(age)
                    if duration > 0.0:
                        timeline_ok = True
            except Exception:
                pos_age = 0.0
    except Exception:
        pos = 0.0
    if with_art and info is not None:
        try:
            stream_ref = info.thumbnail
            if stream_ref is not None:
                stream = await stream_ref.open_read_async()
                size = int(stream.size)
                if 0 < size <= 2 * 1024 * 1024:
                    from winsdk.windows.storage.streams import Buffer
                    buf = Buffer(size)
                    await stream.read_async(buf, size, 0)
                    raw = bytes(buf)
                    if len(raw) > 512:
                        art = raw
        except Exception:
            art = None
    return {"title": title, "artist": artist, "playing": playing,
            "pos": pos, "pos_age": pos_age, "app": app,
            "key": (title.strip() + "|" + artist.strip()), "art": art,
            "art_key": ((title.strip() + "|" + artist.strip())
                        if art else ""), "duration": duration,
            "timeline_ok": timeline_ok, "seek_seq": 0}


def _poll_once(with_art=False):
    # Windows media sessions are polled from both the metadata watcher and
    # its short-lived artwork worker.  Keep those WinRT/asyncio calls strictly
    # serial: concurrent asyncio.run() loops against winsdk can race while
    # Python's GC is collecting their wrapper objects.
    with _poll_lock:
        return _poll_once_unlocked(with_art)


def _poll_once_unlocked(with_art=False):
    """Poll all media sessions and pick the best one."""
    import asyncio
    try:
        import winsdk.windows.media.control as wmc
    except Exception:
        wmc = None

    async def go():
        if wmc is None:
            return None
        mgr = await wmc.GlobalSystemMediaTransportControlsSessionManager \
            .request_async()
        sessions = list(mgr.get_sessions())
        best = None
        best_score = -1.0
        for s in sessions:
            try:
                st = await _read_one(s, with_art=with_art)
            except Exception:
                continue
            score = 0.0
            key = st["key"]
            if st["title"].strip():
                score += 2.0
            if st["playing"]:
                score += 3.0
            if key and key == _state.get("key"):
                score += 0.6        # hysteresis: don't flip-flop players
            if "cloudmusic" in (st["app"] or "").lower():
                score += 1.0
            if score > best_score:
                best_score = score
                best = st
        return best

    best = None
    try:
        best = asyncio.run(go())
    except Exception:
        best = None
    # A paused SMTC session from one player must not hide a different local
    # player that is actually playing (e.g. QQ left open while Kuwo is playing).
    # Only an actively playing SMTC session outranks a playing local clock.
    local_playing = _playing_local_provider()
    windows = None
    smtc_playing = bool(best and best.get("playing")
                        and (best.get("title") or "").strip())
    if local_playing and not smtc_playing:
        windows = _poll_windows_all()
        chosen = next((win for win in windows
                       if _provider_for_app(win.get("app")) == local_playing),
                      None)
        if chosen is None:
            # The player may be minimized or hidden to the tray. Reuse its
            # last metadata while the live local clock keeps the position.
            chosen = _cached_state_for_provider(local_playing)
        if chosen is not None:
            return _enrich_local(chosen)
    if best is not None and best.get("title", "").strip():
        best["sampled_at"] = time.monotonic()
        best["source"] = "smtc"
        return _enrich_local(best)
    # Some NetEase/QQ versions expose no SMTC session at all (0 sessions),
    # while their main window title still carries "Song - Artist". This
    # fallback keeps title/artist/lyrics/cover working in that case.
    if windows is None:
        windows = _poll_windows_all()
    if windows:
        return _enrich_local(windows[0])
    return {"title": "", "artist": "", "playing": False,
            "pos": 0.0, "pos_age": 0.0, "app": "", "key": "",
            "art": None, "art_key": "", "duration": 0.0,
            "sampled_at": time.monotonic(), "source": "",
            "timeline_ok": False, "seek_seq": 0}


def _enrich_local(state):
    """Fill missing timeline/playing data from read-only local probes.

    KuGou's SMTC session carries the artwork and song but its timeline can
    stay at 0:00 forever.  Kuwo often has no SMTC session at all.  NetEase
    may have no usable timeline either.  A compact probe module supplies a
    real clock for those players and leaves all other sessions untouched.
    """
    global _local_key, _local_key_at
    if not state or not (state.get("title") or "").strip():
        return state
    try:
        import player_local
    except Exception:
        return state
    key = str(state.get("key") or "")
    now = time.monotonic()
    if key != _local_key:
        _local_key = key
        _local_key_at = now
    app = str(state.get("app") or "").lower()
    # Avoid attaching the previous track's position during a song switch.
    settled = now - _local_key_at >= 0.7
    if "kugou" in app and settled:
        data = player_local.get_kugou_progress(1.2)
        if data and 3.0 <= float(data.get("duration") or 0.0) <= 7200.0:
            state.update(pos=float(data["pos"]),
                         duration=float(data["duration"]),
                         pos_age=0.0,
                         sampled_at=float(data["ts"]),
                         timeline_ok=True,
                         seek_seq=int(data.get("seek_seq") or 0))
            if state.get("source") == "window":
                state["source"] = "local"
                state["playing"] = bool(data.get("playing"))
        return state
    if ("cloudmusic" in app or "netease" in app) and settled:
        # NetEase 3.x's built-in SMTC wrapper has no usable timeline on some
        # builds (the tested 3.1.45.205680 exposes no session at all until
        # playback starts, and window-title fallback has no position).  Use
        # the read-only engine clock whenever it is fresh, even if a minimal
        # SMTC session supplied the metadata.
        data = player_local.get_netease_position(1.2)
        if data:
            try:
                pos = float(data.get("pos"))
            except Exception:
                pos = -1.0
            if 0.0 <= pos <= 24.0 * 3600.0:
                state.update(pos=pos, pos_age=0.0,
                             sampled_at=float(data["ts"]),
                             timeline_ok=True,
                             seek_seq=int(data.get("seek_seq") or 0))
                if state.get("source") == "window":
                    state["source"] = "local"
                    state["playing"] = bool(data.get("playing"))
                return state
        return state
    if "qqmusic" in app and settled and not state.get("timeline_ok"):
        # QQ normally has a complete SMTC timeline while playing.  Some
        # builds expose only title/play-state there; the visible window still
        # has "mm:ss / mm:ss" labels, which are enough to fill the clock.
        data = player_local.get_qq_progress(1.2)
        if data:
            try:
                pos = float(data.get("pos"))
                duration = float(data.get("duration") or 0.0)
            except Exception:
                pos, duration = -1.0, 0.0
            if (0.0 <= pos <= 24.0 * 3600.0
                    and 3.0 <= duration <= 7200.0):
                if state.get("source") == "smtc":
                    # Keep SMTC's immediate pause/resume flag, but replace
                    # its missing/useless timeline with the visible times.
                    state.update(pos=pos, duration=duration, pos_age=0.0,
                                 sampled_at=float(data["ts"]),
                                 timeline_ok=True,
                                 seek_seq=int(data.get("seek_seq") or 0))
                elif data.get("playing"):
                    state.update(pos=pos, duration=duration, pos_age=0.0,
                                 sampled_at=float(data["ts"]),
                                 timeline_ok=True,
                                 seek_seq=int(data.get("seek_seq") or 0),
                                 playing=True, source="local")
        return state
    if ("kwmusic" in app or "kuwo" in app) and settled:
        data = player_local.get_kuwo_position(1.2)
        if data and 3.0 <= float(data.get("duration") or 0.0) <= 7200.0:
            state.update(pos=float(data["pos"]),
                         duration=float(data["duration"]),
                         pos_age=0.0,
                         sampled_at=float(data["ts"]),
                         timeline_ok=True,
                         seek_seq=int(data.get("seek_seq") or 0),
                         playing=bool(data.get("playing")),
                         source="local")
    return state


def _provider_for_app(app):
    """Map a player's process/app id to its local read-only clock provider."""
    low = (app or "").lower()
    if "kugou" in low:
        return "kugou"
    if "kwmusic" in low or "kuwo" in low:
        return "kuwo"
    if "cloudmusic" in low or "netease" in low:
        return "netease"
    if "qqmusic" in low:
        return "qq"
    return ""


def _playing_local_provider():
    """Return the local provider that is currently advancing, if any."""
    try:
        import player_local
    except Exception:
        return ""
    active = []
    getters = (("netease", player_local.get_netease_position),
               ("kugou", player_local.get_kugou_progress),
               ("kuwo", player_local.get_kuwo_position),
               ("qq", player_local.get_qq_progress))
    for name, getter in getters:
        try:
            data = getter(1.2)
        except Exception:
            data = None
        if not data or not data.get("playing"):
            continue
        try:
            pos = float(data.get("pos"))
            ts = float(data.get("ts") or 0.0)
        except Exception:
            continue
        if 0.0 <= pos <= 24.0 * 3600.0:
            active.append((ts, name))
    if not active:
        return ""
    try:
        current = _provider_for_app(_state.get("app") or "")
    except Exception:
        current = ""
    active.sort(reverse=True)
    # Keep the current player when two local clocks are both advancing.
    for _ts, name in active:
        if name == current:
            return name
    return active[0][1]


def _cached_state_for_provider(provider):
    """Reuse the last metadata for a playing local player that has no window."""
    with _lock:
        st = dict(_state)
    if not (st.get("title") or "").strip():
        return None
    if _provider_for_app(st.get("app")) != provider:
        return None
    st["sampled_at"] = time.monotonic()
    st["source"] = "local"
    st["timeline_ok"] = False
    st["pos"] = 0.0
    st["pos_age"] = 0.0
    st["seek_seq"] = 0
    st["playing"] = True
    return st


_WIN_SUFFIX_RE = re.compile(
    r"\s*(?:[-–—|｜]\s*)?(?:网易云音乐|NetEase Cloud Music|QQ音乐|"
    r"QQ Music|酷狗音乐|酷我音乐|Spotify|Apple Music|Amazon Music|"
    r"YouTube Music|TIDAL|Deezer)\s*$",
    re.IGNORECASE)
_WIN_LEAD_RE = re.compile(
    r"^\s*(?:正在播放|now\s*playing|▶|▷|►|●)\s*[:：]?\s*", re.IGNORECASE)
_WIN_PREFIX_RE = re.compile(
    r"^\s*[-–—|｜]?\s*(?:网易云音乐|QQ音乐|QQ Music|酷狗音乐|酷我音乐|"
    r"Spotify|Apple Music|Amazon Music)\s+", re.IGNORECASE)
_WIN_SPLIT_RE = re.compile(r"\s+[-–—|｜]\s+|\s+[·•]\s+")
_WIN_TIGHT_SPLIT_RE = re.compile(r"[-–—|｜]")
_PLAYER_SCORES = (
    ("cloudmusic", 7), ("netease", 7), ("yesplaymusic", 6),
    ("qqmusic", 6), ("qq music", 6), ("lx-music", 6), ("listen1", 6),
    ("kugou", 6), ("kuwo", 6), ("kwmusic", 6), ("spotify", 6),
    ("applemusic", 6), ("apple music", 6), ("amazon", 6),
    ("amazon music", 6), ("tidal", 4), ("deezer", 4), ("musicbee", 4),
    ("foobar2000", 4), ("aimp", 4), ("potplayer", 4),
    ("apple", 3), ("music.ui", 4), ("wmplayer", 4),
    ("soda", 4), ("douyin", 3),
)


def _player_score(proc_name):
    low = (proc_name or "").lower()
    for key, score in _PLAYER_SCORES:
        if key in low:
            return score
    return 0


def _parse_window_title(raw):
    title = _WIN_LEAD_RE.sub("", str(raw or "")).strip()
    for _ in range(2):
        t2 = _WIN_SUFFIX_RE.sub("", title).strip()
        if t2 == title:
            break
        title = t2
    if not title:
        return "", ""
    prefix = _WIN_PREFIX_RE.match(title)
    if prefix:
        title = title[prefix.end():].strip()
    m = _WIN_SPLIT_RE.search(title)
    if not m:
        # Chinese clients such as Kuwo often omit spaces around the dash:
        # "Song-Artist-酷我音乐" -> "Song-Artist".  Use the last tight
        # delimiter so titles that themselves contain a hyphen survive.
        tight = list(_WIN_TIGHT_SPLIT_RE.finditer(title))
        if tight:
            m = tight[-1]
    if m:
        song = title[:m.start()].strip()
        artist = title[m.end():].strip()
        return (song or title), artist
    return title, ""


def _poll_windows_all():
    """All visible music-player window candidates, best first."""
    try:
        import win32gui
        import win32process
        import player_local
    except Exception:
        return []
    try:
        names = {pid: name for pid, _parent, name
                 in player_local._toolhelp_process_table()}
    except Exception:
        names = {}
    candidates = []

    def visit(hwnd, _):
        try:
            if not win32gui.IsWindowVisible(hwnd):
                return True
            title = win32gui.GetWindowText(hwnd).strip()
            if (not title or len(title) > 140
                    or title.startswith("桌面歌词")
                    or title in ("Amazon Music Setup", "Spotify Installer",
                                 "Melora")
                    or title in ("Music Viz", "Music Visualizer",
                                 "Silk Contour", "Program Manager")):
                return True
            _thread, pid = win32process.GetWindowThreadProcessId(hwnd)
            if not pid:
                return True
            name = names.get(pid)
            if not name:
                return True
            score = _player_score(name)
            if score <= 0:
                return True
            # avoid tiny tooltip/tray windows that borrow a player process
            song, artist = _parse_window_title(title)
            if not song:
                return True
            cand_score = score
            if artist:
                cand_score += 2
            if name.lower() == "cloudmusic":
                cand_score += 2
            if title == (_state.get("title", "") + " - " + _state.get("artist", "")
                         if _state.get("artist") else ""):
                cand_score += 0.5
            candidates.append((cand_score, title, name, song, artist))
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(visit, None)
    except Exception:
        return []
    if not candidates:
        return []
    candidates.sort(key=lambda c: (-c[0], -len(c[1])))
    out = []
    for _score, title, name, song, artist in candidates:
        if "kugou" in (name or "").lower() and artist:
            # KuGou's taskbar/minimized title uses "Artist - Title - 酷狗音乐",
            # the opposite of the title-first convention used by most players.
            song, artist = artist, song
        now = time.monotonic()
        out.append({"title": song, "artist": artist, "playing": False,
                    "pos": 0.0, "pos_age": 0.0, "app": name,
                    "key": song.strip() + "|" + artist.strip(),
                    "art": None, "art_key": "", "duration": 0.0,
                    "sampled_at": now, "source": "window",
                    "timeline_ok": False, "seek_seq": 0})
    return out


def _poll_windows():
    """Metadata fallback from the best visible music-player window title."""
    wins = _poll_windows_all()
    return wins[0] if wins else None
