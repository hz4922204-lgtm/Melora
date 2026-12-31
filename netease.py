# -*- coding: utf-8 -*-
"""Lyrics + album art resolver for Melora.

Matching pipeline (cheap and reliable first):
  1. clean the player's metadata ("Song - Artist", site suffixes, MV tags...)
  2. NetEase cloudsearch (limit=100, strict title/artist/duration scoring)
  3. lyrics fallback: LRCLIB -> QQ Music
  4. cover: the active player's own catalogue (NetEase / QQ Music / Kugou /
     Kuwo), or the player's SMTC thumbnail in the GUI.  Never race
     catalogues: the same recording can have different artwork on each.
  5. everything is cached on disk under lrc_cache/ and every fetch is
     optional/timeout-bounded so a slow network never blocks the visualizer
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import socket
import sys
import threading
import time
import ipaddress
import unicodedata
import urllib.parse
import urllib.request
import base64
import zlib
import xml.etree.ElementTree as ET
from i18n import tr

BASE_DIR = (os.path.dirname(os.path.abspath(sys.executable))
            if getattr(sys, "frozen", False)
            else os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(BASE_DIR, "lrc_cache")
COVER_DIR = os.path.join(CACHE_DIR, "covers")
os.makedirs(COVER_DIR, exist_ok=True)

API_TIMEOUT = 4.0
COVER_TIMEOUT = 5.0
MISS_COOLDOWN = 300.0
SEARCH_COOLDOWN = 25.0
CACHE_VERSION = 15

PROVIDERS = (
    {"id": "netease", "name": "网易云音乐", "name_en": "NetEase Cloud Music",
     "detail": "逐字 YRC；无逐字时用 LRC；令牌可选",
     "detail_en": "YRC word timing, LRC fallback; token optional"},
    {"id": "kugou", "name": "酷狗音乐", "name_en": "Kugou Music",
     "detail": "逐字 KRC；已有逐字时优先",
     "detail_en": "KRC word timing; preferred when available"},
    {"id": "kuwo", "name": "酷我音乐", "name_en": "Kuwo Music",
     "detail": "同步 LRC", "detail_en": "Synced LRC"},
    {"id": "qq", "name": "QQ 音乐", "name_en": "QQ Music",
     "detail": "同步 LRC", "detail_en": "Synced LRC, AMLL upgrade"},
    {"id": "lrclib", "name": "LRCLIB", "name_en": "LRCLIB",
     "detail": "国际曲库；同步 LRC",
     "detail_en": "International catalogue; synced LRC"},
    {"id": "spotify", "name": "Spotify", "name_en": "Spotify",
     "detail": "Web 接口；不可用时回退 LRCLIB",
     "detail_en": "Web player API, falls back to LRCLIB"},
    {"id": "apple", "name": "Apple Music", "name_en": "Apple Music",
     "detail": "iTunes 目录 + TTML 代理；回退 LRCLIB",
     "detail_en": "iTunes catalogue + TTML proxy, LRCLIB fallback"},
    {"id": "amazon", "name": "Amazon Music", "name_en": "Amazon Music",
     "detail": "播放器识别；歌词回退 LRCLIB",
     "detail_en": "Player detection; LRCLIB fallback"},
)
_PROVIDER_IDS = tuple(p["id"] for p in PROVIDERS)
_enabled_providers = ["netease", "kugou", "kuwo", "qq", "lrclib",
                      "spotify", "apple", "amazon"]

_TOKEN = None
_TOKEN_FILES = [
    os.path.join(BASE_DIR, "网易云API.txt"),
]

_entries = {}
_mem_search = {}
_mem_lyrics = {}
_mem_cover = {}
_candidate = {}
_negative_until = {}
_lrclib_mem = {}
_qq_mem = {}
_kugou_mem = {}
_kuwo_mem = {}
_spotify_mem = {}
_apple_mem = {}
_spotify_token_cache = [0.0, ""]
_instrumental_ids = set()
_locks_guard = threading.Lock()
_key_locks = {}
_global_until = 0.0
_last_resolved = None
_last_status = "ok"

_VERSION_WORDS = (
    "伴奏", "纯音乐", "instrumental", "karaoke", "remix", "dj",
    "女声", "男声", "翻唱", "cover", "钢琴版", "吉他版", "8bit",
    "现场", "live", "加速", "降调", "升调", "0.8x", "1.2x", "0.9x",
    "片段", "铃声", "完整版", "翻自", "原唱", "demo",
    "slowed", "sped up", "speed up", "nightcore", "降速", "慢速",
)
# 这些版本标记会改变曲目本身（有无歌词、速度、调性）。查询里带不带它们
# 都必须是严格一致，绝不能拿慢放/人声版去补原版/伴奏版的歌词与封面。
_HARD_VERSION_WORDS = (
    "instrumental", "伴奏", "纯音乐", "純音樂", "karaoke", "卡拉ok",
    "off vocal", "off-vocal", "slowed", "sped up", "speed up",
    "nightcore", "降速", "慢速",
)
_CREDIT_WORDS = (
    "作词", "作詞", "作曲", "编曲", "編曲", "制作", "製作", "监制", "監製",
    "录音", "錄音", "混音", "母带", "母帶", "出品", "发行", "發行",
    "企划", "企劃", "统筹", "統籌", "和声", "和聲", "合声", "吉他",
    "贝斯", "貝斯", "鼓", "弦乐", "弦樂", "钢琴", "鋼琴", "管乐", "管樂",
    "人声", "人聲", "后期", "後期", "封面", "摄影", "攝影", "导演", "導演",
    "歌词", "歌詞", "配唱", "声乐", "聲樂", "op", "sp", "producer",
    "composer", "lyricist", "arranger", "mixing", "mastering", "recording",
    "guitar", "bass", "drum", "strings", "piano", "vocal", "artwork",
)
_LRC_TAG_RE = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
_YRC_LINE_RE = re.compile(r"^\[(\d+),(\d+)\](.*)$")
_YRC_WORD_RE = re.compile(r"\((\d+),(\d+),\d+\)([^\(]*)")
_LRC_META_RE = re.compile(
    r"^\[(offset|ar|ti|al|by|length|re|ve)\s*:\s*([^\]]*)\]$", re.IGNORECASE)
_SITE_SUFFIX_RE = re.compile(
    r"\s*(?:[-–—|｜]\s*)?(?:网易云音乐|网抑云音乐|QQ音乐|qq音乐|酷狗音乐|"
    r"酷我音乐|汽水音乐|Spotify|Apple Music|YouTube Music|YouTube|"
    r"哔哩哔哩|bilibili)\s*$", re.IGNORECASE)
_TITLE_DECOR_RE = re.compile(
    r"\s*[\(\[（【]\s*(?:official\s*(?:music\s*)?video|official\s*audio|"
    r"lyric(?:s)?\s*video|lyrics?|m/?v|music\s*video|audio|visualizer|"
    r"hd|hq|4k|高音质|无损|高清|官方版?|官方mv|完整版)\s*[\)\]）】]\s*$",
    re.IGNORECASE)
_LEAD_DECOR_RE = re.compile(
    r"^\s*(?:正在播放|now\s*playing|▶|▷|►|●|▪)\s*[:：]?\s*", re.IGNORECASE)
_TRACK_NO_RE = re.compile(r"^\s*\d{1,3}\s*[\.\-、\)]\s*")
_TITLE_SPLIT_RE = re.compile(r"\s+[-–—|｜]\s+")
_LRC_HEADER_RE = re.compile(
    r"^[^，。！？!?]{1,30}\s*[-–—]\s*[^，。！？!?]{1,30}\s*"
    r"[\(（][A-Za-z0-9 .&'\-]+[\)）]\s*$")
_INSTRUMENTAL_HINTS = (
    "此歌曲为没有填词", "此歌曲為沒有填詞", "没有填词的纯音乐",
    "沒有填詞的純音樂", "纯音乐，请欣赏", "純音樂，請欣賞",
    "纯音乐 请欣赏", "乐器演奏", "樂器演奏", "暂无歌词", "暫無歌詞",
    "instrumental", "no lyrics",
)
_INSTRUMENTAL_TITLE_HINTS = (
    "instrumental", "纯音乐", "純音樂", "伴奏", "karaoke", "卡拉ok",
    "off vocal", "off-vocal", "no vocals", "无人声", "無人聲",
)


class _RateLimited(Exception):
    pass


class _FetchError(Exception):
    pass


# ------------------------------------------------------------------ token --
def _load_token():
    global _TOKEN
    if _TOKEN is not None:
        return _TOKEN
    _TOKEN = (os.environ.get("MELORA_NETEASE_TOKEN")
              or os.environ.get("SILKCONTOUR_NETEASE_TOKEN") or "").strip()
    if _TOKEN:
        return _TOKEN
    for path in _TOKEN_FILES:
        try:
            with open(path, "r", encoding="utf-8") as f:
                tok = f.read().strip()
            if tok:
                _TOKEN = tok
                break
        except Exception:
            continue
    return _TOKEN


def _reset_token_cache():
    global _TOKEN
    _TOKEN = None


def get_enabled_providers():
    return list(_enabled_providers)


def set_enabled_providers(ids):
    """Persist the caller's ordered selection (at least one source stays on)."""
    global _enabled_providers
    clean = []
    for pid in ids or []:
        if pid in _PROVIDER_IDS and pid not in clean:
            clean.append(pid)
    if not clean:
        clean = list(_PROVIDER_IDS)
    _enabled_providers = clean
    return list(clean)


def list_providers():
    enabled = set(_enabled_providers)
    return [{"id": p["id"],
             "name": tr(p["name"], p.get("name_en", p["name"])),
             "detail": tr(p["detail"], p.get("detail_en", p["detail"])),
             "enabled": p["id"] in enabled} for p in PROVIDERS]


def _source_enabled(source):
    return (not source) or (source in _enabled_providers)


def cover_source_for_app(app):
    """Map the active player's app id/process name to its cover catalogue."""
    low = str(app or "").strip().lower()
    if not low:
        return ""
    if "cloudmusic" in low or "netease" in low:
        return "netease"
    if "qqmusic" in low or low in ("qq", "qq.exe"):
        return "qq"
    if "kugou" in low:
        return "kugou"
    if "kwmusic" in low or "kuwo" in low:
        return "kuwo"
    return ""


def token_configured():
    return bool(_load_token())


def save_token(text):
    """Store a NetEase MUSIC_U token locally without committing it anywhere."""
    tok = str(text or "").strip()
    if tok.startswith("MUSIC_U="):
        tok = tok.split("=", 1)[1].strip()
    if len(tok) < 16 or len(tok) > 4096 or any(ch.isspace() for ch in tok):
        return False
    try:
        path = _TOKEN_FILES[0]
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(tok)
        os.replace(tmp, path)
        _reset_token_cache()
        return True
    except Exception:
        return False


def clear_token():
    try:
        path = _TOKEN_FILES[0]
        if os.path.exists(path):
            os.remove(path)
    except Exception:
        pass
    _reset_token_cache()


# --------------------------------------------------------------- helpers ---
def _norm(text):
    text = unicodedata.normalize("NFKC", str(text or "")).lower()
    return re.sub(r"[\s\-_/\\|·•'\"`.,，。!?！？:：;；()（）\[\]【】]+",
                  "", text)


_TITLE_ALIAS = str.maketrans({
    "鳥": "鸟", "詩": "诗", "夢": "梦", "愛": "爱", "風": "风",
    "雲": "云", "魚": "鱼", "淚": "泪", "戀": "恋", "聲": "声",
    "語": "语", "時": "时", "間": "间", "開": "开", "關": "关",
    "門": "门", "長": "长", "東": "东", "車": "车", "馬": "马",
    "見": "见", "這": "这", "裏": "里", "裡": "里", "為": "为",
    "與": "与", "從": "从", "來": "来", "對": "对", "會": "会",
    "說": "说", "讀": "读", "寫": "写", "聽": "听", "橋": "桥",
    "櫻": "樱", "葉": "叶", "の": "之",
})


