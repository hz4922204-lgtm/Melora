# -*- coding: utf-8 -*-
"""Spectral Nebula — 3D particle-torus music visualizer.

Why this looks premium (vs flat 2D shapes):
  · real perspective projection (depth → size / brightness / parallax)
  · organic torus topology, not perfect circles/bars
  · cinematic color grade (indigo shadows → teal mids → warm gold highs)
  · volumetric dust with depth fog
  · bass = torus swell, beat = shockwave through the cloud

Paint is crash-proof. Performance: ~2k projected points, batched by depth band.
"""
import math
import random

import numpy as np

from PyQt6.QtCore import Qt, QPointF, QRectF, QTimer
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import QWidget

BAND_SMOOTH_ATTACK = 0.72
BAND_SMOOTH_RELEASE = 0.28

FALLBACK_PALETTE = [
    (70, 200, 255),
    (140, 100, 255),
    (255, 110, 170),
    (255, 190, 90),
]


def _clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def _as_rgb(col):
    try:
        if col is None:
            return FALLBACK_PALETTE[0]
        if isinstance(col, QColor):
            return (col.red(), col.green(), col.blue())
        seq = list(col)
        if len(seq) >= 3:
            r, g, b = seq[0], seq[1], seq[2]
            if isinstance(r, float) and abs(r) <= 1.0:
                r, g, b = r * 255.0, g * 255.0, b * 255.0
            return (int(r) & 255, int(g) & 255, int(b) & 255)
    except Exception:
        pass
    return FALLBACK_PALETTE[0]


def _rgba(col, a):
    r, g, b = _as_rgb(col)
    return QColor(r, g, b, int(max(0, min(255, a))))


def mix_color(c1, c2, t):
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def _shift(col, dh, ds=0.0, dv=0.0):
    import colorsys
    r, g, b = _as_rgb(col)
    h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    h = (h + dh) % 1.0
    s = _clamp(s + ds)
    v = _clamp(v + dv)
    r2, g2, b2 = colorsys.hsv_to_rgb(h, s, v)
    return (int(r2 * 255), int(g2 * 255), int(b2 * 255))


