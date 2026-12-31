# -*- coding: utf-8 -*-
"""Read-only GitHub release checks for Melora.

Only the public GitHub API is used.  No account data, tokens or telemetry are
sent; automatic checks treat every failure as a silent "no update" and the
Settings panel shows a short reason for manual checks.
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request

REPO = "hz4922204-lgtm/Melora"
REPO_URL = "https://github.com/" + REPO
RELEASES_URL = REPO_URL + "/releases"
LATEST_API = "https://api.github.com/repos/" + REPO + "/releases/latest"
USER_AGENT = "Melora-UpdateCheck"
MAX_RESPONSE = 512 * 1024
DEFAULT_TIMEOUT = 8.0


def parse_version(value):
    """Return a comparable tuple for ``v1.2.3`` / ``1.2.3-beta`` / ``1.2``."""
    match = re.search(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?", str(value or ""))
    if not match:
        return None
    return tuple(int(part or 0) for part in match.groups())


def is_newer(latest, current):
    a = parse_version(latest)
    b = parse_version(current)
    if a is None or b is None:
        return False
    return a > b


def _error_kind(exc):
    if isinstance(exc, urllib.error.HTTPError):
        return "http_%s" % exc.code
    if isinstance(exc, (TimeoutError,)):
        return "timeout"
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", None)
        if isinstance(reason, (TimeoutError,)) or "timed out" in str(reason):
            return "timeout"
        return "network"
    if isinstance(exc, (ValueError, json.JSONDecodeError)):
        return "bad_response"
    return "error"


def describe_error(kind, detail="", zh=True):
    """Short user-facing wording for an update-check failure."""
    kind = str(kind or "")
    messages = {
        "timeout": ("连接 GitHub 超时", "Timed out connecting to GitHub"),
        "network": ("网络不可用", "Network unavailable"),
        "http_403": ("GitHub 接口暂时限流，请稍后再试",
                     "GitHub API is rate-limiting; try again later"),
        "http_404": ("没有找到 Release 信息", "Release information not found"),
        "bad_response": ("GitHub 返回的数据无法识别",
                         "GitHub returned an unexpected response"),
    }
    if kind in messages:
        return messages[kind][0 if zh else 1]
    if isinstance(detail, str) and detail.strip():
        return (detail.strip() if len(detail.strip()) <= 180
                else detail.strip()[:180] + "…")
    return ("检查失败", "Check failed")[0 if zh else 1]


def fetch_latest_release(timeout=DEFAULT_TIMEOUT):
    """Fetch the newest published (non-draft, non-prerelease) release."""
    request = urllib.request.Request(
        LATEST_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": USER_AGENT,
        },
    )
    with urllib.request.urlopen(request, timeout=float(timeout)) as response:
        raw = response.read(MAX_RESPONSE + 1)
    if len(raw) > MAX_RESPONSE:
        raise ValueError("GitHub response is too large")
    data = json.loads(raw.decode("utf-8", "replace"))
    if not isinstance(data, dict):
        raise ValueError("GitHub response is not an object")
    if data.get("draft") or data.get("prerelease"):
        raise ValueError("latest release is a draft or prerelease")
    tag = str(data.get("tag_name") or "").strip()
    if not tag:
        raise ValueError("release has no tag name")
    url = str(data.get("html_url") or "").strip()
    if not url.startswith("https://github.com/"):
        url = RELEASES_URL + "/tag/" + urllib.parse.quote(tag, safe="")
    return {
        "tag": tag,
        "version": tag.lstrip("vV"),
        "name": str(data.get("name") or tag),
        "url": url,
        "published_at": str(data.get("published_at") or ""),
        "body": str(data.get("body") or "")[:4000],
    }


def check_for_update(current, timeout=DEFAULT_TIMEOUT, fetch=None):
    """Check whether a newer release exists; never raises for network errors.

    ``fetch`` may be injected in tests and is called as ``fetch(timeout)``.
    """
    fetch = fetch or fetch_latest_release
    current = str(current or "").strip()
    try:
        release = fetch(timeout)
        if not isinstance(release, dict):
            raise ValueError("unexpected release payload")
        version = str(release.get("version") or "").strip()
        tag = str(release.get("tag") or ("v" + version)).strip()
        url = str(release.get("url") or "").strip()
        if not url.startswith("https://github.com/"):
            url = RELEASES_URL
        newer = is_newer(version or tag, current)
        return {
            "ok": True,
            "current": current,
            "latest": version or tag.lstrip("vV"),
            "tag": tag,
            "name": str(release.get("name") or tag),
            "url": url,
            "published_at": str(release.get("published_at") or ""),
            "newer": bool(newer),
            "error": "",
            "error_kind": "",
            "error_detail": "",
        }
    except Exception as exc:  # noqa: BLE001 - network errors are data here
        return {
            "ok": False,
            "current": current,
            "latest": "",
            "tag": "",
            "name": "",
            "url": RELEASES_URL,
            "published_at": "",
            "newer": False,
            "error": "%s: %s" % (type(exc).__name__, exc),
            "error_kind": _error_kind(exc),
            "error_detail": str(exc)[:300],
        }
