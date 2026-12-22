"""SMTC now-playing + palette. Pure ASCII. Winsdk optional."""
import io
import threading

from PyQt6.QtCore import QObject, pyqtSignal


DEFAULT_PALETTE = [
    (38, 64, 150),      # deep bass
    (52, 180, 215),     # outer silk
    (129, 96, 235),     # inner violet
    (245, 144, 106),    # warm accent
]


def palette_from_image_bytes(data):
    """Extract 4 usable colors from album art.

    Handles monochrome covers (common) by boosting saturation instead of
    discarding everything and falling back to defaults.
    """
    from PIL import Image
    import colorsys
    if not data:
        return list(DEFAULT_PALETTE)
    try:
        img = Image.open(io.BytesIO(data)).convert("RGB")
        img.thumbnail((64, 64))
        q = img.quantize(colors=6, method=Image.Quantize.MEDIANCUT)
        pal = q.getpalette()
        counts = sorted(q.getcolors() or [], reverse=True)
        candidates = []  # (count, r, g, b, sat)
        for cnt, idx in counts:
            r, g, b = pal[idx * 3: idx * 3 + 3]
            mx, mn = max(r, g, b), min(r, g, b)
            sat = 0.0 if mx == 0 else (mx - mn) / mx
            candidates.append((cnt, r, g, b, sat))

        # 1) prefer saturated colors
        colors = []
        for cnt, r, g, b, sat in candidates:
            if sat >= 0.18:
                colors.append((int(r), int(g), int(b)))
            if len(colors) >= 4:
                break

        # 2) if still short (monochrome art), take the strongest remaining
        #    and push saturation + slight hue tint so the viz gets real color
        if len(colors) < 4:
            for cnt, r, g, b, sat in candidates:
                rgb = (int(r), int(g), int(b))
                if rgb in colors:
                    continue
                if sat < 0.18:
                    # boost: convert to hsv, force a usable hue
                    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
                    if s < 0.05:
                        # pure gray — assign a cool/warm tint by luminance
                        if v > 0.6:
                            h = 0.58  # ice blue
                        else:
                            h = 0.72  # deep violet
                    s = max(s, 0.45)
                    v = min(1.0, v * 1.1 + 0.15)
                    r2, g2, b2 = colorsys.hsv_to_rgb(h, s, v)
                    rgb = (int(r2 * 255), int(g2 * 255), int(b2 * 255))
                colors.append(rgb)
                if len(colors) >= 4:
                    break

        while len(colors) < 4:
            colors.append(DEFAULT_PALETTE[len(colors) % len(DEFAULT_PALETTE)])

        # luminance + saturation floor: dark album art yields dark palette
        # colors, which vanish against the black scene. Scale each color up
        # (keeping its hue) into a visible brightness/saturation band.
        boosted = []
        for r, g, b in colors[:4]:
            mx = max(r, g, b)
            if mx < 150:
                k = min(3.0, 150.0 / max(mx, 1))
                r, g, b = r * k, g * k, b * k
            h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
            s = max(s, 0.35)
            v = max(v, 0.55)
            r2, g2, b2 = colorsys.hsv_to_rgb(h, s, v)
            mx = max(r2, g2, b2)
            if mx > 245:
                k = 245.0 / mx
                r2, g2, b2 = r2 * k, g2 * k, b2 * k
            boosted.append((int(r2 * 255), int(g2 * 255), int(b2 * 255)))
        # Turn the strongest cover hue into a designed triad so monochrome
        # or muted sleeves still produce a vivid, coherent colour scene:
        # deep bass / silk outer / violet-leaning inner / warm accent.
        anchor = max(
            boosted[:4],
            key=lambda c: (
                (colorsys.rgb_to_hsv(c[0] / 255, c[1] / 255, c[2] / 255)[1]
                 * (0.55 + 0.45 * colorsys.rgb_to_hsv(
                     c[0] / 255, c[1] / 255, c[2] / 255)[2]))))
        h, s, v = colorsys.rgb_to_hsv(anchor[0] / 255, anchor[1] / 255,
                                      anchor[2] / 255)
        s = max(0.62, s)

        def hsv_rgb(hh, ss, vv):
            r, g, b = colorsys.hsv_to_rgb(hh % 1.0, ss, vv)
            return (int(r * 255), int(g * 255), int(b * 255))

        deep = hsv_rgb(h + 0.06, min(0.95, s + 0.06), 0.82)
        outer = hsv_rgb(h, s, max(0.86, v))
        inner = hsv_rgb(h + 0.17, min(0.92, s + 0.04), 0.92)
        accent = hsv_rgb(h + 0.51, 0.60, 0.96)
        return [deep, outer, inner, accent]
    except Exception:
        return list(DEFAULT_PALETTE)

class Palette:
    """Holds the current palette colors."""

    def __init__(self):
        self.colors = list(DEFAULT_PALETTE)


    @property
    def text(self):
        # readable text: brightest palette color
        if not self.colors:
            return (235, 235, 245)
        return max(self.colors, key=lambda c: c[0] * 0.299 + c[1] * 0.587 + c[2] * 0.114)

    @property
    def glow(self):
        # most saturated color
        if not self.colors:
            return (106, 130, 255)
        return max(self.colors, key=lambda c: max(c) - min(c))