class LatticeViz(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setMinimumSize(320, 200)

        self.palette = list(FALLBACK_PALETTE)
        self.bg_top = (4, 6, 14)
        self.bg_bottom = (1, 2, 6)
        self.transparent = False
        self.hide_hud = False

        self._bands = np.zeros(8, dtype=np.float32)
        self._bands_smooth = np.zeros(8, dtype=np.float32)
        self._beat = 0.0
        self._beat_raw = 0.0
        self._bass = 0.0
        self._mid = 0.0
        self._treble = 0.0
        self._energy = 0.0
        self._vocal = 0.0
        self._intensity = 0.35
        self._time = 0.0
        self._flash = 0.0
        self._shake = 0.0
        self._preset = 0          # 0=nebula, 1=blackhole, 2=wireframe
        self._nowplaying = ""
        self._bg_art = None       # QImage from album art (faint bg)
        self._density = 1.0       # dynamic: intro sparse → chorus dense

        # starfield
        rng2 = np.random.default_rng(17)
        self._stars = rng2.random((90, 3)).astype(np.float32)

        # torus point cloud
        rng = np.random.default_rng(9)
        self._U = 84
        self._V = 18
        us = (np.arange(self._U) / self._U) * math.tau
        vs = (np.arange(self._V) / self._V) * math.tau
        uu, vv = np.meshgrid(us, vs, indexing="ij")
        self._uu = uu.reshape(-1).astype(np.float32)
        self._vv = vv.reshape(-1).astype(np.float32)
        self._n_torus = self._uu.size
        self._phase = rng.uniform(0, math.tau, self._n_torus).astype(np.float32)

        # trail prev positions
        self._prev_sx = None
        self._prev_sy = None

        # lyric text
        self._lyric_text = ""
        self._lyric_prev = ""
        self._lyric_next = ""
        self._lyric_fade = 1.0
        self._lyric_pts = None
        self._lyric_strength = 0.0

        # NO internal timer — main drives every frame
        self._timer = None

    def _draw_stars(self, p, w, h, bass, inten):
        """Sparse starfield — cheap, adds depth."""
        t = self._time
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(len(self._stars)):
            x, y, b = self._stars[i]
            sx = (x + math.sin(t * 0.03 + y * 8) * 0.006) * w
            sy = (y + math.cos(t * 0.02 + x * 7) * 0.005) * h
            tw = 0.4 + 0.6 * math.sin(t * 1.1 + x * 18 + y * 11)
            a = int(8 + 36 * b * tw * (0.6 + 0.5 * inten))
            p.setBrush(QColor(185, 210, 255, max(0, min(255, a))))
            p.drawRect(QRectF(sx - 0.6, sy - 0.6, 1.2, 1.2))

    def _draw_shockwave(self, p, cx, cy, scale, bass, inten):
        """Beat shockwave rings — cheap elliptical pulses."""
        if self._beat < 0.12 and bass < 0.5:
            return
        t = self._time
        pal = self._pal()
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(3):
            phase = (t * 0.7 + i * 0.33) % 1.0
            radius = scale * (0.14 + phase * 0.55)
            fade = (1.0 - phase) ** 1.8
            alpha = int((24 + 80 * self._beat + 50 * bass) * fade * (0.7 + 0.5 * inten))
            if alpha < 3:
                continue
            p.setPen(QPen(_rgba(pal[i % len(pal)], alpha), 1.0 + fade * 1.8))
            p.drawEllipse(QPointF(cx, cy), radius, radius * 0.72)

    def _draw_sparks(self, p, cx, cy, scale, treble, inten):
        """High-freq spark streaks — few, fast, adds energy."""
        if treble < 0.15:
            return
        t = self._time
        beat = self._beat
        p.setPen(Qt.PenStyle.NoPen)
        rng = random.Random(int(t * 50) & 0xFFFF)
        n = int(12 + 40 * treble * (0.4 + inten))
        for _ in range(n):
            ang = rng.uniform(0, math.tau)
            r0 = scale * (0.20 + rng.random() * 0.30)
            life = (rng.random() + t * (1.2 + inten * 1.8)) % 1.0
            r = r0 + life * scale * 0.20
            x = cx + math.cos(ang) * r
            y = cy + math.sin(ang) * r
            a = int((1.0 - life) * (50 + 120 * treble + 70 * beat))
            p.setBrush(QColor(255, 240, 215, max(0, min(255, a))))
            sz = 0.8 + rng.random() * 1.4
            p.drawEllipse(QPointF(x, y), sz, sz)

        # trail: previous-frame positions for motion streaks
        self._prev_sx = None
        self._prev_sy = None

        # ---- lyric particle text ----
        self._lyric_text = ""
        self._lyric_prev = ""
        self._lyric_next = ""
        self._lyric_fade = 1.0
        self._lyric_pts = None
        self._lyric_strength = 0.0

        # ---- 3D dense particle torus (reference: glowing particle torus) ----
        rng = np.random.default_rng(9)
        self._U = 96
        self._V = 22           # → 2112 points (still fast)
        us = (np.arange(self._U) / self._U) * math.tau
        vs = (np.arange(self._V) / self._V) * math.tau
        uu, vv = np.meshgrid(us, vs, indexing="ij")
        self._uu = uu.reshape(-1).astype(np.float32)
        self._vv = vv.reshape(-1).astype(np.float32)
        self._n_torus = self._uu.size
        self._phase = rng.uniform(0, math.tau, self._n_torus).astype(np.float32)

        # ---- 3D dust cloud (parallax particles) ----
        self._n_dust = 280
        self._dust_xyz = rng.uniform(-2.2, 2.2, (self._n_dust, 3)).astype(np.float32)
        self._dust_xyz[:, 2] *= 0.55
        self._dust_vel = rng.uniform(-0.002, 0.002, (self._n_dust, 3)).astype(np.float32)
        self._dust_size = rng.uniform(0.35, 1.0, self._n_dust).astype(np.float32)
        self._dust_hue = rng.uniform(0.0, 1.0, self._n_dust).astype(np.float32)

        # NO internal timer — main drives every frame (avoids double delay)
        self._timer = None

    # ---------------- data ----------------
    def _pal(self):
        return self.palette if self.palette else list(FALLBACK_PALETTE)

    def set_palette(self, colors):
        cleaned = [_as_rgb(c) for c in (colors or [])]
        self.palette = cleaned if cleaned else list(FALLBACK_PALETTE)
        self.update()

    def set_nowplaying(self, text):
        self._nowplaying = text or ""

    def set_lyric(self, text, prev=None, nxt=None):
        """Premium lyric display: prev/current/next with fade."""
        text = (text or "").strip()
        self._lyric_prev = (prev or "").strip()
        self._lyric_next = (nxt or "").strip()
        if text != self._lyric_text:
            self._lyric_text = text
            self._lyric_fade = 0.0   # fade in new line
        # no particle morph — text is the subtitle

    def _pick_font(self, size, bold=False):
        from PyQt6.QtGui import QFont
        for name in ("Microsoft YaHei", "Malgun Gothic", "Noto Sans CJK SC",
                     "Segoe UI", "Arial"):
            f = QFont(name, size)
            if bold:
                f.setBold(True)
            # prefer one that actually has glyphs for our text later
            return f
        return QFont(size)

    def _sample_text(self, text, w=720, h=180):
        """Render text offscreen, return Nx2 glyph sample points."""
        try:
            from PyQt6.QtGui import QImage, QPainter, QColor
            img = QImage(w, h, QImage.Format.Format_ARGB32)
            img.fill(QColor(0, 0, 0, 255))
            p = QPainter(img)
            f = self._pick_font(46, bold=True)
            p.setFont(f)
            p.setPen(QColor(255, 255, 255))
            fm = p.fontMetrics()
            tw = fm.horizontalAdvance(text[:36])
            th = fm.height()
            x0 = max(0, (w - tw) // 2)
            y0 = (h + th) // 2 - fm.descent()
            p.drawText(x0, y0, text[:36])
            p.end()
            pts = []
            for y in range(0, h, 2):
                for x in range(0, w, 2):
                    if img.pixelColor(x, y).red() > 50:
                        pts.append((float(x), float(y)))
            if not pts:
                return None
            step = max(1, len(pts) // 700)
            import numpy as np
            return np.array(pts[::step], dtype=np.float32)
        except Exception:
            return None
        self.update()

    def set_art_background(self, qimage):
        """Faint album-art backdrop (very low opacity)."""
        try:
            if qimage is not None and not qimage.isNull():
                self._bg_art = qimage.scaled(640, 360, Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation)
            else:
                self._bg_art = None
        except Exception:
            self._bg_art = None

    def set_background(self, top, bottom):
        self.bg_top = _as_rgb(top)
        self.bg_bottom = _as_rgb(bottom)
        self.update()

    def set_transparent(self, on: bool) -> None:
        self.transparent = bool(on)
        self.update()

    def set_audio(self, bands, beat, bass=None, mid=None, treble=None, energy=None, intensity=None, vocal=None, **kwargs):
        # dynamic density: track energy history → intro/chorus/outro
        try:
            e = float(energy) if energy is not None else 0.0
        except Exception:
            e = 0.0
        hist = getattr(self, "_energy_hist", [])
        hist.append(e)
        if len(hist) > 120:
            hist.pop(0)
        self._energy_hist = hist
        avg_e = sum(hist) / max(1, len(hist))
        # density follows relative energy: quiet = sparse, loud = dense
        self._density = 0.35 + 0.65 * min(1.0, e / (avg_e + 0.08))
        try:
            arr = np.asarray(bands, dtype=np.float32).reshape(-1)
        except Exception:
            arr = np.zeros(8, dtype=np.float32)
        if arr.size == 0:
            arr = np.zeros(8, dtype=np.float32)
        arr = np.nan_to_num(arr, nan=0.0, posinf=1.0, neginf=0.0)
        self._bands = np.clip(arr, 0.0, 1.0)
        try:
            b = float(beat)
        except Exception:
            b = 0.0
        self._beat_raw = max(0.0, min(1.5, b if math.isfinite(b) else 0.0))

        def _f(v, fb):
            if v is None:
                return fb
            try:
                x = float(v)
            except Exception:
                return fb
            return max(0.0, min(1.0, x if math.isfinite(x) else fb))

        n = len(self._bands)
        if bass is None:
            bass = float(self._bands[: max(1, n // 6)].mean()) if n else 0.0
        if mid is None:
            mid = float(self._bands[n // 6: n // 2].mean()) if n > 2 else 0.0
        if treble is None:
            treble = float(self._bands[n // 2:].mean()) if n > 2 else 0.0
        if energy is None:
            energy = float(self._bands.mean()) if n else 0.0
        self._bass = _f(bass, 0.0)
        self._mid = _f(mid, 0.0)
        self._treble = _f(treble, 0.0)
        self._energy = _f(energy, 0.0)
        # 人声主调 — falls back to mid band
        self._vocal = _f(vocal, self._mid if vocal is None else 0.0)
        if intensity is not None:
            self._intensity = _f(intensity, self._intensity)

    def _tick(self):
        self._time += 0.033   # matches main's 33ms clock
        try:
            if self._bands_smooth.shape != self._bands.shape:
                self._bands_smooth = np.zeros_like(self._bands)
            delta = self._bands - self._bands_smooth
            k = np.where(delta > 0, 0.55, 0.22).astype(np.float32)
            self._bands_smooth += delta * k

            self._beat = max(self._beat * 0.84, self._beat_raw)
            self._beat_raw *= 0.38
            self._flash = max(self._flash * 0.78, self._beat * 0.85)

            def follow(attr, raw, up=0.45, down=0.12):
                prev = getattr(self, attr, raw)
                k = up if raw > prev else down
                val = prev + (raw - prev) * k
                setattr(self, attr, val)
                return val

            self._bass_s = follow("_bass_s", self._bass, 0.72, 0.16)
            self._mid_s = follow("_mid_s", self._mid, 0.68, 0.18)
            self._treble_s = follow("_treble_s", self._treble, 0.75, 0.20)
            self._vocal_s = follow("_vocal_s", self._vocal, 0.70, 0.18)
            self._int_s = follow("_int_s", self._intensity, 0.06, 0.03)
        except Exception:
            pass
        self.update()

    # ---------------- paint ----------------
    def paintEvent(self, event):
        try:
            p = QPainter(self)
            self._paint_field(p, self.width(), self.height())
            p.end()
        except Exception:
            import traceback
            traceback.print_exc()
            try:
                p = QPainter(self)
                p.fillRect(self.rect(), QColor(4, 6, 12, 255))
                p.end()
            except Exception:
                pass

    def _paint_field(self, p, w, h):
        if w <= 0 or h <= 0:
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)  # points don't need AA → faster

        bass = getattr(self, "_bass_s", self._bass)
        mid = getattr(self, "_mid_s", self._mid)
        treble = getattr(self, "_treble_s", self._treble)
        vocal = getattr(self, "_vocal_s", self._vocal)
        inten = getattr(self, "_int_s", self._intensity)

        # camera breathe + gentle shake (keep it SMOOTH)
        self._shake = self._shake * 0.90 + (bass * 0.20 + self._beat * 0.30) * 0.10
        shake_x = math.sin(self._time * 11.0) * self._shake * 2.5
        shake_y = math.cos(self._time * 9.0) * self._shake * 2.5
        breathe = 1.0 + 0.025 * math.sin(self._time * 1.3) + 0.045 * bass

        cx, cy = w * 0.5 + shake_x, h * 0.5 + shake_y
        scale = min(w, h) * breathe

        self._draw_void(p, w, h, cx, cy, scale, bass, inten)
        self._draw_stars(p, w, h, bass, inten)
        self._draw_torus(p, w, h, cx, cy, scale, bass, mid, treble, vocal, inten)
        self._draw_freq_ring(p, cx, cy, scale, inten)
        self._draw_shockwave(p, cx, cy, scale, bass, inten)
        self._draw_sparks(p, cx, cy, scale, treble, inten)
        self._draw_core_glow(p, cx, cy, scale, bass, vocal, inten)
        self._draw_pixbars(p, w, h, bass, inten)
        self._draw_nowplaying(p, w, h)
        if not self.hide_hud:
            self._draw_hud(p, w, h)

    # ---- cinematic void ----
    def _draw_void(self, p, w, h, cx, cy, scale, bass, inten):
        if self.transparent:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            p.fillRect(0, 0, w, h, Qt.GlobalColor.transparent)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

        pal = self._pal()
        # solid only (radial fill was 13ms)
        bg = mix_color(self.bg_top, _as_rgb(pal[0]), 0.04 + 0.08 * bass)
        p.fillRect(0, 0, w, h, QColor(*bg))

        if self._flash > 0.02:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
            p.fillRect(0, 0, w, h, QColor(200, 220, 255, int(self._flash * 28)))
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    # ---- 3D dust with parallax ----
    def _draw_dust(self, p, cx, cy, scale, bass, inten):
        """Volumetric dust: depth → size & brightness. Cheap: single-pass rects."""
        t = self._time
        pal = self._pal()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        p.setPen(Qt.PenStyle.NoPen)

        # rotate cloud slowly (yaw)
        yaw = t * 0.12
        cy_, sy_ = math.cos(yaw), math.sin(yaw)
        pitch = 0.35 + 0.1 * math.sin(t * 0.08)
        cx_, sx_ = math.cos(pitch), math.sin(pitch)

        xyz = self._dust_xyz.copy()
        # drift
        xyz += self._dust_vel * (1.0 + inten * 2.0)
        # recycle
        too_far = np.abs(xyz).max(axis=1) > 2.6
        xyz[too_far] = np.random.default_rng(int(t * 10) % 1000).uniform(-1.5, 1.5, (int(too_far.sum()), 3))
        self._dust_xyz = xyz

        # project
        x1 = xyz[:, 0] * cy_ + xyz[:, 2] * sy_
        z1 = -xyz[:, 0] * sy_ + xyz[:, 2] * cy_
        y1 = xyz[:, 1] * cx_ - z1 * sx_
        z2 = xyz[:, 1] * sx_ + z1 * cx_ + 3.6

        f = scale * 0.42 / np.maximum(z2, 0.4)
        sx = cx + x1 * f
        sy = cy - y1 * f
        depth = np.clip(1.35 - z2 * 0.22, 0.15, 1.2)

        n = self._n_dust
        for i in range(n):
            if z2[i] < 0.5:
                continue
            s = self._dust_size[i] * (1.1 + bass * 0.8) * depth[i]
            a = int(max(0, min(255, (14 + 70 * self._beat + 36 * bass) * depth[i] * self._dust_size[i])))
            # cinematic dust: cool blue-white
            col = mix_color(pal[0], (220, 230, 255), 0.35 + 0.3 * self._dust_hue[i])
            p.setBrush(_rgba(col, a))
            r = max(0.8, s * 1.6)
            # rect is faster than ellipse
            p.drawRect(QRectF(sx[i] - r, sy[i] - r, r * 2, r * 2))

        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    # ---- 3D SPECTRAL TORUS ----
    def _draw_torus(self, p, w, h, cx, cy, scale, bass, mid, treble, vocal, inten):
        """3D particle torus.

        Layer roles:
          vocal  → torus body brightness / size   (人声主调)
          bass   → inner ring + core swell
          treble → outer halo / spark size
          freq   → tube radius around the ring    (频率可见)
          beat   → flash + shockwave              (节奏可见)
        """
        t = self._time
        bands = self._bands_smooth
        n_b = max(1, len(bands))
        pal = self._pal()
        beat = self._beat

        # animated 3D orientation
        # keep a flattering tilt — never fully edge-on (that kills the 3D read)
        yaw = t * 0.18 + 0.35 * math.sin(t * 0.10)
        pitch = 0.72 + 0.14 * math.sin(t * 0.08) + 0.08 * bass   # always tilted
        roll = t * 0.05
        cy_, sy_ = math.cos(yaw), math.sin(yaw)
        cx_, sx_ = math.cos(pitch), math.sin(pitch)
        cr, sr = math.cos(roll), math.sin(roll)

        R = 1.10 + 0.14 * bass + 0.10 * vocal + 0.05 * beat
        r0 = 0.28 + 0.12 * vocal + 0.08 * mid + 0.04 * beat
        # PRESET morphing: 0=nebula (torus), 1=blackhole (tight ring), 2=wireframe (wide flat)
        pre = getattr(self, "_preset", 0)
        if pre == 1:      # blackhole: tighter, flatter
            R *= 0.72
            r0 *= 1.35
        elif pre == 2:    # wireframe: wide, thin
            R *= 1.35
            r0 *= 0.55

        # dense torus, spectrum-modulated tube
        uu = self._uu
        vv = self._vv
        ph = self._phase
        band_idx = ((uu / math.tau) * n_b).astype(np.int32) % n_b
        amp = bands[band_idx]

        # SHAPE LANGUAGE by genre (intensity):
        #   ballad  → smooth, low-noise, gentle undulation
        #   rock    → jagged, high-frequency ripples, aggressive
        jag = inten * inten   # 0..1, accelerates toward rock
        wob_smooth = 0.018 * np.sin(t * 1.1 + ph) + 0.030 * amp * np.sin(t * 1.8 + ph * 1.2)
        # PERLIN-LIKE organic noise (2 octaves — cheap but organic)
        n_amp = 0.010 + 0.090 * inten * inten
        n_freq = 1.1 + 2.4 * inten
        noise = (
            np.sin(uu * 2.3 + vv * 1.7 + t * n_freq + ph * 0.4) * 0.65
            + np.sin(uu * 5.1 - vv * 3.2 + t * (n_freq * 1.5)) * 0.35
        )
        wob = wob_smooth + noise * n_amp
        tube = r0 * (0.75 + 0.75 * amp + wob + 0.12 * vocal + 0.06 * beat)

        # rock also gets sharper angular displacement in z
        z_jag = 0.14 * jag * np.sin(uu * 22.0 + t * 5.0 + ph * 2.0) * amp

        x = (R + tube * np.cos(vv)) * np.cos(uu)
        y = (R + tube * np.cos(vv)) * np.sin(uu)
        z = tube * np.sin(vv) * 1.15 + z_jag

        # roll
        x2 = x * cr - y * sr
        y2 = x * sr + y * cr
        # yaw
        x3 = x2 * cy_ + z * sy_
        z3 = -x2 * sy_ + z * cy_
        # pitch
        y4 = y2 * cx_ - z3 * sx_
        z4 = y2 * sx_ + z3 * cx_

        z4 = z4 + 3.2
        z4 = np.maximum(z4, 0.45)
        f = scale * 1.15 / z4
        sx = cx + x3 * f
        sy = cy - y4 * f

        depth = np.clip(1.4 - z4 * 0.24, 0.12, 1.25)

        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        p.setPen(Qt.PenStyle.NoPen)

        d = depth
        u_norm = (self._uu / math.tau) % 1.0
        pal_a = np.array(_as_rgb(pal[0]), dtype=np.float32)
        pal_b = np.array(_as_rgb(pal[min(1, len(pal) - 1)]), dtype=np.float32)
        pal_c = np.array(_as_rgb(pal[min(2, len(pal) - 1)]), dtype=np.float32)
        w1 = np.clip(1.0 - np.abs(u_norm - 0.15) * 2.8, 0, 1)
        w2 = np.clip(1.0 - np.abs(u_norm - 0.50) * 2.8, 0, 1)
        w3 = np.clip(1.0 - np.abs(u_norm - 0.85) * 2.8, 0, 1)
        wsum = w1 + w2 + w3 + 1e-5
        base = (pal_a * w1[:, None] + pal_b * w2[:, None] + pal_c * w3[:, None]) / wsum[:, None]
        warm = np.array((255, 210, 160), dtype=np.float32)
        cool = np.array((160, 210, 255), dtype=np.float32)
        base = base * (1.0 - vocal * 0.35) + warm * (vocal * 0.35)
        base = base * (1.0 - 0.18 * amp[:, None]) + 255.0 * (0.18 * amp[:, None])
        base = base * (0.45 + 0.55 * d)[:, None] + cool[None, :] * (0.08 * (1.0 - d))[:, None]
        cols = base

        br = np.clip(
            (0.35 + 0.95 * vocal + 0.55 * d + 0.45 * amp)
            * (0.65 + 0.55 * inten) * (1.0 + 1.15 * beat),
            0, 2.8,
        )

        # ---- lyric text morph (BEFORE splat coords) ----
        self._lyric_strength *= 0.986
        if self._lyric_text:
            self._lyric_strength = max(self._lyric_strength, 0.55)
        ls = self._lyric_strength
        if ls > 0.02 and self._lyric_pts is not None:
            n_pts = len(self._lyric_pts)
            n_part = len(sx)
            idx = np.arange(n_part) % n_pts
            tx = self._lyric_pts[idx, 0] * w / 720.0
            ty = self._lyric_pts[idx, 1] * h / 180.0 + cy - h * 0.18
            sx = sx * (1 - ls) + tx * ls
            sy = sy * (1 - ls) + ty * ls
            br = br * (1.0 + 1.1 * ls)
            cols = cols * (1.0 - 0.3 * ls) + 255.0 * (0.3 * ls)

        # ---- NUMPY SPLAT ----
        full_w, full_h = int(w), int(h)
        sp = 0.32 if full_w * full_h > 900_000 else 0.45
        W, H = max(64, int(full_w * sp)), max(64, int(full_h * sp))
        sxf = sx * sp
        syf = sy * sp
        buf = np.zeros((H, W, 3), dtype=np.float32)

        # (trails removed for framerate — motion still smooth via band smoothing)

        ix = np.round(sxf).astype(np.int32)
        iy = np.round(syf).astype(np.int32)
        ok = (ix >= 0) & (ix < W) & (iy >= 0) & (iy < H)
        ix, iy = ix[ok], iy[ok]
        cbr = cols[ok] * br[ok][:, None]

        # single-pixel splat (max speed)
        buf[iy, ix] += cbr
        # cheap 4-neighbour using direct clip
        xx = np.clip(ix + 1, 0, W - 1); buf[iy, xx] += cbr * 0.35
        xx = np.clip(ix - 1, 0, W - 1); buf[iy, xx] += cbr * 0.35
        yy = np.clip(iy + 1, 0, H - 1); buf[yy, ix] += cbr * 0.35
        yy = np.clip(iy - 1, 0, H - 1); buf[yy, ix] += cbr * 0.35

        out = np.clip(buf * 1.15, 0, 255).astype(np.uint8)
        self._pix = out
        img = QImage(out.tobytes(), W, H, W * 3, QImage.Format.Format_RGB888)
        if sp != 1.0:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            p.drawImage(0, 0, img.scaled(full_w, full_h, Qt.AspectRatioMode.IgnoreAspectRatio,
                                         Qt.TransformationMode.FastTransformation))
        else:
            p.drawImage(0, 0, img)

        # (plexus removed — spokes looked cheap)

    # ---- spectrum as flowing arcs (not cheap radial bars) ----
    def _draw_freq_ring(self, p, cx, cy, scale, inten):
        """Minimal energy ring — cheap version (QPainterPath arcs were 14ms)."""
        bands = self._bands_smooth
        n = max(1, len(bands))
        t = self._time
        beat = self._beat
        pal = self._pal()
        p.setBrush(Qt.BrushStyle.NoBrush)

        n_seg = 16
        base_r = scale * 0.16
        for seg in range(n_seg):
            u = seg / n_seg
            v = float(bands[int(u * (n - 1)) % n])
            ang = -math.pi / 2 + u * math.tau + t * 0.05
            r = base_r * (1.0 + 0.6 * v + 0.2 * beat)
            x = cx + math.cos(ang) * r
            y = cy + math.sin(ang) * r
            col = pal[seg % len(pal)]
            a = int(max(0, min(255, (40 + 160 * v) * (0.5 + 0.5 * inten))))
            p.setPen(QPen(_rgba(col, a), 1.5 + v * 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(cx + math.cos(ang) * base_r * 0.7,
                               cy + math.sin(ang) * base_r * 0.7),
                       QPointF(x, y))
    def _draw_shockwave(self, p, cx, cy, scale, bass, inten):
        if self._beat < 0.10 and bass < 0.5:
            return
        pal = self._pal()
        t = self._time
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        p.setBrush(Qt.BrushStyle.NoBrush)

        n_rings = 3 if inten < 0.55 else 4
        for i in range(n_rings):
            phase = (t * (0.55 + 0.25 * inten) + i * 0.25) % 1.0
            radius = scale * (0.10 + phase * 0.62)
            fade = (1.0 - phase) ** 1.8
            alpha = int((30 + 110 * self._beat + 70 * bass) * fade * (0.7 + 0.5 * inten))
            if alpha < 2:
                continue
            # slight ellipse = perspective
            p.setPen(QPen(_rgba(pal[i % len(pal)], alpha), 1.0 + fade * 2.2))
            p.drawEllipse(QPointF(cx, cy), radius, radius * 0.72)

        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    # ---- soft core bloom ----
    def _draw_core_glow(self, p, cx, cy, scale, bass, vocal, inten):
        """Energy core — 2-pass only (4 passes was 23ms)."""
        pal = self._pal()
        t = self._time
        c0 = mix_color(pal[0], (255, 210, 160), 0.25 + 0.55 * vocal)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        breathe = 1.0 + 0.08 * math.sin(t * 1.1) + 0.25 * bass + 0.20 * vocal

        for scale_f, alpha in ((1.2, 30 + 70 * bass + 50 * vocal),
                               (0.45, 90 + 100 * bass)):
            rr = scale * 0.09 * scale_f * breathe * (0.9 + 0.3 * inten)
            rg = QRadialGradient(QPointF(cx, cy), rr)
            rg.setColorAt(0.0, _rgba(_shift(c0, 0.0, 0.2, 0.35), int(min(255, alpha))))
            rg.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setBrush(QBrush(rg))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(cx, cy), rr, rr)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    # ---- faint album-art backdrop ----
    def _draw_art_bg(self, p, w, h):
        if self._bg_art is None:
            return
        try:
            p.setOpacity(0.06)   # barely there — just a color cast
            iw = self._bg_art.width()
            ih = self._bg_art.height()
            # cover-fit
            s = max(w / iw, h / ih)
            dw, dh = iw * s, ih * s
            p.drawImage(int((w - dw) / 2), int((h - dh) / 2),
                        self._bg_art.scaled(int(dw), int(dh),
                                            Qt.AspectRatioMode.IgnoreAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation))
            p.setOpacity(1.0)
        except Exception:
            pass

    # ---- now-playing + lyrics (bottom-left, no overlap) ----
    def _draw_nowplaying(self, p, w, h):
        try:
            from PyQt6.QtGui import QFont
            x0 = 24
            self._lyric_fade = min(1.0, getattr(self, "_lyric_fade", 1.0) + 0.10)
            fade = self._lyric_fade

            # prev (faint)  y = h-88
            if getattr(self, "_lyric_prev", ""):
                p.setFont(QFont("Microsoft YaHei", 11))
                p.setPen(QColor(185, 195, 220, int(55 * fade)))
                p.drawText(x0, h - 88, self._lyric_prev[:48])
            # current (bright)  y = h-62
            if self._lyric_text:
                p.setFont(QFont("Microsoft YaHei", 18, QFont.Weight.DemiBold))
                p.setPen(QColor(235, 242, 255, int(240 * fade)))
                p.drawText(x0, h - 62, self._lyric_text[:42])
            # next (dim)  y = h-38
            if getattr(self, "_lyric_next", ""):
                p.setFont(QFont("Microsoft YaHei", 11))
                p.setPen(QColor(185, 195, 220, int(65 * fade)))
                p.drawText(x0, h - 38, self._lyric_next[:48])
            # nowplaying (song - artist)  y = h-16  — clearly separated
            if self._nowplaying:
                p.setFont(QFont("Microsoft YaHei", 9))
                p.setPen(QColor(180, 195, 220, 75))
                p.drawText(x0, h - 16, self._nowplaying[:80])
                # prev (faint, top of block)
                if getattr(self, "_lyric_prev", ""):
                    p.setFont(QFont("Microsoft YaHei", 11))
                    p.setPen(QColor(190, 200, 225, int(50 * fade)))
                    p.drawText(x0, h - 92, self._lyric_prev[:46])
        except Exception:
            pass

    # ---- starfield / nebula background ----
    def _draw_stars(self, p, w, h, bass, inten):
        # vectorized: draw as one path of tiny rects is still slow —
        # just a handful of the brightest stars
        t = self._time
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(0, len(self._stars), 2):
            x, y, b = self._stars[i]
            xf, yf, bf = float(x), float(y), float(b)
            sx = (xf + math.sin(t * 0.03 + yf * 8) * 0.008) * w
            sy = (yf + math.cos(t * 0.02 + xf * 7) * 0.006) * h
            tw = 0.45 + 0.55 * math.sin(t * 0.9 + xf * 20 + yf * 13)
            a = int(6 + 30 * bf * tw)
            p.setBrush(QColor(180, 205, 255, max(0, min(255, a))))
            p.drawRect(QRectF(sx - 0.7, sy - 0.7, 1.4, 1.4))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    # ---- high-frequency sparks (火星飞溅) ----
    def _draw_sparks(self, p, cx, cy, scale, treble, inten):
        """Treble → flying spark streaks. Rock gets more, ballad fewer."""
        if treble < 0.12:
            return
        t = self._time
        pal = self._pal()
        beat = self._beat
        n = int(18 + 70 * treble * (0.5 + inten))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        p.setPen(Qt.PenStyle.NoPen)

        rng = random.Random(int(t * 60) & 0xFFFF)
        for i in range(n):
            ang = rng.uniform(0, math.tau)
            # start near the ring, fly outward
            r0 = scale * (0.18 + rng.random() * 0.35)
            speed = scale * (0.01 + 0.06 * treble * (0.5 + inten))
            life = (rng.random() + t * (1.5 + inten * 2.0)) % 1.0
            r = r0 + life * speed * 12.0
            x = cx + math.cos(ang) * r
            y = cy + math.sin(ang) * r
            a = int((1.0 - life) * (80 + 160 * treble + 90 * beat))
            col = (255, 240, 210) if rng.random() > 0.5 else (200, 225, 255)
            p.setBrush(_rgba(col, max(0, min(255, a))))
            sz = 0.8 + rng.random() * 1.8
            p.drawEllipse(QPointF(x, y), sz, sz)
            # streak
            if life < 0.6:
                dx = math.cos(ang) * 8 * (1 + inten)
                dy = math.sin(ang) * 8 * (1 + inten)
                p.setPen(QPen(_rgba(col, int(a * 0.5)), 1.0))
                p.drawLine(QPointF(x, y), QPointF(x - dx, y - dy))
                p.setPen(Qt.PenStyle.NoPen)

        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    def _draw_pixbars(self, p, w, h, bass, inten):
        """Bottom spectrum: thin bars + waveform overlay (dynamic but refined)."""
        bands = self._bands_smooth
        n = max(1, len(bands))
        t = self._time
        pal = self._pal()
        base_y = h * 0.955
        max_h = h * 0.13

        # --- thin spectrum bars (color by palette, height = energy) ---
        count = min(64, max(32, w // 22))
        bw = w / count
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(count):
            u = i / count
            v = float(bands[int(u * (n - 1)) % n])
            bh = max_h * (0.05 + v * 0.95 * (1.0 + 0.35 * bass))
            x = i * bw
            col = pal[i % len(pal)]
            a = int(35 + 175 * v * (0.55 + 0.55 * inten))
            p.setBrush(_rgba(col, a))
            p.drawRect(QRectF(x + 1, base_y - bh, max(1.5, bw - 2), bh))

        # --- waveform line over the bars (the "ribbon") ---
        steps = min(72, w // 16)
        p.setBrush(Qt.BrushStyle.NoBrush)
        pts = []
        for i in range(steps + 1):
            u = i / steps
            v = float(bands[int(u * (n - 1)) % n])
            pts.append((u * w, base_y - v * max_h * (1.0 + 0.35 * bass)))
        p.setPen(QPen(_rgba(pal[0], 55), 1.4))
        for i in range(len(pts) - 1):
            p.drawLine(QPointF(*pts[i]), QPointF(*pts[i + 1]))

        # baseline
        p.setPen(QPen(QColor(150, 185, 230, 30), 1.0))
        p.drawLine(QPointF(0, base_y), QPointF(w, base_y))

    def _draw_hud(self, p, w, h):
        m = min(w, h) * 0.028
        arm = min(w, h) * 0.034
        p.setPen(QPen(QColor(200, 220, 255, 32), 1.0))
        for x, y, sx, sy in (
            (m, m, 1, 1),
            (w - m, m, -1, 1),
            (m, h - m, 1, -1),
            (w - m, h - m, -1, -1),
        ):
            p.drawLine(QPointF(x, y), QPointF(x + arm * sx, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + arm * sy))
