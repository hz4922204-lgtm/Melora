# -*- coding: utf-8 -*-
"""Sanitised diagnostics shared by Settings → Diagnostics and ``--probe``.

The payload contains versions, player state, local clock snapshots, a safe
configuration summary and cache counts.  It never contains lyric text, cover
bytes, tokens or other secrets; :func:`sanitize` also strips common secret
keys defensively.
"""
import os
import platform
import sys
import time

_SECRET_WORDS = ("token", "password", "secret", "authorization", "cookie",
                 "oauth")
_MAX_STRING = 600
_MAX_ITEMS = 200


def _is_secret_key(key):
    low = str(key).lower()
    return any(word in low for word in _SECRET_WORDS)


def sanitize(value, depth=0):
    """Return a JSON-safe copy with bytes summarised and secret keys dropped."""
    if depth > 7:
        return "<depth limit>"
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if _is_secret_key(key):
                continue
            out[str(key)] = sanitize(item, depth + 1)
        return out
    if isinstance(value, (list, tuple, set)):
        items = list(value)
        return [sanitize(item, depth + 1) for item in items[:_MAX_ITEMS]]
    if isinstance(value, (bytes, bytearray, memoryview)):
        return "<%d bytes>" % len(bytes(value))
    if isinstance(value, bool) or value is None or isinstance(
            value, (int, float)):
        return value
    if isinstance(value, str):
        if len(value) <= _MAX_STRING:
            return value
        return value[:_MAX_STRING] + "…"
    return str(value)[:_MAX_STRING]


def summarize_config(config):
    """Only the safe, user-facing settings; no paths or credential fields."""
    config = config or {}
    out = {}
    gains = config.get("gains")
    if isinstance(gains, dict):
        clean = {}
        for key, value in gains.items():
            try:
                clean[str(key)] = round(float(value), 3)
            except (TypeError, ValueError):
                continue
        out["gains"] = clean
    for key in ("audio_device", "low_power", "output_latency_ms",
                "lyric_sources", "record_resolution", "record_audio"):
        if key in config:
            out[key] = sanitize(config[key])
    return out


def collect_diagnostics(version, base_dir, smtc=None, local=None, ui=None,
                        config=None, tokens=None, extra=None, now=None):
    """Build the probe/export payload.

    ``tokens`` maps provider names to booleans only (never token values).
    ``ui`` is a window-level snapshot supplied by the running GUI.
    """
    if now is None:
        now = time.time()
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
    return {
        "time": stamp,
        "version": str(version or ""),
        "platform": {
            "system": platform.platform(),
            "python": sys.version.split()[0],
        },
        "base_dir": str(base_dir or ""),
        "ui": sanitize(ui or {}),
        "smtc": sanitize(smtc or {}),
        "local": sanitize(local or {}),
        "config": summarize_config(config or {}),
        "tokens": {str(k): bool(v) for k, v in (tokens or {}).items()},
        "extra": sanitize(extra or {}),
    }


def _num(value, default=0.0):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number or number in (float("inf"), float("-inf")):
        return default
    return number


def format_summary(payload, lang=None):
    """Compact human-readable text for the Settings diagnostics panel."""
    if lang is None:
        try:
            from i18n import get_language
            lang = get_language()
        except Exception:
            lang = "en"
    zh = str(lang or "en").lower().startswith("zh")

    def L(zh_text, en_text):
        return zh_text if zh else en_text

    payload = payload or {}
    smtc = payload.get("smtc") or {}
    ui = payload.get("ui") or {}
    config = payload.get("config") or {}
    local = payload.get("local") or {}
    platform_info = payload.get("platform") or {}

    lines = [
        "%s: %s · %s: %s" % (
            L("版本", "Version"), payload.get("version") or "?",
            L("生成时间", "Generated"), payload.get("time") or "?"),
        "%s: %s" % (L("平台", "Platform"),
                    platform_info.get("system") or "?"),
    ]
    title = str(smtc.get("title") or ui.get("title") or "").strip()
    artist = str(smtc.get("artist") or ui.get("artist") or "").strip()
    if title:
        lines.append("%s: %s%s" % (
            L("曲目", "Track"), title, (" — " + artist) if artist else ""))
        playing = bool(smtc.get("playing", ui.get("playing")))
        pos = _num(smtc.get("pos"), _num(ui.get("pos_sec")))
        lines.append("%s: %s · %s · %s=%s · %s=%.1fs" % (
            L("播放器", "Player"),
            smtc.get("app") or ui.get("app") or "?",
            L("播放中", "playing") if playing else L("已暂停", "paused"),
            L("来源", "source"), smtc.get("source") or "?",
            L("位置", "position"), pos))
    else:
        lines.append(L("曲目: 未检测到正在播放的媒体",
                       "Track: no active media session detected"))
    if "lyric_lines" in ui:
        lines.append("%s: %s %s · %s=%s · %s=%+.2fs · %s=%.0fms" % (
            L("歌词", "Lyrics"), ui.get("lyric_lines"), L("行", "lines"),
            L("当前行", "line"), ui.get("lyric_idx"),
            L("单曲偏移", "song offset"),
            _num(ui.get("lyric_offset")),
            L("全局延迟", "global delay"),
            _num(config.get("output_latency_ms"))))
    parts = []
    for name in ("netease", "kugou", "kuwo", "qq"):
        item = local.get(name)
        if isinstance(item, dict) and item.get("pos") is not None:
            parts.append("%s=%.1fs (%s)" % (
                name, _num(item.get("pos")),
                "play" if item.get("play") else "pause"))
        else:
            parts.append("%s=—" % name)
    lines.append("%s: %s" % (L("本地时钟", "Local clocks"),
                             " · ".join(parts)))
    lines.append("%s: %s=%s · %s=%s" % (
        L("音频", "Audio"), L("设备", "device"),
        config.get("audio_device") or L("系统默认", "system default"),
        L("低功耗", "low power"),
        "on" if config.get("low_power") else "off"))
    sources = config.get("lyric_sources") or []
    lines.append("%s: %s=%s" % (
        L("配置", "Config"), L("歌词源", "lyric sources"),
        ",".join(str(x) for x in sources) or "—"))
    extra = payload.get("extra") or {}
    if "lyric_cache_files" in extra:
        lines.append("%s: %s %s" % (
            L("歌词缓存", "Lyric cache"), extra.get("lyric_cache_files"),
            L("个文件", "files")))
    recording = extra.get("recording")
    if isinstance(recording, dict):
        lines.append("%s: %s · %s×%s · %s=%s" % (
            L("录屏", "Recording"),
            recording.get("state") or "?",
            recording.get("target_w") or "?",
            recording.get("target_h") or "?",
            L("系统声音", "system audio"),
            "on" if recording.get("audio") else "off"))
    tokens = payload.get("tokens") or {}
    if tokens:
        lines.append("%s: %s" % (
            L("令牌", "Tokens"),
            " · ".join("%s=%s" % (k, "set" if v else "unset")
                       for k, v in sorted(tokens.items()))))
    return "\n".join(lines)


def save_json(payload, path):
    """Atomically write a diagnostics payload (UTF-8, indented)."""
    path = os.path.abspath(path)
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json_dump(payload, handle)
    os.replace(tmp, path)
    return path


def json_dump(payload, handle):
    import json
    json.dump(payload, handle, ensure_ascii=False, indent=2)