def _listen_smtc(palette, on_art, on_media=None):
    """Blocking SMTC listener loop, run in worker thread."""
    try:
        import winsdk.windows.media.control as wmc
    except Exception:
        return

    async def read_session(session):
        try:
            info = await session.try_get_media_properties_async()
            title = (info.title or "") if info else ""
            artist = (info.artist or "") if info else ""
            data = None
            try:
                stream_ref = info.thumbnail if info else None
                if stream_ref is not None:
                    stream = await stream_ref.open_read_async()
                    from winsdk.windows.storage.streams import Buffer
                    buf = Buffer(stream.size)
                    await stream.read_async(buf, stream.size, 0)
                    data = bytes(buf)
            except Exception:
                data = None
            return title, artist, data
        except Exception:
            return None

    def poll_once():
        """Poll ALL media sessions, return the best one's info.

        get_current_session() returns an arbitrary session — on multi-app
        setups it often points at a stale/empty session while cloudmusic
        is playing. Scoring: playing +2, has title +2, cloudmusic +1.
        """
        try:
            import asyncio

            async def read_meta(session):
                info = await session.try_get_media_properties_async()
                title = (info.title or "") if info else ""
                artist = (info.artist or "") if info else ""
                playing = False
                app = ""
                try:
                    st = str(session.get_playback_info().playback_status)
                    playing = ("PLAYING" in st.upper() or st.strip() == "4")
                except Exception:
                    pass
                try:
                    app = session.source_app_user_model_id or ""
                except Exception:
                    pass
                return title, artist, playing, app

            async def pick():
                mgr = await wmc \
                    .GlobalSystemMediaTransportControlsSessionManager \
                    .request_async()
                sessions = list(mgr.get_sessions())
                best, best_score = None, -1
                for s in sessions:
                    try:
                        t, a, playing, app = await read_meta(s)
                    except Exception:
                        continue
                    score = 0
                    if t.strip():
                        score += 2
                    if playing:
                        score += 2
                    if "cloudmusic" in (app or "").lower():
                        score += 1
                    if score > best_score:
                        best, best_score = s, score
                return best

            session = asyncio.run(pick())
            if session is None:
                return None
            return asyncio.run(read_session(session))
        except Exception:
            return None

    import time
    last_art = None
    last_media = (None, None)
    while True:
        result = poll_once()
        if result:
            title, artist, data = result
            media = (title, artist)
            if on_media is not None and media != last_media:
                last_media = media
                try:
                    on_media(title, artist)
                except Exception:
                    pass
            if data and data != last_art:
                last_art = data
                try:
                    on_art(data)
                except Exception:
                    pass
        else:
            # SMTC empty → fall back to player window titles (NetEase etc.)
            fallback = _read_player_titles()
            if fallback and on_media is not None:
                media = fallback
                if media != last_media:
                    last_media = media
                    try:
                        on_media(media[0], media[1])
                    except Exception:
                        pass
        time.sleep(0.5)


def _read_player_titles():
    """Fallback now-playing via window titles. NetEase: 'id - song (Artist)' style."""
    import re
    try:
        import subprocess
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command",
             "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
             "Get-Process | Where-Object { $_.MainWindowTitle -ne '' } | "
             "ForEach-Object { $_.ProcessName + '|' + $_.MainWindowTitle }"],
            timeout=2.5, creationflags=0x08000000,
        )
        lines = [ln.strip() for ln in out.decode("utf-8", "ignore").splitlines() if ln.strip()]
    except Exception:
        return None

    players = ("cloudmusic", "spotify", "foobar2000", "aimp", "potplayer", "qqmusic", "music")
    for line in lines:
        if "|" not in line:
            continue
        proc, title = line.split("|", 1)
        proc_l = proc.strip().lower()
        title = title.strip()
        if not title:
            continue
        if not any(p in proc_l for p in players):
            continue
        # NetEase / generic: "prefix - Title (Artist)" or "Artist - Title"
        if " - " in title:
            left, right = title.split(" - ", 1)
            right = right.strip()
            m = re.match(r"^(.+?)\s*[（(](.+?)[）)]\s*$", right)
            if m:
                return (m.group(1).strip(), m.group(2).strip())
            return (right, left.strip())
        return (title, "")
    return None


class PaletteWorker(QObject):
    """Background SMTC art -> palette worker."""

    sig_palette = pyqtSignal(list)
    sig_media = pyqtSignal(str, str)  # title, artist
    sig_art = pyqtSignal(bytes)       # raw album art
    sig_cover = pyqtSignal(object)    # QImage — album cover for vinyl mode

    def __init__(self, palette, callback=None, parent=None):
        super().__init__(parent)
        self.palette = palette
        if callback is not None:
            self.sig_palette.connect(callback)
        self._thread = None

    def load_image(self, path):
        """Manually load palette from image file."""
        try:
            with open(path, "rb") as f:
                data = f.read()
        except Exception:
            return
        self._apply(data)

    def refresh_smtc(self):
        """Start background SMTC listener thread (idempotent)."""
        if self._thread and self._thread.is_alive():
            return

        def _run():
            _listen_smtc(self.palette, self._apply, on_media=self._on_media)

        self._thread = threading.Thread(target=_run, daemon=True)
        self._thread.start()

    def _on_media(self, title, artist):
        try:
            self.sig_media.emit(str(title or ""), str(artist or ""))
        except Exception:
            pass

    def _apply(self, data):
        colors = palette_from_image_bytes(data)
        self.palette.colors = list(colors)
        self.sig_palette.emit(list(colors))
        try:
            self.sig_art.emit(bytes(data))
        except Exception:
            pass
        try:
            from PyQt6.QtGui import QImage
            img = QImage()
            if img.loadFromData(bytes(data)):
                self.sig_cover.emit(img)
        except Exception:
            pass