def _title_norm(text):
    """Title-only normalisation: match common Traditional/Japanese variants."""
    return _norm(unicodedata.normalize(
        "NFKC", str(text or "")).translate(_TITLE_ALIAS))


def _strip_brackets(text):
    s = unicodedata.normalize("NFKC", str(text or ""))
    for _ in range(2):
        s = re.sub(r"[\(（\[【][^()（）\[\]【】]*[\)）\]】]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _is_instrumental_title(text):
    """标题明确写着纯音乐/伴奏/instrumental → 本曲没有歌词。"""
    low = unicodedata.normalize("NFKC", str(text or "")).lower()
    return any(w in low for w in _INSTRUMENTAL_TITLE_HINTS)


def _hard_versions(text):
    # 版本标记会改变曲目本身（有无歌词、速度、调性、现场编排）。查询里
    # 带不带它们都必须严格一致，否则别的版本会带来错位的 LRC 时间轴。
    low = unicodedata.normalize("NFKC", str(text or "")).lower()
    return frozenset(w for w in _VERSION_WORDS if w in low)


def _clean_common(text):
    s = unicodedata.normalize("NFKC", str(text or ""))
    s = s.replace("\u200b", "").replace("\ufeff", "").replace("\u200e", "")
    s = re.sub(r"[\x00-\x1f\x7f]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = _LEAD_DECOR_RE.sub("", s).strip()
    for _ in range(3):
        s2 = _SITE_SUFFIX_RE.sub("", s).strip()
        if s2 == s:
            break
        s = s2
    return s


def _clean_title(raw):
    s = _clean_common(raw)
    # outer wrappers 《晴天》 / 「晴天」 / "晴天"
    for l, r in (("《", "》"), ("「", "」"), ("『", "』"), ("“", "”"),
                 ('"', '"'), ("'", "'")):
        if len(s) > 2 and s.startswith(l) and s.endswith(r):
            inner = s[len(l):-len(r)].strip()
            if inner:
                s = inner
    s = _TRACK_NO_RE.sub("", s, count=1).strip() if len(s) > 3 else s
    # strip only *UI decorations*, never version words such as Live / 伴奏
    prev = None
    while prev != s:
        prev = s
        s = _TITLE_DECOR_RE.sub("", s).strip()
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _clean_artist(raw):
    s = _clean_common(raw)
    s = re.sub(r"^(?:by|演唱|歌手)\s*[:：]?\s*", "", s,
               flags=re.IGNORECASE).strip()
    return s


def _title_parts(title):
    """Split 'A - B' metadata into (left, right) once, if plausible."""
    m = _TITLE_SPLIT_RE.search(title or "")
    if not m:
        return None
    left = title[:m.start()].strip()
    right = title[m.end():].strip()
    if left and right:
        return left, right
    return None


def _norm_artist_set(artist):
    s = unicodedata.normalize("NFKC", str(artist or "")).lower()
    parts = re.split(r"\s*(?:/|&|,|，|、|;|；|\bfeat\.?\b|\bft\.?\b|\bx\b)\s*",
                     s)
    return [re.sub(r"[\s\-_'\"`.]+", "", p) for p in parts if p.strip()]


def _artist_related(candidate_artist, query_artist):
    """True when two artist credit strings plausibly name the same act."""
    if not candidate_artist or not query_artist:
        return False
    q = _norm_artist_set(query_artist)
    a = _norm_artist_set(candidate_artist)
    if not q or not a:
        return _norm(candidate_artist) == _norm(query_artist)
    for x in q:
        for y in a:
            if x == y:
                return True
            if len(x) >= 2 and len(y) >= 2 and (x in y or y in x):
                return True
    return False


def _query_pairs(title, artist=""):
    """Ordered metadata candidates for this player's title/artist fields."""
    title = _clean_title(title)
    artist = _clean_artist(artist)
    out = []

    def add(qt, qa):
        qt = (qt or "").strip()
        qa = (qa or "").strip()
        if not qt:
            return
        key = (_norm(qt), _norm(qa))
        if key[0] and key not in seen:
            seen.add(key)
            out.append((qt, qa))

    seen = set()
    parts = _title_parts(title)
    if artist:
        if parts:
            left, right = parts
            an = _norm(artist)
            if an and (_norm(right) in an or an in _norm(right)):
                add(left, artist)
            if an and (_norm(left) in an or an in _norm(left)):
                add(right, artist)
            add(left, right)
            add(right, left)
        add(title, artist)
        bare = _strip_brackets(title)
        if (bare and bare != title
                and _hard_versions(title) <= _hard_versions(bare)):
            add(bare, artist)
        # players sometimes swap title and artist in SMTC
        add(artist, title)
        add(title, "")
    else:
        if parts:
            add(parts[0], parts[1])
            add(parts[1], parts[0])
        add(title, "")
        bare = _strip_brackets(title)
        if (bare and bare != title
                and _hard_versions(title) <= _hard_versions(bare)):
            add(bare, "")
    if artist:
        # A known artist is never optional: dropping it would let a cover or
        # another artist's same-named track supply the lyrics and cover.
        out = [(qt, qa) for qt, qa in out if _artist_related(qa, artist)]
    return out or [(title, artist)]


def _split_title_artist(title, artist):
    pairs = _query_pairs(title, artist)
    return pairs[0]


def _cache_key(title, artist):
    return _norm(title) + "|" + _norm(artist)


def _cache_path(key):
    h = hashlib.sha1(key.encode("utf-8")).hexdigest()
    return os.path.join(CACHE_DIR, h + ".json")


def _key_lock(key):
    with _locks_guard:
        lk = _key_locks.get(key)
        if lk is None:
            lk = threading.RLock()
            _key_locks[key] = lk
        return lk


def _set_status(status):
    global _last_status
    _last_status = status


def _entry_get(key):
    with _locks_guard:
        ent = _entries.get(key)
    if ent is not None:
        return ent
    try:
        with open(_cache_path(key), "r", encoding="utf-8") as f:
            ent = json.load(f)
        if not isinstance(ent, dict) or ent.get("v") != CACHE_VERSION:
            ent = None
    except Exception:
        ent = None
    if ent is not None:
        with _locks_guard:
            _entries[key] = ent
    return ent


def _entry_save(key, **fields):
    with _locks_guard:
        ent = dict(_entries.get(key) or {})
        ent.update(fields)
        ent["v"] = CACHE_VERSION
        ent["key"] = key
        ent["ts"] = time.time()
        _entries[key] = ent
        target = _cache_path(key)
        tmp = target + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(ent, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, target)
        except Exception:
            try:
                os.remove(tmp)
            except Exception:
                pass
    return ent


def _entry_duration_ok(ent, duration):
    """Reject a cached lyric that belongs to a clearly different edit."""
    if not ent or not duration:
        return True
    try:
        stored = float(ent.get("duration") or 0.0)
        if stored <= 0:
            return False
        return abs(float(duration) - stored) <= 6.0
    except Exception:
        return True


def _cover_path(name):
    name = os.path.basename(str(name or ""))
    if not name:
        return None
    return os.path.join(COVER_DIR, name)


def _load_cover_file(name):
    path = _cover_path(name)
    if not path:
        return None
    try:
        with open(path, "rb") as f:
            data = f.read()
        return data or None
    except Exception:
        return None


def _save_cover_file(key, data, source=""):
    # One file per catalogue: NetEase / QQ / KuGou / KuWo can ship different
    # artwork for the same recording.
    tag = key + "|cover|" + str(source or "")
    name = hashlib.sha1(tag.encode("utf-8")).hexdigest() + ".img"
    path = _cover_path(name)
    try:
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
        return name
    except Exception:
        return None


def _looks_like_image(data):
    if not data or len(data) < 512 or len(data) > 4 * 1024 * 1024:
        return False
    return (data[:3] == b"\xff\xd8\xff"
            or data[:8] == b"\x89PNG\r\n\x1a\n"
            or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")
            or data[:2] == b"BM")


# ---------------------------------------------------------------- network --
def _json_url(url, timeout=API_TIMEOUT, headers=None):
    base_headers = {
        "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/124.0 Safari/537.36"),
        "Accept": "application/json, text/plain, */*",
    }
    if headers:
        base_headers.update(headers)
    req = urllib.request.Request(url, headers=base_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            payload = r.read(5 * 1024 * 1024)
    except Exception as exc:
        raise _FetchError(type(exc).__name__) from exc
    try:
        d = json.loads(payload.decode("utf-8", "ignore"))
    except Exception as exc:
        raise _FetchError("bad json") from exc
    if not isinstance(d, (dict, list)):
        raise _FetchError("bad payload")
    return d


def _request_json(url, timeout=API_TIMEOUT):
    global _global_until
    now = time.time()
    if now < _global_until:
        raise _RateLimited("cooling down")
    headers = {"Referer": "https://music.163.com/"}
    token = _load_token()
    if token:
        headers["Cookie"] = "MUSIC_U=" + token
    d = _json_url(url, timeout=timeout, headers=headers)
    if not isinstance(d, dict):
        raise _FetchError("bad payload")
    code = d.get("code")
    if code == 405 or code == 406:
        _global_until = time.time() + SEARCH_COOLDOWN
        raise _RateLimited("HTTP %s" % code)
    if code not in (200, None):
        raise _FetchError("api code %s" % code)
    return d


def _text_url(url, timeout=API_TIMEOUT, headers=None):
    base_headers = {
        "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/124.0 Safari/537.36"),
    }
    if headers:
        base_headers.update(headers)
    req = urllib.request.Request(url, headers=base_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(64 * 1024).decode("utf-8", "ignore").strip()
    except Exception as exc:
        raise _FetchError(type(exc).__name__) from exc


def _song_artists(song):
    artists = song.get("ar") or song.get("artists") or []
    return [str(a.get("name") or "") for a in artists if a.get("name")]


def _song_album_pic(song):
    al = song.get("al") or song.get("album") or {}
    return al.get("picUrl") or song.get("picUrl") or ""


def _song_duration(song):
    """Best-effort duration in seconds from any source's payload."""
    try:
        for key in ("duration", "interval"):
            v = song.get(key)
            if v is not None and float(v) > 0:
                return float(v)
        for key in ("dt", "trackTimeMillis"):
            v = song.get(key)
            if v is not None and float(v) > 0:
                return float(v) / 1000.0
    except Exception:
        pass
    return 0.0


def _match_title_score(song_name, query_title):
    s = _title_norm(song_name)
    q = _title_norm(query_title)
    if not q or not s:
        return None
    # 版本必须一一对应：instrumental / 伴奏 / slowed 等不能被省略，
    # 否则“纯音乐版”会命中同名的“人声版”，把别人的歌词贴过来。
    if _hard_versions(song_name) != _hard_versions(query_title):
        return None
    if s == q:
        base = 14.0
    else:
        sl = _title_norm(_strip_brackets(song_name))
        ql = _title_norm(_strip_brackets(query_title))
        if not sl or not ql:
            return None
        if sl == ql:
            base = 11.0
        else:
            # Prefix/substring matches are how "晴天" grabs "晴天娃娃" or a
            # cover medley.  Require the full title, modulo punctuation and
            # bracketed edition notes (already handled above).
            return None
    # karaoke / nightcore / remix penalty unless the listener asked for it
    low_name = str(song_name or "").lower()
    low_q = str(query_title or "").lower()
    for word in _VERSION_WORDS:
        w = word.lower()
        if w in low_name and w not in low_q:
            base -= 6.0
            break
    return base


def _artist_score(song_artists, query_artist):
    """None = no credible artist match; otherwise a numeric bonus."""
    if not query_artist:
        return 0.0
    q = _norm(query_artist)
    if not q:
        return 0.0
    arts = [_norm(a) for a in song_artists if a]
    joined = _norm("".join(song_artists))
    # Full credit line matches first (handles collaborative tracks where the
    # player reports "A/B" as the artist).
    if joined and joined == q:
        return 8.0
    if any(a == q for a in arts):
        # A player reporting exactly one artist should prefer the edition
        # credited to that artist alone over an unrequested collaboration.
        return 8.0 if len(arts) == 1 else 6.0
    if any(a and (a in q or q in a) for a in arts):
        return 4.5
    all_art = joined
    if all_art and (q in all_art or all_art in q):
        return 3.5
    q_tokens = [t for t in _norm_artist_set(query_artist) if len(t) >= 2]
    a_tokens = []
    for name in song_artists:
        a_tokens += [t for t in _norm_artist_set(name) if len(t) >= 2]
    if any(qt == at or qt in at or at in qt
           for qt in q_tokens for at in a_tokens):
        return 4.0
    return None


def _score_song(song, title, artist, duration=None):
    name = str(song.get("name") or "")
    t_score = _match_title_score(name, title)
    if t_score is None:
        return None
    artists = _song_artists(song)
    a_score = _artist_score(artists, artist)
    song_dur = _song_duration(song)
    dur_ok = False
    if duration and song_dur:
        diff = abs(float(duration) - song_dur)
        if diff > 6.0:
            return None                    # clearly another version / edit
        if diff <= 2.5:
            dur_ok = True
        elif diff <= 4.0:
            dur_ok = True
    if a_score is None:
        # e.g. "周杰伦" vs an international alias "Jay Chou": accept only
        # when the title is exact and the duration confirms the recording.
        if dur_ok and t_score >= 11.0:
            a_score = -1.0
        else:
            return None
    score = t_score + a_score
    # When the same recording exists as both a single and an album track,
    # prefer the album edition (the version most players show while browsing
    # the artist/album). This prevents an otherwise identical track from
    # grabbing the single cover art.
    try:
        al = song.get("al") or song.get("album") or {}
        al_name = str(al.get("name") or "").strip()
        if al_name:
            al_norm = _norm(al_name)
            low_al = al_name.lower()
            if (al_norm and al_norm != _norm(name)
                    and not any(k in low_al for k in (
                        "single", "live", "演唱会", "演唱會", "精选", "精選",
                        "合集", "原声", "原聲", "ost", "伴奏", "纯音乐",
                        "純音樂", "翻唱", "cover", "remix"))):
                score += 0.30
    except Exception:
        pass
    if duration and song_dur:
        diff = abs(float(duration) - song_dur)
        if diff <= 2.5:
            score += 2.5
        elif diff <= 4.0:
            score += 0.5
    try:
        score += float(song.get("pop") or 0) * 0.001
    except Exception:
        pass
    return score if score > 0 else None


def _search_raw(title, artist, duration=None):
    title = _clean_title(title)
    artist = _clean_artist(artist)
    if not title and not artist:
        return None
    # duration is part of the cache key so a second query with a known
    # duration can re-rank instead of reusing an ambiguous earlier result
    dur_key = int(round(float(duration))) if duration else 0
    key = f"{_norm(title)}|{_norm(artist)}|{dur_key}"
    cached = _mem_search.get(key)
    if cached is not None and time.time() - cached[0] < 600.0:
        return cached[1]
    q = urllib.parse.quote(f"{title} {artist}".strip())
    # limit=100 is important: originals can sit below many same-named covers.
    d = _request_json(
        f"https://music.163.com/api/cloudsearch/pc?s={q}&type=1&limit=100")
    songs = (d.get("result") or {}).get("songs") or []
    best, best_score = None, -1e9
    for s in songs:
        sc = _score_song(s, title, artist, duration)
        if sc is not None and sc > best_score:
            best, best_score = s, sc
    _mem_search[key] = (time.time(), best)
    return best


def _netease_find(title, artist, duration=None):
    try:
        return _search_raw(title, artist, duration)
    except Exception:
        return None


def search_song_detail(title, artist=""):
    """Public helper: (best matching song id, album cover url) or (None, None)."""
    for qt, qa in _query_pairs(title, artist)[:3]:
        song = _netease_find(qt, qa)
        if song:
            return song.get("id"), _song_album_pic(song)
    return None, None


def search_song(title, artist=""):
    return search_song_detail(title, artist)[0]


# --------------------------------------------------------------- lyrics ----
def _is_instrumental_text(text):
    """True for library notices such as '此歌曲为没有填词的纯音乐，请您欣赏'."""
    body = _LRC_TAG_RE.sub("", str(text or ""))
    body = _LRC_META_RE.sub("", body).strip()
    if not body or len(body) > 120:
        return False
    low = body.lower()
    return any(h in low for h in _INSTRUMENTAL_HINTS)


def _is_instrumental_line(lyric):
    low = str(lyric or "").strip().lower()
    if len(low) > 48:
        return False
    return any(h in low for h in _INSTRUMENTAL_HINTS)


def parse_lrc(text):
    """Parse LRC into sorted ``(time_seconds, line)`` tuples."""
    raw_text = str(text or "")
    if not raw_text.strip():
        return []
    offset_s = 0.0
    for m in _LRC_META_RE.finditer(raw_text):
        if m.group(1).lower() == "offset":
            try:
                offset_s = float(m.group(2).strip()) / 1000.0
            except Exception:
                offset_s = 0.0
    out = []
    seen = set()
    for raw in raw_text.splitlines():
        line = raw.strip()
        if not line or _LRC_META_RE.match(line):
            continue
        tags = list(_LRC_TAG_RE.finditer(line))
        if not tags:
            continue
        lyric = html.unescape(_LRC_TAG_RE.sub("", line)).strip()
        if not lyric or not re.search(r"[\w\u4e00-\u9fff]", lyric):
            continue
        if _is_instrumental_line(lyric):
            continue
        head = re.split(r"[:：]", lyric, maxsplit=1)
        if len(head) == 2:
            left = head[0].strip().lower()
            if ((len(left) == 1 and left in "词詞曲编編")
                    or (len(left) <= 16
                        and any(w in left for w in _CREDIT_WORDS))):
                continue
        for tag in tags:
            mm, ss, frac = tag.groups()
            frac_s = int(frac) / (10 ** len(frac)) if frac else 0.0
            t = int(mm) * 60.0 + int(ss) + frac_s - offset_s
            if t < 0:
                t = 0.0
            # QQ/LRCLIB often start with "Song - Artist (English name)"
            if t <= 0.01 and " - " in lyric and _LRC_HEADER_RE.match(lyric):
                continue
            key = (round(t, 3), lyric)
            if key in seen:
                continue
            seen.add(key)
            out.append((round(t, 3), lyric))
    out.sort(key=lambda x: x[0])
    dedup = []
    for t, lyric in out:
        if dedup and dedup[-1][0] == t and dedup[-1][1] == lyric:
            continue
        dedup.append((t, lyric))
    return dedup


def parse_yrc(text):
    """Parse NetEase YRC word-timed lyrics.

    Line header: [line_start_ms,line_dur_ms]
    Word token : (word_start_ms,word_dur_ms,flags)word text
    Returns (line_start_sec, line_text, [[w_start, w_dur, w_text], ...]).
    """
    out = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        m = _YRC_LINE_RE.match(line)
        if not m:
            continue
        line_ms = int(m.group(1))
        line_start = line_ms / 1000.0
        words = []
        for wm in _YRC_WORD_RE.finditer(m.group(3)):
            try:
                w_start = int(wm.group(1)) / 1000.0
                w_dur = int(wm.group(2)) / 1000.0
            except Exception:
                continue
            wtxt = html.unescape(wm.group(3))
            if not wtxt.strip() or _is_instrumental_line(wtxt):
                continue
            words.append([round(w_start, 3), round(w_dur, 3), wtxt])
        if not words:
            continue
        words.sort(key=lambda x: x[0])
        # Some providers give word offsets relative to the line start.
        if words[0][0] < line_start - 0.05:
            words = [[round(line_start + w[0], 3), w[1], w[2]]
                     for w in words]
        line_text = re.sub(r"\s+", " ",
                           "".join(w[2] for w in words)).strip()
        if not line_text or _is_instrumental_line(line_text):
            continue
        out.append((round(line_start, 3), line_text, words))
    out.sort(key=lambda x: x[0])
    return out


def _pack_lines(lines):
    packed = []
    for item in lines or []:
        try:
            t = float(item[0])
            s = str(item[1])
        except Exception:
            continue
        if len(item) > 2 and item[2]:
            words = []
            for w in item[2]:
                try:
                    words.append([float(w[0]), float(w[1]), str(w[2])])
                except Exception:
                    continue
            if words:
                packed.append([t, s, words])
                continue
        packed.append([t, s])
    return packed


def _unpack_lines(raw):
    out = []
    for item in raw or []:
        try:
            t = float(item[0])
            s = str(item[1])
        except Exception:
            continue
        words = None
        if len(item) > 2 and item[2]:
            words = []
            for w in item[2]:
                try:
                    words.append((float(w[0]), float(w[1]), str(w[2])))
                except Exception:
                    continue
            if not words:
                words = None
        out.append((t, s, words))
    out.sort(key=lambda x: x[0])
    return out


def _fetch_lyrics_raw(song_id):
    if not song_id:
        return []
    now = time.time()
    hit = _mem_lyrics.get(song_id)
    if hit is not None and hit[0] > now:
        return hit[1]
    try:
        d = _request_json(
            f"https://music.163.com/api/song/lyric/v1?id={song_id}"
            "&lv=-1&yv=-1&tv=-1&rv=-1")
    except Exception:
        d = _request_json(
            f"https://music.163.com/api/song/lyric?id={song_id}"
            "&lv=1&kv=1&tv=-1")
    if d.get("pureMusic") is True or d.get("nolyric") is True:
        # NetEase explicitly flags instrumental tracks (e.g. His Theme) with
        # pureMusic=true and an empty lyric string. Stop here — never let a
        # fallback provider attach unrelated words to an instrumental.
        _instrumental_ids.add(song_id)
        _mem_lyrics[song_id] = (now + 600.0, [])
        return []
    text = (d.get("lrc") or {}).get("lyric") or ""
    if _is_instrumental_text(text):
        _instrumental_ids.add(song_id)
        _mem_lyrics[song_id] = (now + 600.0, [])
        return []
    yrc_text = (d.get("yrc") or {}).get("lyric") or ""
    yrc_lines = parse_yrc(yrc_text) if yrc_text else []
    if yrc_lines:
        lines = yrc_lines
    else:
        lines = [(t, s, None) for t, s in parse_lrc(text)]
    ttl = 600.0 if lines else 30.0
    _mem_lyrics[song_id] = (now + ttl, lines)
    return lines


def fetch_lyrics(song_id):
    try:
        return _fetch_lyrics_raw(song_id)
    except Exception:
        return []


def _lrclib_lyrics(title, artist, duration=None):
    key = _cache_key(title, artist)
    hit = _lrclib_mem.get(key)
    if hit is not None and hit[0] > time.time():
        return hit[1], hit[2]
    qs = urllib.parse.urlencode({"track_name": title, "artist_name": artist})
    headers = {"User-Agent": "Melora/1.0 (local desktop visualizer)"}
    try:
        d = _json_url(f"https://lrclib.net/api/search?{qs}",
                      timeout=API_TIMEOUT, headers=headers)
    except Exception:
        _lrclib_mem[key] = (time.time() + 60.0, [], None)
        return [], None
    best, best_score = None, -1e9
    if isinstance(d, list):
        for item in d:
            if not isinstance(item, dict):
                continue
            synced = item.get("syncedLyrics")
            if not synced:
                continue
            song = {"name": item.get("trackName") or "",
                    "ar": [{"name": item.get("artistName") or ""}],
                    "duration": item.get("duration") or 0}
            sc = _score_song(song, title, artist, duration)
            if sc is not None and sc > best_score:
                best, best_score = item, sc
    lines, resolved = [], None
    if best is not None:
        lines = parse_lrc(best.get("syncedLyrics") or "")
        if lines:
            resolved = (str(best.get("trackName") or title),
                        str(best.get("artistName") or artist))
    ttl = 1800.0 if lines else 120.0
    _lrclib_mem[key] = (time.time() + ttl, lines, resolved)
    return lines, resolved


# ---------------------------------------------------------------- QQ Music --
def _qq_find_song(title, artist, duration=None):
    """Find a QQ Music track (smartbox + detail) with duration/cover data."""
    title = _clean_title(title)
    artist = _clean_artist(artist)
    dur_key = int(round(float(duration))) if duration else 0
    key = f"{_norm(title)}|{_norm(artist)}|{dur_key}"
    hit = _qq_mem.get(key)
    if hit is not None and time.time() - hit[0] < 900.0:
        return hit[1]
    best = None
    best_score = -1e9
    headers = {"Referer": "https://y.qq.com/"}
    queries = [f"{title} {artist}".strip()]
    if artist:
        queries.append(title)
    for query in queries[:2]:
        try:
            d = _json_url(
                "https://c.y.qq.com/splcloud/fcgi-bin/smartbox_new.fcg?"
                f"key={urllib.parse.quote(query)}&format=json&inCharset=utf8"
                "&outCharset=utf-8&utf8=1", timeout=API_TIMEOUT,
                headers=headers)
        except Exception:
            continue
        items = (((d.get("data") or {}).get("song") or {})
                 .get("itemlist") or [])
        for item in items:
            mid = item.get("mid")
            if not mid:
                continue
            singer = str(item.get("singer") or "")
            song = {"name": item.get("name") or title,
                    "ar": [{"name": x.strip()} for x in singer.split("/")
                           if x.strip()]}
            sc = _score_song(song, title, artist, None)
            if sc is None or sc <= best_score:
                continue
            # fetch detail for duration + album mid
            try:
                dd = _json_url(
                    "https://c.y.qq.com/v8/fcg-bin/fcg_play_single_song.fcg?"
                    f"songmid={urllib.parse.quote(mid)}&format=json",
                    timeout=API_TIMEOUT, headers=headers)
                data = dd.get("data") or []
                det = data[0] if data else None
            except Exception:
                det = None
            if det:
                song2 = {
                    "name": det.get("name") or song["name"],
                    "ar": [{"name": a.get("name") or ""}
                           for a in (det.get("singer") or [])],
                    "duration": det.get("interval") or 0,
                }
                sc2 = _score_song(song2, title, artist, duration)
                if sc2 is None:
                    continue
                album = det.get("album") or {}
                cand = {
                    "mid": det.get("mid") or mid,
                    "id": det.get("id") or 0,
                    "name": song2["name"],
                    "artists": [a["name"] for a in song2["ar"] if a["name"]],
                    "duration": float(det.get("interval") or 0),
                    "album_mid": album.get("mid") or "",
                    "score": sc2,
                }
            else:
                cand = {"mid": mid, "name": song["name"],
                        "artists": [a["name"] for a in song["ar"]],
                        "duration": 0.0, "album_mid": "", "score": sc}
            # prefer duration-verified detail
            if cand["score"] > best_score:
                best, best_score = cand, cand["score"]
    _qq_mem[key] = (time.time(), best)
    return best


def _qq_cover(title, artist, duration=None):
    song = _qq_find_song(title, artist, duration)
    if not song or not song.get("album_mid"):
        return None
    url = ("https://y.gtimg.cn/music/photo_new/T002R500x500M000"
           + song["album_mid"] + ".jpg")
    return _download_image(url, referer="https://y.qq.com/")


def _qq_lyrics(title, artist, duration=None):
    song = _qq_find_song(title, artist, duration)
    if not song or not song.get("mid"):
        return [], None
    try:
        d = _json_url(
            "https://c.y.qq.com/lyric/fcgi-bin/fcg_query_lyric_new.fcg?"
            f"songmid={urllib.parse.quote(song['mid'])}&format=json&nobase64=1",
            timeout=API_TIMEOUT,
            headers={"Referer": "https://y.qq.com/portal/player.html"})
    except Exception:
        return [], None
    lines = parse_lrc(d.get("lyric") or "")
    if not lines:
        return [], None
    if not _lines_have_words(lines):
        amll = _amll_lyrics("qq", song.get("id"))
        if amll and _lines_have_words(amll):
            lines = amll
    resolved = (song["name"], "/".join(song["artists"]) if song["artists"]
                else artist)
    return lines, resolved


# ---------------------------------------------------------------- Kugou ---
_KRC_KEY = bytes((
    0x40, 0x47, 0x61, 0x77, 0x5e, 0x32, 0x74, 0x47,
    0x51, 0x36, 0x31, 0x2d, 0xce, 0xd2, 0x6e, 0x69))
_KRC_LINE_RE = re.compile(r"^\[(\d+),(\d+)\](.*)$")
_KRC_WORD_RE = re.compile(r"<(\d+),(\d+),\d+>([^<]*)")
_KG_HEADERS = {"Referer": "https://www.kugou.com/"}


def _plain_text(value):
    s = re.sub(r"<[^>]+>", "", str(value or ""))
    return html.unescape(s).strip()


def _split_artists(raw):
    return [s.strip() for s in re.split(r"[/／、,，;；&]+", raw or "")
            if s.strip()]


def _lines_have_words(lines):
    for item in lines or []:
        try:
            if len(item) > 2 and item[2]:
                return True
        except Exception:
            continue
    return False


def _kugou_find_song(title, artist, duration=None):
    title = _clean_title(title)
    artist = _clean_artist(artist)
    dur_key = int(round(float(duration))) if duration else 0
    ckey = ("find", _norm(title), _norm(artist), dur_key)
    hit = _kugou_mem.get(ckey)
    if hit is not None and hit[0] > time.time():
        return hit[1]
    q = f"{title} {artist}".strip()
    url = ("https://songsearch.kugou.com/song_search_v2?keyword="
           + urllib.parse.quote(q)
           + "&page=1&pagesize=12&platform=WebFilter&tag=em"
             "&filter=2&iscorrection=1&privilege_filter=0")
    best, best_score = None, -1e9
    mobile = False
    items = []
    try:
        # The web search endpoint intermittently returns an empty list;
        # the mobile endpoint returns the same catalogue records and is the
        # more reliable one. Allow it a little more time on slow routes.
        d = _json_url(
            "https://mobiles.kugou.com/api/v3/search/song?format=json"
            "&keyword=" + urllib.parse.quote(q)
            + "&page=1&pagesize=12&showtype=1",
            timeout=8.0, headers=_KG_HEADERS)
        items = (d.get("data") or {}).get("info") or []
        mobile = True
    except Exception:
        items = []
    if not items:
        mobile = False
        try:
            d = _json_url(url, timeout=API_TIMEOUT, headers=_KG_HEADERS)
            items = (d.get("data") or {}).get("lists") or []
        except Exception:
            items = []
    for item in items:
        if not isinstance(item, dict):
            continue
        if mobile:
            name = _plain_text(item.get("songname")
                               or item.get("songname_original") or "")
            singers_raw = item.get("singername") or ""
            fhash = str(item.get("hash") or "")
            sdur = item.get("duration") or 0
        else:
            name = _plain_text(item.get("SongName")
                               or item.get("OriSongName") or "")
            singers_raw = item.get("SingerName") or ""
            fhash = str(item.get("FileHash") or "")
            sdur = item.get("Duration") or 0
        cover_url = ""
        trans = item.get("trans_param")
        if isinstance(trans, str):
            try:
                trans = json.loads(trans)
            except Exception:
                trans = None
        if isinstance(trans, dict):
            cover_url = str(trans.get("union_cover") or "")
        if not cover_url:
            cover_url = str(item.get("Image") or item.get("img")
                            or item.get("album_img") or "")
        if not name:
            parts = _plain_text(item.get("filename")
                                or item.get("FileName")).split(" - ", 1)
            name = parts[-1].strip()
        singers = _split_artists(_plain_text(singers_raw))
        song = {"name": name,
                "ar": [{"name": s} for s in singers],
                "duration": sdur or 0}
        score = _score_song(song, title, artist, duration)
        if score is not None and score > best_score and fhash:
            best = {
                "hash": fhash,
                "name": name,
                "artists": singers,
                "duration": float(sdur or 0.0),
                "score": score,
                "cover": cover_url,
            }
            best_score = score
    _kugou_mem[ckey] = (time.time() + (900.0 if best else 120.0), best)
    return best


def _kugou_cover(title, artist, duration=None):
    song = _kugou_find_song(title, artist, duration)
    if not song or not song.get("cover"):
        return None
    url = str(song["cover"]).replace("{size}", "480")
    return _download_image(url, referer="https://www.kugou.com/")


def _decode_krc(content):
    try:
        raw = base64.b64decode(content or "")
    except Exception:
        return ""
    if len(raw) <= 4:
        return ""
    # KRC: 4-byte "krc1" header, then the zlib stream XORed with a fixed key.
    body = raw[4:]
    dec = bytes(b ^ _KRC_KEY[i % len(_KRC_KEY)]
                for i, b in enumerate(body))
    try:
        return zlib.decompress(dec).decode("utf-8", "replace")
    except Exception:
        return ""


def _looks_like_header(line_text, title, artist):
    if " - " not in line_text:
        return False
    left, right = line_text.split(" - ", 1)
    lt = _title_norm(_strip_brackets(left))
    qt = _title_norm(_strip_brackets(title))
    title_ok = bool(lt and qt and (lt == qt or lt in qt or qt in lt))
    return title_ok and _artist_related(_strip_brackets(right), artist)


def parse_krc(text, title="", artist=""):
    """Parse Kugou KRC word-timed lyrics into the YRC-like line format."""
    out = []
    for raw in str(text or "").splitlines():
        m = _KRC_LINE_RE.match(raw.strip())
        if not m:
            continue
        line_start = int(m.group(1)) / 1000.0
        words = []
        raw_text = ""
        for wm in _KRC_WORD_RE.finditer(m.group(3)):
            wtxt = html.unescape(wm.group(3))
            raw_text += wtxt
            try:
                w_off = int(wm.group(1)) / 1000.0
                w_dur = int(wm.group(2)) / 1000.0
            except Exception:
                continue
            if wtxt:
                words.append([round(line_start + w_off, 3),
                              round(w_dur, 3), wtxt])
        line_text = re.sub(r"\s+", " ", raw_text).strip()
        if not words or not line_text:
            continue
        if _is_instrumental_line(line_text):
            continue
        if line_start <= 5.0 and _looks_like_header(line_text, title, artist):
            # KRC commonly starts with a "Title - Artist" banner.
            continue
        if line_start <= 0.2 and " - " in line_text:
            if (re.match(r"^[^-–—]{1,80}\s+[-–—]\s+[^-–—]{1,80}$",
                         line_text)
                    or _LRC_HEADER_RE.match(line_text)):
                continue
        head = re.split(r"[:：]", line_text, maxsplit=1)
        if len(head) == 2:
            left = head[0].strip().lower()
            if ((len(left) == 1 and left in "词詞曲编編")
                    or (len(left) <= 16
                        and any(w in left for w in _CREDIT_WORDS))):
                continue
        if not re.search(r"[\w\u4e00-\u9fff]", line_text):
            continue
        words.sort(key=lambda w: w[0])
        out.append((round(line_start, 3), line_text, words))
    out.sort(key=lambda x: x[0])
    return out


def _kugou_lyrics(title, artist, duration=None):
    """Kugou lyrics, preferring word-timed KRC over plain LRC."""
    title = _clean_title(title)
    artist = _clean_artist(artist)
    dur_key = int(round(float(duration))) if duration else 0
    ckey = ("lyr", _norm(title), _norm(artist), dur_key)
    hit = _kugou_mem.get(ckey)
    if hit is not None and hit[0] > time.time():
        return hit[1], hit[2]
    song = _kugou_find_song(title, artist, duration)
    lines, resolved = [], None
    if song:
        try:
            c = _json_url(
                "https://krcs.kugou.com/search?ver=1&man=yes&client=mobi"
                "&keyword=&duration=" + str(int(round(song["duration"] * 1000)))
                + "&hash=" + urllib.parse.quote(song["hash"]),
                timeout=8.0, headers=_KG_HEADERS)
            cands = [x for x in (c.get("candidates") or [])
                     if isinstance(x, dict)]
        except Exception:
            cands = []
        chosen, chosen_score = None, -1e9
        for cand in cands:
            cname = _plain_text(cand.get("song"))
            csingers = _split_artists(_plain_text(cand.get("singer") or ""))
            sc = _score_song(
                {"name": cname,
                 "ar": [{"name": s} for s in csingers]},
                title, artist, None)
            if sc is not None and sc > chosen_score:
                chosen, chosen_score = cand, sc
        if chosen is None and cands:
            # krcs was queried by the exact Kugou file hash, so its first
            # result is still tied to the matched recording.
            chosen = cands[0]
        if chosen:
            headers = dict(_KG_HEADERS)
            dl_base = ("https://lyrics.kugou.com/download?ver=1&client=pc"
                       "&id=" + str(chosen.get("id"))
                       + "&accesskey="
                       + urllib.parse.quote(str(chosen.get("accesskey") or ""))
                       + "&charset=utf8&fmt=")
            try:
                d = _json_url(dl_base + "krc", timeout=8.0,
                              headers=headers)
                krc_text = _decode_krc(d.get("content") or "")
                lines = (parse_krc(krc_text, title, artist)
                         if krc_text else [])
            except Exception:
                lines = []
            if not lines:
                try:
                    d = _json_url(dl_base + "lrc", timeout=8.0,
                                  headers=headers)
                    raw = base64.b64decode(d.get("content") or "")
                    text = raw.decode("utf-8", "replace")
                    lines = [(t, s, None) for t, s in parse_lrc(text)]
                except Exception:
                    lines = []
            if lines:
                cname = _plain_text(chosen.get("song")) or song["name"]
                csingers = _split_artists(
                    _plain_text(chosen.get("singer") or "")) or song["artists"]
                resolved = (cname,
                            "/".join(csingers) if csingers else artist)
    ttl = 1800.0 if lines else 60.0
    _kugou_mem[ckey] = (time.time() + ttl, lines, resolved)
    return lines, resolved


# ----------------------------------------------------------------- Kuwo ----
_KU_HEADERS = {"Referer": "https://www.kuwo.cn/"}


def _kuwo_text(value):
    s = str(value or "")
    s = re.sub(r"\\u([0-9a-fA-F]{4})",
               lambda m: chr(int(m.group(1), 16)), s)
    s = html.unescape(html.unescape(s))
    return s.replace("\xa0", " ").strip()


def _credit_line(text):
    head = re.split(r"[:：]", str(text or ""), maxsplit=1)
    if len(head) != 2:
        return False
    left = head[0].strip().lower()
    if not left or len(left) > 24:
        return False
    if len(left) == 1 and left in "词詞曲编編":
        return True
    if any(w in left for w in _CREDIT_WORDS):
        return True
    return left.startswith(("lyric", "written", "producer", "composer",
                            "arranger", "mixed", "mastered", "vocals"))


def _kuwo_find_songs(title, artist, duration=None, limit=6):
    title = _clean_title(title)
    artist = _clean_artist(artist)
    dur_key = int(round(float(duration))) if duration else 0
    ckey = ("find", _norm(title), _norm(artist), dur_key)
    hit = _kuwo_mem.get(ckey)
    if hit is not None and hit[0] > time.time():
        return hit[1]
    params = {
        "vipver": 1, "client": "kt", "ft": "music", "cluster": 0,
        "strategy": 2012, "encoding": "utf8", "rformat": "json", "mobi": 1,
        "issubtitle": 1, "show_copyright_off": 1, "pn": 0, "rn": 20,
        "all": f"{title} {artist}".strip(),
    }
    songs = []
    try:
        d = _json_url(
            "https://www.kuwo.cn/search/searchMusicBykeyWord?"
            + urllib.parse.urlencode(params),
            timeout=API_TIMEOUT, headers=_KU_HEADERS)
    except Exception:
        d = {}
    for item in d.get("abslist") or []:
        if not isinstance(item, dict):
            continue
        rid = str(item.get("MUSICRID") or "").replace("MUSIC_", "").strip()
        name = _kuwo_text(item.get("SONGNAME"))
        artists = _split_artists(_kuwo_text(item.get("ARTIST")))
        if not rid or not name:
            continue
        song = {"name": name,
                "ar": [{"name": a} for a in artists],
                "duration": item.get("DURATION") or 0}
        score = _score_song(song, title, artist, duration)
        if score is None:
            continue
        songs.append((score, {
            "rid": rid, "name": name, "artists": artists,
            "duration": float(item.get("DURATION") or 0.0),
        }))
    songs.sort(key=lambda x: -x[0])
    out, seen = [], set()
    for _score, song in songs:
        if song["rid"] in seen:
            continue
        seen.add(song["rid"])
        out.append(song)
        if len(out) >= limit:
            break
    _kuwo_mem[ckey] = (time.time() + (900.0 if out else 120.0), out)
    return out


def _kuwo_lyrics(title, artist, duration=None):
    title = _clean_title(title)
    artist = _clean_artist(artist)
    dur_key = int(round(float(duration))) if duration else 0
    ckey = ("lyr", _norm(title), _norm(artist), dur_key)
    hit = _kuwo_mem.get(ckey)
    if hit is not None and hit[0] > time.time():
        return hit[1], hit[2]
    lines, resolved = [], None
    for song in _kuwo_find_songs(title, artist, duration):
        try:
            d = _json_url(
                "https://m.kuwo.cn/newh5/singles/songinfoandlrc?musicId="
                + urllib.parse.quote(song["rid"]),
                timeout=API_TIMEOUT, headers=_KU_HEADERS)
        except Exception:
            continue
        raw = (d.get("data") or {}).get("lrclist") or []
        conv = []
        for item in raw:
            try:
                t = float(item.get("time") or 0.0)
                text = _kuwo_text(item.get("lineLyric"))
            except Exception:
                continue
            if not text:
                continue
            if _credit_line(text):
                continue
            if t <= 5.0 and _looks_like_header(text, title, artist):
                continue
            conv.append((round(t, 3), text, None))
        if conv:
            conv.sort(key=lambda x: x[0])
            lines = conv
            resolved = (song["name"],
                        "/".join(song["artists"]) if song["artists"]
                        else artist)
            break
    ttl = 1800.0 if lines else 60.0
    _kuwo_mem[ckey] = (time.time() + ttl, lines, resolved)
    return lines, resolved


def _kuwo_cover(title, artist, duration=None):
    """Album art from Kuwo's song-info endpoint (works for Kuwo-only tracks)."""
    for song in _kuwo_find_songs(title, artist, duration)[:2]:
        try:
            url = _text_url(
                "https://artistpicserver.kuwo.cn/pic.web?corp=kuwo"
                "&type=rid_pic&pictype=500&size=500&rid="
                + urllib.parse.quote(song["rid"]),
                timeout=API_TIMEOUT, headers=_KU_HEADERS)
        except Exception:
            url = ""
        if url.lower().startswith(("http://", "https://")) and "no_pic" not in url.lower():
            got = _download_image(url, referer="https://www.kuwo.cn/")
            if got:
                return got
        try:
            d = _json_url(
                "https://m.kuwo.cn/newh5/singles/songinfoandlrc?musicId="
                + urllib.parse.quote(song["rid"]),
                timeout=API_TIMEOUT, headers=_KU_HEADERS)
        except Exception:
            continue
        info = (d.get("data") or {}).get("songinfo") or {}
        pic = str(info.get("pic") or "")
        if not pic:
            continue
        # The API gives /240/; try the larger CDN rendition first.
        for size in ("500", "240"):
            url = re.sub(r"/albumcover/\d+/", f"/albumcover/{size}/", pic)
            got = _download_image(url, referer="https://www.kuwo.cn/")
            if got:
                return got
    return None


# ------------------------------------------------------- international ----
_SPOTIFY_HEADERS = {
    "Referer": "https://open.spotify.com/",
    "Origin": "https://open.spotify.com",
    "App-Platform": "WebPlayer",
}


def _spotify_token():
    """Optional SPOTIFY_ACCESS_TOKEN, local token file, or guest web token."""
    env = os.environ.get("SPOTIFY_ACCESS_TOKEN", "").strip()
    if env:
        return env
    path = os.path.join(BASE_DIR, "spotify_token.txt")
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                tok = f.read().strip()
            if tok:
                return tok
    except Exception:
        pass
    now = time.time()
    if _spotify_token_cache[0] > now:
        return _spotify_token_cache[1]
    token = ""
    try:
        d = _json_url(
            "https://open.spotify.com/get_access_token"
            "?reason=transport&productType=web_player",
            timeout=API_TIMEOUT, headers=_SPOTIFY_HEADERS)
        token = str(d.get("accessToken") or d.get("access_token") or "")
        exp = float(d.get("accessTokenExpirationTimestampMs") or 0.0) / 1000.0
        ttl = max(60.0, min(3000.0, exp - now - 60.0)) if exp else 1800.0
    except Exception:
        token, ttl = "", 300.0
    _spotify_token_cache[0] = now + ttl
    _spotify_token_cache[1] = token
    return token


def save_spotify_token(text):
    tok = str(text or "").strip()
    if tok.lower().startswith("bearer "):
        tok = tok[7:].strip()
    if len(tok) < 20 or any(ch.isspace() for ch in tok):
        return False
    try:
        path = os.path.join(BASE_DIR, "spotify_token.txt")
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(tok)
        os.replace(tmp, path)
        _spotify_token_cache[0] = 0.0
        _spotify_token_cache[1] = ""
        return True
    except Exception:
        return False


def spotify_token_configured():
    if os.environ.get("SPOTIFY_ACCESS_TOKEN", "").strip():
        return True
    try:
        path = os.path.join(BASE_DIR, "spotify_token.txt")
        if not os.path.exists(path):
            return False
        with open(path, "r", encoding="utf-8") as f:
            return bool(f.read().strip())
    except Exception:
        return False


def _spotify_find_song(title, artist, duration=None):
    title = _clean_title(title)
    artist = _clean_artist(artist)
    signal = _spotify_token()
    if not signal:
        return None
    ckey = ("find", _norm(title), _norm(artist),
            int(round(float(duration))) if duration else 0)
    hit = _spotify_mem.get(ckey)
    if hit is not None and hit[0] > time.time():
        return hit[1]
    q = urllib.parse.quote(f"{title} {artist}".strip())
    best, best_score = None, -1e9
    try:
        d = _json_url(
            "https://api.spotify.com/v1/search?q=" + q
            + "&type=track&limit=10&market=from_token",
            timeout=API_TIMEOUT,
            headers={**_SPOTIFY_HEADERS,
                     "Authorization": "Bearer " + signal})
        items = (d.get("tracks") or {}).get("items") or []
    except Exception:
        items = []
    for item in items:
        if not isinstance(item, dict):
            continue
        song = {
            "name": item.get("name") or "",
            "ar": [{"name": (a.get("name") or "")}
                   for a in (item.get("artists") or [])],
            "duration": float(item.get("duration_ms") or 0.0) / 1000.0,
        }
        sc = _score_song(song, title, artist, duration)
        if sc is not None and sc > best_score:
            best, best_score = item, sc
    _spotify_mem[ckey] = (time.time() + (1800.0 if best else 300.0), best)
    return best


def _spotify_native_lyrics(title, artist, duration=None):
    """Spotify color-lyrics (line or syllable timing), best effort."""
    signal = _spotify_token()
    if not signal:
        return [], None
    song = _spotify_find_song(title, artist, duration)
    if not song or not song.get("id"):
        return [], None
    tid = str(song["id"])
    ckey = ("lyr", tid)
    hit = _spotify_mem.get(ckey)
    if hit is not None and hit[0] > time.time():
        return hit[1], hit[2]
    lines = []
    try:
        d = _json_url(
            "https://spclient.wg.spotify.com/color-lyrics/v2/track/" + tid
            + "?format=json&vocalRemoval=false&market=from_token",
            timeout=API_TIMEOUT,
            headers={**_SPOTIFY_HEADERS,
                     "Authorization": "Bearer " + signal,
                     "Accept": "application/json"})
        for ln in ((d.get("lyrics") or {}).get("lines") or []):
            text = str(ln.get("words") or "")
            if not text.strip():
                continue
            t = float(ln.get("startTimeMs") or 0.0) / 1000.0
            words = []
            for syl in ln.get("syllables") or []:
                st = str(syl.get("syllable") or syl.get("text") or "")
                if not st:
                    continue
                sb = float(syl.get("startTimeMs") or 0.0) / 1000.0
                sd = float(syl.get("durationMs") or 0.0) / 1000.0
                if sd <= 0.0:
                    se = float(syl.get("endTimeMs") or 0.0) / 1000.0
                    sd = max(0.02, se - sb) if se > sb else 0.15
                words.append([round(sb, 3), round(sd, 3), st])
            lines.append((round(t, 3), text, words or None))
    except Exception:
        lines = []
    if not lines:
        lines = _amll_lyrics("spotify", tid)
    lines.sort(key=lambda x: x[0])
    resolved = (str(song.get("name") or title),
                "/".join(str(a.get("name") or "")
                         for a in (song.get("artists") or [])
                         if a.get("name")) or artist)
    _spotify_mem[ckey] = (time.time() + (1800.0 if lines else 300.0),
                          lines, resolved)
    return lines, resolved


def _spotify_lyrics(title, artist, duration=None):
    lines, resolved = _spotify_native_lyrics(title, artist, duration)
    if lines:
        return lines, resolved
    return _lrclib_lyrics(title, artist, duration)


def _itunes_find_song(title, artist, duration=None):
    title = _clean_title(title)
    artist = _clean_artist(artist)
    ckey = ("find", _norm(title), _norm(artist),
            int(round(float(duration))) if duration else 0)
    hit = _apple_mem.get(ckey)
    if hit is not None and hit[0] > time.time():
        return hit[1]
    best, best_score = None, -1e9
    text = f"{title} {artist}"
    if re.search(r"[\u3040-\u30ff]", text):
        countries = ("jp", "tw", "hk", "us")
    elif re.search(r"[\u3400-\u9fff]", text):
        countries = ("tw", "hk", "us", "jp")
    else:
        countries = ("us",)
    for country in countries:
        params = {"term": text, "entity": "song", "limit": 15,
                  "country": country}
        try:
            d = _json_url(
                "https://itunes.apple.com/search?"
                + urllib.parse.urlencode(params),
                timeout=API_TIMEOUT, headers={"Accept": "application/json"})
            items = d.get("results") or []
        except Exception:
            items = []
        for item in items:
            if not isinstance(item, dict):
                continue
            song = {"name": item.get("trackName") or "",
                    "ar": [{"name": item.get("artistName") or ""}],
                    "trackTimeMillis": item.get("trackTimeMillis") or 0}
            sc = _score_song(song, title, artist, duration)
            if sc is not None and sc > best_score:
                best, best_score = item, sc
        if best is not None:
            break
    _apple_mem[ckey] = (time.time() + (1800.0 if best else 300.0), best)
    return best


def _ttml_time(value):
    s = str(value or "").strip().replace(",", ".")
    if not s:
        return None
    try:
        if s.endswith("s") and ":" not in s:
            return float(s[:-1])
        parts = s.split(":")
        if len(parts) == 1:
            return float(parts[0])
        if len(parts) == 2:
            return int(parts[0]) * 60.0 + float(parts[1])
        if len(parts) == 3:
            return (int(parts[0]) * 3600.0 + int(parts[1]) * 60.0
                    + float(parts[2]))
    except Exception:
        return None
    return None


def parse_ttml(text):
    """Parse AMLL/Apple-style TTML into (start, line, words|None) tuples."""
    try:
        root = ET.fromstring(str(text or "").lstrip("\ufeff"))
    except Exception:
        return []

    def local(tag):
        return str(tag or "").rsplit("}", 1)[-1].lower()

    out = []
    for p in root.iter():
        if local(p.tag) != "p":
            continue
        begin = _ttml_time(p.attrib.get("begin"))
        if begin is None:
            continue
        spans = [el for el in p.iter()
                 if el is not p and local(el.tag) == "span"]
        words = []
        if spans:
            for span in spans:
                wtxt = "".join(span.itertext())
                if not wtxt:
                    continue
                wb = _ttml_time(span.attrib.get("begin"))
                we = _ttml_time(span.attrib.get("end"))
                if wb is None:
                    wb = begin
                wd = (we - wb) if (we is not None and we > wb) else 0.15
                words.append([round(wb, 3), round(wd, 3), wtxt])
        line_text = re.sub(r"\s+", " ", "".join(p.itertext())).strip()
        if not line_text or _credit_line(line_text):
            continue
        out.append((round(begin, 3), line_text, words or None))
    out.sort(key=lambda x: x[0])
    return out


def _amll_lyrics(provider, value):
    """Fetch AMLL TTML DB lyrics by a platform id (3.4k-song public DB)."""
    if not value:
        return []
    params = {
        "netease": "ncmMusicId",
        "qq": "qqMusicId",
        "spotify": "spotifyId",
        "apple": "appleMusicId",
    }
    param = params.get(provider)
    if not param:
        return []
    try:
        d = _json_url(
            "https://api.amll.dev/v1/lyrics/get?" + param + "="
            + urllib.parse.quote(str(value)) + "&format=ttml",
            timeout=6.0, headers={"Accept": "application/json"})
    except Exception:
        return []
    data = d.get("data") if isinstance(d, dict) else None
    if isinstance(data, dict):
        ttml = data.get("lyrics") or data.get("ttml") or ""
    else:
        ttml = ""
    return parse_ttml(ttml) if ttml else []


def _amll_apple_lyrics(track_id):
    return _amll_lyrics("apple", track_id)


def _apple_native_lyrics(title, artist, duration=None):
    """iTunes catalogue match + AMLL TTML; no LRCLIB fallback."""
    song = _itunes_find_song(title, artist, duration)
    if not song:
        return [], None
    resolved = (str(song.get("trackName") or title),
                str(song.get("artistName") or artist))
    return _amll_apple_lyrics(song.get("trackId")), resolved


def _apple_lyrics(title, artist, duration=None):
    ckey = ("lyr", _norm(title), _norm(artist),
            int(round(float(duration))) if duration else 0)
    hit = _apple_mem.get(ckey)
    if hit is not None and hit[0] > time.time():
        return hit[1], hit[2]
    lines, resolved = _apple_native_lyrics(title, artist, duration)
    if lines:
        _apple_mem[ckey] = (time.time() + 1800.0, lines, resolved)
        return lines, resolved
    lines, lr_resolved = _lrclib_lyrics(title, artist, duration)
    resolved = lr_resolved or resolved
    _apple_mem[ckey] = (time.time() + (1800.0 if lines else 120.0),
                        lines, resolved)
    return lines, resolved


def _amazon_lyrics(title, artist, duration=None):
    """Amazon Music has no public lyric API; use the international fallback."""
    return _lrclib_lyrics(title, artist, duration)


# ---------------------------------------------------------------- cover ----
def _is_public_host(host):
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except OSError:
        return False
    if not infos:
        return False
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except Exception:
            return False
        if (ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
            return False
    return True


def _download_image(url, referer="https://music.163.com/"):
    if not url:
        return None
    p = urllib.parse.urlparse(url)
    host = (p.hostname or "").lower()
    if p.scheme not in ("http", "https") or not host:
        return None
    allowed = (
        host.endswith(".music.126.net")
        or host.endswith(".mzstatic.com")
        or host.endswith(".itunes.apple.com")
        or host.endswith(".apple.com")
        or host.endswith(".gtimg.cn")
        or host.endswith(".kugou.com")
        or host.endswith(".kuwo.cn")
        or host.endswith(".dzcdn.net")
    )
    if not allowed:
        return None
    if not _is_public_host(host):
        return None
    # Kuwo's image CDN serves plain HTTP and presents a certificate that is
    # not valid for img*.kwcdn.kuwo.cn, so keep its original scheme.
    if host.endswith((".kwcdn.kuwo.cn", ".sycdn.kuwo.cn")):
        fetch_url = url
    else:
        fetch_url = "https://" + url.split("://", 1)[1]
    req = urllib.request.Request(fetch_url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Referer": referer,
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    })
    try:
        with urllib.request.urlopen(req, timeout=COVER_TIMEOUT) as r:
            if getattr(r, "status", 200) != 200:
                return None
            data = r.read(3 * 1024 * 1024)
    except Exception:
        return None
    return data if _looks_like_image(data) else None


def _netease_pic(sid, pic):
    candidates = []
    if pic:
        candidates.append(pic)
    if sid:
        try:
            d = _request_json(
                f"https://music.163.com/api/song/detail?ids=[{sid}]")
            songs = d.get("songs") or []
            if songs:
                p2 = _song_album_pic(songs[0])
                if p2:
                    candidates.append(p2)
        except Exception:
            pass
    seen = set()
    for raw in candidates:
        if not raw or raw in seen:
            continue
        seen.add(raw)
        base = raw.split("?", 1)[0]
        for suffix in ("?param=640y640", "?param=500y500"):
            data = _download_image(base + suffix)
            if data:
                return data
    return None


def _itunes_cover(title, artist, duration=None):
    try:
        q = urllib.parse.quote(f"{title} {artist}".strip())
        d = _json_url(
            f"https://itunes.apple.com/search?term={q}&entity=song&limit=12",
            timeout=COVER_TIMEOUT, headers={"Accept": "application/json"})
    except Exception:
        return None
    best, best_score = None, -1e9
    for item in d.get("results") or []:
        song = {"name": item.get("trackName") or "",
                "ar": [{"name": item.get("artistName") or ""}],
                "trackTimeMillis": item.get("trackTimeMillis") or 0}
        sc = _score_song(song, title, artist, duration)
        if sc is not None and sc > best_score:
            best, best_score = item, sc
    if best is None:
        return None
    url = str(best.get("artworkUrl100") or "")
    if not url:
        return None
    url = re.sub(r"/\d+x\d+bb\.", "/640x640bb.", url)
    return _download_image(url, referer="https://itunes.apple.com/")


def _deezer_cover(title, artist, duration=None):
    try:
        q = urllib.parse.quote(f"{title} {artist}".strip())
        d = _json_url(f"https://api.deezer.com/search?q={q}&limit=12",
                      timeout=API_TIMEOUT, headers={"Accept": "application/json"})
    except Exception:
        return None
    best, best_score = None, -1e9
    for item in d.get("data") or []:
        song = {"name": item.get("title") or "",
                "ar": [{"name": (item.get("artist") or {}).get("name") or ""}],
                "duration": item.get("duration") or 0}
        sc = _score_song(song, title, artist, duration)
        if sc is not None and sc > best_score:
            best, best_score = item, sc
    if best is None:
        return None
    cover = (best.get("album") or {}).get("cover_xl") \
        or (best.get("album") or {}).get("cover_big")
    return _download_image(cover, referer="https://www.deezer.com/") \
        if cover else None


def _find_song(title, artist, duration=None):
    """(sid, pic, resolved) from disk cache or cloudsearch."""
    key = _cache_key(title, artist)
    ent = _entry_get(key)
    if ent and ent.get("sid") and _entry_duration_ok(ent, duration):
        val = (ent.get("sid"), ent.get("pic") or "",
               tuple(ent.get("resolved") or (title, artist)))
        return val
    song = _netease_find(title, artist, duration)
    if not song:
        return None
    sid = song.get("id")
    if not sid:
        return None
    name = str(song.get("name") or title)
    artists = _song_artists(song)
    resolved = (name, "/".join(artists) if artists else artist)
    val = (sid, _song_album_pic(song) or "", resolved)
    return val


def get_cover_bytes(title, artist="", duration=None, preferred_source=None):
    """Album cover from the active player's own catalogue.

    The same recording can carry different artwork on NetEase, QQ Music,
    Kugou and Kuwo (for example ``Splendid Radiance``: NetEase has a
    white-haired illustration, QQ/Kugou a dark portrait).  Racing providers
    returned whichever server answered first, so a NetEase player could show
    QQ's cover.  Covers are now keyed and cached per catalogue, and only the
    active player's catalogue is queried.  A player without a catalogue
    mapping uses its SMTC thumbnail or the placeholder sleeve, never a
    guessed web cover.
    """
    source = str(preferred_source or "").strip().lower()
    if source not in ("netease", "qq", "kugou", "kuwo", "itunes", "deezer"):
        return None
    pairs = _query_pairs(title, artist)
    p_title, p_artist = pairs[0]
    key = _cache_key(p_title, p_artist)
    if not key.strip("|"):
        return None
    dur_tag = ("|@" + str(int(round(float(duration))))
               if duration else "|@0")
    mkey = key + "|" + source + dur_tag
    hit = _mem_cover.get(mkey)
    if hit:
        return hit
    lk = _key_lock("cover:" + key + ":" + source)
    with lk:
        hit = _mem_cover.get(mkey)
        if hit:
            return hit
        ent = _entry_get(key)
        if ent and _entry_duration_ok(ent, duration):
            covers = (ent.get("covers")
                      if isinstance(ent.get("covers"), dict) else {})
            data = _load_cover_file(covers.get(source))
            if data:
                _mem_cover[mkey] = data
                return data
        data = None
        try:
            if source == "netease":
                for qt, qa in pairs[:3]:
                    found = _find_song(qt, qa, duration)
                    if found:
                        got = _netease_pic(found[0], found[1])
                        if got:
                            data = got
                            break
            elif source == "qq":
                for qt, qa in pairs[:2]:
                    got = _qq_cover(qt, qa, duration)
                    if got:
                        data = got
                        break
            elif source == "kugou":
                for qt, qa in pairs[:2]:
                    got = _kugou_cover(qt, qa, duration)
                    if got:
                        data = got
                        break
            elif source == "kuwo":
                for qt, qa in pairs[:2]:
                    got = _kuwo_cover(qt, qa, duration)
                    if got:
                        data = got
                        break
            elif source == "itunes":
                for qt, qa in pairs[:2]:
                    got = _itunes_cover(qt, qa, duration)
                    if got:
                        data = got
                        break
            elif source == "deezer":
                for qt, qa in pairs[:2]:
                    got = _deezer_cover(qt, qa, duration)
                    if got:
                        data = got
                        break
        except Exception:
            data = None
        if data:
            name = _save_cover_file(key, data, source)
            if name:
                ent = _entry_get(key) or {}
                covers = (ent.get("covers")
                          if isinstance(ent.get("covers"), dict) else {})
                covers = dict(covers)
                covers[source] = name
                fields = {"covers": covers}
                if duration and not ent.get("duration"):
                    fields["duration"] = float(duration)
                _entry_save(key, **fields)
            _mem_cover[mkey] = data
            return data
    return None


# ----------------------------------------------------------- public entry --
def get_lyrics_for(title, artist="", duration=None):
    """Return time-synced lyrics using cache, NetEase, LRCLIB, QQ Music."""
    global _last_resolved
    pairs = _query_pairs(title, artist)
    p_title, p_artist = pairs[0]
    key = _cache_key(p_title, p_artist)
    if not key.strip("|"):
        _set_status("not_found")
        return []

    lk = _key_lock(key)
    with lk:
        ent = _entry_get(key)
        if (ent is not None and ent.get("lines")
                and _source_enabled(ent.get("source"))
                and _entry_duration_ok(ent, duration)):
            resolved = ent.get("resolved")
            _last_resolved = tuple(resolved) if resolved else (p_title, p_artist)
            _set_status("ok")
            if ent.get("sid"):
                _candidate[key] = (ent.get("sid"), ent.get("pic") or "",
                                   _last_resolved)
            return _unpack_lines(ent["lines"])
        if (ent is not None and ent.get("status") == "instrumental"
                and _source_enabled(ent.get("source"))
                and _entry_duration_ok(ent, duration)):
            resolved = ent.get("resolved")
            _last_resolved = (tuple(resolved) if resolved
                              else (p_title, p_artist))
            _set_status("instrumental")
            return []
        recent_miss = bool(
            ent is not None and ent.get("status") == "not_found"
            and sorted(ent.get("providers") or [])
            == sorted(_enabled_providers)
            and time.time() - float(ent.get("ts") or 0) < MISS_COOLDOWN)

        _last_resolved = None
        _set_status("not_found")
        # 标题已明确标注 instrumental / 纯音乐 / 伴奏：这类曲目在网易云
        # 经常缺少 pureMusic 标记且歌词字段为空。直接判定为纯音乐，绝不
        # 去掉括号去搜“同名原版”，也绝不交给 QQ/LRCLIB 补词。
        if _is_instrumental_title(title):
            resolved = (p_title, p_artist)
            _last_resolved = resolved
            _entry_save(key, lines=[], resolved=list(resolved),
                        status="instrumental",
                        source="netease",
                        duration=(float(duration) if duration else 0.0))
            _set_status("instrumental")
            return []
        now = time.time()
        saw_error = False
        rate_limited = False
        netease_sid = None
        netease_pic_url = ""
        netease_pairs = (pairs[:5]
                         if "netease" in _enabled_providers else [])
        for qt, qa in ([] if recent_miss else netease_pairs):
            qkey = f"{_norm(qt)}|{_norm(qa)}"
            if _negative_until.get(qkey, 0.0) > now:
                continue
            try:
                song = _search_raw(qt, qa, duration)
            except _RateLimited:
                rate_limited = True
                break
            except Exception:
                saw_error = True
                continue
            if not song:
                _negative_until[qkey] = now + MISS_COOLDOWN
                continue
            sid = song.get("id")
            netease_sid, netease_pic_url = sid, _song_album_pic(song)
            song_dur = _song_duration(song) or (
                float(duration) if duration else 0.0)
            song_name = str(song.get("name") or qt)
            if _is_instrumental_title(song_name):
                artists = _song_artists(song)
                resolved = (song_name, "/".join(artists) if artists else qa)
                _last_resolved = resolved
                _candidate[key] = (sid, netease_pic_url, resolved)
                _entry_save(key, lines=[], resolved=list(resolved), sid=sid,
                            pic=netease_pic_url, status="instrumental",
                            source="netease",
                            duration=song_dur)
                _set_status("instrumental")
                return []
            lines = []
            try:
                lines = _fetch_lyrics_raw(sid)
            except _RateLimited:
                rate_limited = True
                break
            except Exception:
                saw_error = True
            if not lines and sid in _instrumental_ids:
                # Explicit instrumental notice from the lyric provider. Do NOT
                # fall back to QQ/LRCLIB, which may attach unrelated lyrics.
                name = str(song.get("name") or qt)
                artists = _song_artists(song)
                resolved = (name, "/".join(artists) if artists else qa)
                _last_resolved = resolved
                _candidate[key] = (sid, netease_pic_url, resolved)
                _entry_save(key, lines=[], resolved=list(resolved), sid=sid,
                            pic=netease_pic_url, status="instrumental",
                            source="netease",
                            duration=song_dur)
                _set_status("instrumental")
                return []
            if lines:
                name = str(song.get("name") or qt)
                artists = _song_artists(song)
                resolved = (name, "/".join(artists) if artists else qa)
                result_source = "netease"
                if not _lines_have_words(lines):
                    try:
                        amll_lines = _amll_lyrics("netease", sid)
                    except Exception:
                        amll_lines = []
                    if amll_lines and _lines_have_words(amll_lines):
                        lines = amll_lines
                # A plain LRC only gives line starts; the karaoke fill speed
                # is therefore a guess.  If a word-timed Kugou KRC exists for
                # the same track, prefer it so progress follows each word.
                if not _lines_have_words(lines):
                    word_upgrade = (
                        ("kugou", _kugou_lyrics),
                        ("spotify", _spotify_native_lyrics),
                        ("apple", _apple_native_lyrics),
                    )
                    upgraded = False
                    for up_pid, up_fn in word_upgrade:
                        if upgraded or up_pid not in _enabled_providers:
                            continue
                        for uqt, uqa in pairs[:2]:
                            try:
                                up_lines, up_resolved = up_fn(
                                    uqt, uqa, duration)
                            except Exception:
                                up_lines, up_resolved = [], None
                            if up_lines and _lines_have_words(up_lines):
                                lines = up_lines
                                resolved = up_resolved or resolved
                                result_source = up_pid
                                upgraded = True
                                break
                _last_resolved = resolved
                _candidate[key] = (sid, netease_pic_url, resolved)
                _entry_save(key, lines=_pack_lines(lines),
                            resolved=list(resolved), sid=sid, pic=netease_pic_url,
                            status="ok", duration=song_dur,
                            source=result_source)
                _set_status("ok")
                return lines
            _negative_until[qkey] = now + MISS_COOLDOWN

        # Independent lyric sources before declaring the track unknown.
        # Prefer a word-timed source (Kugou KRC) even if an earlier source
        # already returned ordinary LRC; otherwise keep the first LRC hit.
        fallback_fns = {
            "kugou": _kugou_lyrics, "kuwo": _kuwo_lyrics,
            "qq": _qq_lyrics, "lrclib": _lrclib_lyrics,
            "spotify": _spotify_lyrics, "apple": _apple_lyrics,
            "amazon": _amazon_lyrics,
        }
        word_capable = {"kugou", "qq", "spotify", "apple"}
        pending = None
        for pid in _enabled_providers:
            if pending is not None and pid not in word_capable:
                # Already have an LRC hit; only keep looking for a source
                # that can actually add word timing.
                continue
            source = fallback_fns.get(pid)
            if source is None:
                continue
            for qt, qa in pairs[:3]:
                try:
                    src_lines, src_resolved = source(qt, qa, duration)
                except Exception:
                    src_lines, src_resolved = [], None
                if not src_lines:
                    continue
                conv = []
                for item in src_lines:
                    try:
                        conv.append((float(item[0]), str(item[1]),
                                     item[2] if len(item) > 2 else None))
                    except Exception:
                        continue
                if not conv:
                    continue
                if _lines_have_words(conv):
                    _last_resolved = src_resolved or (qt, qa)
                    _entry_save(
                        key, lines=_pack_lines(conv),
                        resolved=list(_last_resolved),
                        sid=netease_sid or (ent or {}).get("sid"),
                        pic=netease_pic_url or (ent or {}).get("pic") or "",
                        status="ok",
                        source=pid,
                        duration=(float(duration) if duration else 0.0))
                    _set_status("ok")
                    return conv
                if pending is None:
                    pending = (conv, src_resolved or (qt, qa), pid)
                break
        if pending is not None:
            conv, resolved, source = pending
            _last_resolved = resolved
            _entry_save(
                key, lines=_pack_lines(conv),
                resolved=list(resolved),
                sid=netease_sid or (ent or {}).get("sid"),
                pic=netease_pic_url or (ent or {}).get("pic") or "",
                status="ok",
                source=source,
                duration=(float(duration) if duration else 0.0))
            _set_status("ok")
            return conv

        if rate_limited:
            _set_status("rate_limited")
        elif saw_error:
            _set_status("error")
        else:
            _set_status("not_found")
            _entry_save(key, lines=[], status="not_found",
                        providers=list(_enabled_providers),
                        duration=(float(duration) if duration else 0.0))
        return []


def _search_many(title, artist, duration=None, limit=6):
    """All credible matches for a query, best first (for version cycling)."""
    title = _clean_title(title)
    artist = _clean_artist(artist)
    if not title and not artist:
        return []
    q = urllib.parse.quote(f"{title} {artist}".strip())
    d = _request_json(
        f"https://music.163.com/api/cloudsearch/pc?s={q}&type=1&limit=100")
    songs = (d.get("result") or {}).get("songs") or []
    scored = []
    for song in songs:
        sc = _score_song(song, title, artist, duration)
        if sc is not None and sc > 0:
            scored.append((sc, song))
    scored.sort(key=lambda x: -x[0])
    out, seen = [], set()
    for _score, song in scored:
        sid = song.get("id")
        if not sid or sid in seen:
            continue
        seen.add(sid)
        out.append(song)
        if len(out) >= limit:
            break
    return out


def get_lyrics_candidates(title, artist="", duration=None,
                          netease_limit=3):
    """Lazily fetch alternate lyric versions for the current track."""
    pairs = _query_pairs(title, artist)
    if not pairs:
        return []
    candidates, seen_labels, seen_sids = [], set(), set()
    songs = []
    if "netease" in _enabled_providers:
        for qt, qa in pairs[:2]:
            try:
                found = _search_many(qt, qa, duration, limit=netease_limit)
            except Exception:
                found = []
            for song in found:
                sid = song.get("id")
                if sid in seen_sids:
                    continue
                seen_sids.add(sid)
                songs.append(song)
                if len(songs) >= netease_limit:
                    break
            if len(songs) >= netease_limit:
                break
    for song in songs:
        sid = song.get("id")
        try:
            lines = _fetch_lyrics_raw(sid)
        except Exception:
            lines = []
        if not lines:
            continue
        name = str(song.get("name") or title)
        artists = _song_artists(song)
        resolved = (name, "/".join(artists) if artists else artist)
        label = tr("网易云", "NetEase") + f" · {name}"
        if artists:
            label += " — " + "/".join(artists)
        if label in seen_labels:
            continue
        seen_labels.add(label)
        candidates.append({"source": "netease", "label": label,
                           "resolved": resolved, "lines": lines})
    source_names_en = {
        "kugou": "Kugou", "kuwo": "Kuwo", "qq": "QQ Music",
        "lrclib": "LRCLIB", "spotify": "Spotify", "apple": "Apple Music",
        "amazon": "Amazon Music",
    }
    for pid, source_name, fn in (("kugou", "酷狗音乐", _kugou_lyrics),
                                 ("kuwo", "酷我音乐", _kuwo_lyrics),
                                 ("qq", "QQ音乐", _qq_lyrics),
                                 ("lrclib", "LRCLIB", _lrclib_lyrics),
                                 ("spotify", "Spotify", _spotify_lyrics),
                                 ("apple", "Apple Music", _apple_lyrics),
                                 ("amazon", "Amazon Music", _amazon_lyrics)):
        if pid not in _enabled_providers:
            continue
        try:
            src_lines, resolved = fn(pairs[0][0], pairs[0][1], duration)
        except Exception:
            src_lines, resolved = [], None
        if not src_lines:
            continue
        label = (tr(source_name, source_names_en.get(pid, source_name))
                 + f" · {resolved[0] if resolved else pairs[0][0]}")
        if label in seen_labels:
            continue
        seen_labels.add(label)
        candidates.append({
            "source": source_name, "label": label,
            "resolved": resolved or pairs[0],
            "lines": [(float(item[0]), str(item[1]),
                       item[2] if len(item) > 2 else None)
                      for item in src_lines],
        })
    return candidates


def probe_provider(pid, title="", artist="", duration=None):
    """Run a quick live check for one lyric source (for the settings panel)."""
    name = next((tr(p["name"], p.get("name_en", p["name"]))
                 for p in PROVIDERS if p["id"] == pid), pid)
    if not title:
        title, artist, duration = "Shape of You", "Ed Sheeran", 233.0
    t0 = time.perf_counter()
    lines, resolved = [], None
    note = ""
    try:
        if pid == "netease":
            song = _search_raw(title, artist, duration)
            if song and song.get("id"):
                lines = _fetch_lyrics_raw(song.get("id"))
                resolved = (str(song.get("name") or title),
                            "/".join(_song_artists(song)) or artist)
            if not token_configured():
                note = tr(" · 免令牌", " · no token")
        elif pid == "kugou":
            lines, resolved = _kugou_lyrics(title, artist, duration)
        elif pid == "kuwo":
            lines, resolved = _kuwo_lyrics(title, artist, duration)
        elif pid == "qq":
            lines, resolved = _qq_lyrics(title, artist, duration)
        elif pid == "lrclib":
            lines, resolved = _lrclib_lyrics(title, artist, duration)
        elif pid == "spotify":
            lines, resolved = _spotify_native_lyrics(title, artist, duration)
            if lines:
                note = tr(" · Spotify 接口", " · Spotify API")
            else:
                lines, resolved = _lrclib_lyrics(title, artist, duration)
                note = tr(" · 回退 LRCLIB", " · LRCLIB fallback")
        elif pid == "apple":
            song = _itunes_find_song(title, artist, duration)
            lines = _amll_apple_lyrics(song.get("trackId")) if song else []
            if lines and song:
                resolved = (str(song.get("trackName") or title),
                            str(song.get("artistName") or artist))
                note = tr(" · iTunes 命中，TTML", " · iTunes match, TTML")
            else:
                lines, resolved = _lrclib_lyrics(title, artist, duration)
                note = (tr(" · iTunes 命中，回退 LRCLIB",
                           " · iTunes match, LRCLIB fallback") if song
                        else tr(" · 回退 LRCLIB", " · LRCLIB fallback"))
        elif pid == "amazon":
            lines, resolved = _lrclib_lyrics(title, artist, duration)
            note = tr(" · 播放器识别，回退 LRCLIB",
                      " · player match, LRCLIB fallback")
        else:
            return {"id": pid, "name": name, "ok": False,
                    "message": tr("未知来源", "Unknown source"),
                    "seconds": 0, "resolved": None}
    except _RateLimited:
        return {"id": pid, "name": name, "ok": False,
                "message": tr("请求频繁，稍后再试",
                              "Rate limited, try again later"),
                "seconds": 0.0,
                "resolved": None}
    except Exception as exc:
        return {"id": pid, "name": name, "ok": False,
                "message": tr("连接失败：", "Connection failed: ")
                + type(exc).__name__,
                "seconds": round(time.perf_counter() - t0, 2),
                "resolved": None}
    secs = round(time.perf_counter() - t0, 2)
    if lines:
        kind = (tr("逐字", "word") if _lines_have_words(lines)
                else tr("逐行", "line"))
        who = f" · {resolved[0]}" if resolved else ""
        msg = f"{len(lines)} " + tr("行", "lines") + f" · {kind}{who}{note}"
    else:
        msg = tr("未命中", "no match") + note
    return {"id": pid, "name": name, "ok": bool(lines),
            "message": msg, "seconds": secs,
            "resolved": list(resolved) if resolved else None}


def get_cached_song(title, artist="", duration=None, preferred_source=None):
    """Instant disk-cache peek for the UI on a track change (no network).

    Only the active player's catalogue cover is returned; legacy single-cover
    entries (which may have come from any racing provider) are ignored.
    """
    try:
        pairs = _query_pairs(title, artist)
        key = _cache_key(*pairs[0])
        ent = _entry_get(key)
        if not ent:
            return {"lines": [], "cover": None, "resolved": None,
                    "status": "missing", "duration": 0.0}
        if not _entry_duration_ok(ent, duration):
            return {"lines": [], "cover": None, "resolved": None,
                    "status": "missing", "duration": 0.0}
        lyrics_ok = _source_enabled(ent.get("source"))
        lines = _unpack_lines(ent.get("lines") or []) if lyrics_ok else []
        cover = None
        source = str(preferred_source or "").strip().lower()
        if source:
            covers = (ent.get("covers")
                      if isinstance(ent.get("covers"), dict) else {})
            name = covers.get(source)
            if name:
                mkey = (key + "|" + source
                        + ("|@" + str(int(round(float(duration))))
                           if duration else "|@0"))
                cover = _mem_cover.get(mkey) or _load_cover_file(name)
                if cover:
                    _mem_cover[mkey] = cover
        resolved = tuple(ent["resolved"]) if ent.get("resolved") else None
        status = str(ent.get("status") or ("ok" if lines else "missing"))
        if lines and status != "ok":
            status = "ok"
        if not lyrics_ok:
            status = "missing"
        return {"lines": lines, "cover": cover, "resolved": resolved,
                "status": status, "duration": float(ent.get("duration") or 0.0)}
    except Exception:
        return {"lines": [], "cover": None, "resolved": None,
                "status": "missing", "duration": 0.0}


def forget_song(title, artist="", duration=None):
    """Drop cached/negative state for one track before a manual re-fetch.

    Provider memories are cleared globally because a previous username/title
    normalisation may have stored a negative result under a related key.  This
    is called only from an explicit one-click refresh, never during playback.
    """
    keys = set()
    try:
        for qt, qa in _query_pairs(title, artist):
            keys.add(_cache_key(qt, qa))
    except Exception:
        pass
    if not keys:
        return False
    for key in keys:
        with _locks_guard:
            ent = _entries.pop(key, None)
        if ent is None:
            try:
                with open(_cache_path(key), "r", encoding="utf-8") as f:
                    ent = json.load(f)
            except Exception:
                ent = None
        try:
            os.remove(_cache_path(key))
        except Exception:
            pass
        names = []
        legacy = (ent or {}).get("cover")
        if legacy:
            names.append(legacy)
        covers = (ent or {}).get("covers")
        if isinstance(covers, dict):
            names.extend(str(v) for v in covers.values() if v)
        for cover in names:
            path = _cover_path(cover)
            if path:
                try:
                    os.remove(path)
                except Exception:
                    pass
    with _locks_guard:
        for cache in (_mem_search, _mem_lyrics, _mem_cover, _candidate,
                      _negative_until, _lrclib_mem, _qq_mem, _kugou_mem,
                      _kuwo_mem, _spotify_mem, _apple_mem):
            cache.clear()
    return True


def last_hit():
    return _last_resolved


def last_status():
    return _last_status


def prune_cache(max_entries=600, max_covers=240, max_age_days=90):
    """Housekeeping: keep the on-disk lyric/cover cache bounded."""
    now = time.time()
    age_limit = max(1, int(max_age_days)) * 86400.0
    removed = 0
    for folder, limit, suffix in (
            (CACHE_DIR, max_entries, ".json"),
            (COVER_DIR, max_covers, "")):
        try:
            files = []
            for name in os.listdir(folder):
                if suffix and not name.endswith(suffix):
                    continue
                path = os.path.join(folder, name)
                if not os.path.isfile(path):
                    continue
                files.append((os.path.getmtime(path), path))
            files.sort(reverse=True)
            for idx, (mtime, path) in enumerate(files):
                if idx >= limit or now - mtime > age_limit:
                    try:
                        os.remove(path)
                        removed += 1
                    except Exception:
                        pass
        except Exception:
            continue
    return removed
