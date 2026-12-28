# -*- coding: utf-8 -*-
"""GPU particle music visualizer — "Silk Orbit".

Environment facts this code is built around (PyQt6 6.11 / Qt 6.11 / Windows,
driver context 4.6 Compatibility):
  * PyQt6 only binds QOpenGLFunctions_2_0/2_1/4_1_Core. A 2.1-compat
    functions object is a function-pointer loader; #version 330 shaders
    still compile on the 4.6 compatibility context.
  * gl_PointCoord is broken here, so round falloff is computed from
    gl_FragCoord against a per-vertex window-space centre.
  * We never bind an FBO (it makes Qt present a stale buffer). The soft
    bloom is therefore built from layered additive point sprites instead of
    a post-process pass.

Visual language — one double-armed galaxy, everything lives inside it:
  bass   -> a slow breathing tide: the two arms swell outward, the warm
            core blooms, and the whole disc takes a deeper tone on a beat
  mids   -> the spiral itself: rotation, radial silk ripples, colour drift
  treble -> small warm fireflies born *inside the two arms*, twinkling
  vocal  -> peach/rose warmth in the core and inner arm spines
  arms   -> two luminous audio ribbons follow the arm centrelines; a
            travelling light wave runs outward along them with the music
  beat   -> damped spring; nothing teleports and no random camera shake.
There is no separate outer equalizer halo: every visual layer belongs to
the same tilted galactic plane.
"""
import colorsys
import math
import os
import sys
import time

import numpy as np

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QVector3D
from PyQt6.QtOpenGL import (
    QOpenGLBuffer,
    QOpenGLShader,
    QOpenGLShaderProgram,
    QOpenGLVersionFunctionsFactory,
    QOpenGLVersionProfile,
)
from PyQt6.QtOpenGLWidgets import QOpenGLWidget

# ---------------------------------------------------------------- layers ----
N_GAL = 15500     # soft two-stream vortex: filled disk, no empty arms
# Large additive core sprites plateau to a hard white disc on this driver
# once their alpha accumulates, so the bloom lives in the background shader
# instead and this slot is intentionally empty.
N_GLOW = 0
N_NUC = 336       # compact bright nucleus
N_FLARE = 140     # anamorphic ray dust
N_CORE = N_GLOW + N_NUC + N_FLARE
N_SPARK = 900     # fireflies scattered *inside* both spiral arms
N_STAR = 520      # screen-space background stars
N_RIB_PER = 180   # points along each arm spine
N_RIBBON = 2 * N_RIB_PER
N_SPINE_VERTS = (N_RIBBON - 1) * 2

G0 = 0
G1 = N_GAL
T0 = G1
T1 = T0 + N_STAR
E0 = T1
E1 = E0 + N_RIBBON
S0 = E1
S1 = S0 + N_SPARK
C0 = S1
C1 = C0 + N_CORE
N_TOT = C1

STRIDE_FLT = 7    # x, y, r, g, b, a, size
MAX_GL_POINT = 220.0

BG = (0.009, 0.012, 0.032, 1.0)

# ------------------------------------------------------------- shaders ------
VERT_P = """
#version 330 core
layout(location=0) in vec2 aPos;
layout(location=1) in vec4 aColor;
layout(location=2) in float aSize;
uniform vec2 uViewport;
uniform float uMaxSize;
out vec4 vColor;
out vec2 vCenterWin;
out float vRadius;
void main(){
    gl_Position = vec4(aPos, 0.0, 1.0);
    float ps = clamp(aSize, 1.0, uMaxSize);
    gl_PointSize = ps;
    vRadius = ps * 0.5;
    vCenterWin = (aPos * 0.5 + 0.5) * uViewport;
    vColor = aColor;
}
"""
# gl_PointCoord is broken here — soft round falloff via gl_FragCoord.
FRAG_P = """
#version 330 core
in vec4 vColor;
in vec2 vCenterWin;
in float vRadius;
uniform float uSoft;
out vec4 FragColor;
void main(){
    if (vColor.a <= 0.0005) discard;
    float alpha = vColor.a;
    if (uSoft > 0.5) {
        float r = length(gl_FragCoord.xy - vCenterWin) / max(vRadius, 0.5);
        if (r > 1.0) discard;
        alpha *= pow(max(0.0, 1.0 - r), 1.9);
    }
    FragColor = vec4(vColor.rgb, alpha);
}
"""
VERT_Q = """
#version 330 core
layout(location=0) in vec2 aPos;
out vec2 vUV;
void main(){
    vUV = vec2(aPos.x * 0.5 + 0.5, 0.5 - aPos.y * 0.5);
    gl_Position = vec4(aPos, 0.0, 1.0);
}
"""
FRAG_BG = """
#version 330 core
in vec2 vUV;
uniform float uTime;
uniform float uEnergy;
uniform float uMid;
uniform vec3 uColA;
uniform vec3 uColB;
uniform vec3 uColC;
uniform vec3 uCoreCol;
uniform vec2 uCore;
uniform float uAspect;
uniform float uCoreStrength;
uniform sampler2D uBgOld;
uniform sampler2D uBgNew;
uniform float uBgMix;
uniform float uBgFade;
out vec4 FragColor;

float hash(vec2 p){
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
}
float noise(vec2 p){
    vec2 i = floor(p);
    vec2 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    float a = hash(i);
    float b = hash(i + vec2(1.0, 0.0));
    float c = hash(i + vec2(0.0, 1.0));
    float d = hash(i + vec2(1.0, 1.0));
    return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}
float fbm(vec2 p){
    float s = 0.0;
    float a = 0.5;
    for (int i = 0; i < 3; i++) {
        s += a * noise(p);
        p = p * 2.03 + vec2(13.7, 7.1);
        a *= 0.5;
    }
    return s;
}
void main(){
    vec2 uv = vUV;
    vec2 p = vec2(uv.x * 1.55, uv.y);
    float n1 = fbm(p * 1.75 + vec2(uTime * 0.012, -uTime * 0.008));
    float n2 = fbm(p * 2.35 + vec2(4.1 - uTime * 0.009, 2.0 + uTime * 0.006));
    vec3 top = vec3(0.012, 0.015, 0.040);
    vec3 bot = vec3(0.030, 0.022, 0.070);
    vec3 col = mix(bot, top, smoothstep(0.05, 0.95, uv.y));
    // deep nebula body; colours follow the album palette
    vec2 c1 = vec2(0.74, 0.50);
    vec2 c2 = vec2(1.38, 0.43);
    vec2 c3 = vec2(0.12, 0.86);
    float g1 = exp(-dot(p - c1, p - c1) * 2.3);
    float g2 = exp(-dot(p - c2, p - c2) * 4.2);
    float g3 = exp(-dot(p - c3, p - c3) * 3.0);
    col += uColA * g1 * (0.10 + 0.20 * uEnergy) * (0.50 + 0.70 * n1);
    col += uColB * g2 * (0.06 + 0.13 * uMid) * (0.45 + 0.80 * n2);
    col += uColC * g3 * (0.03 + 0.05 * uEnergy) * (0.50 + 0.60 * n1);
    // smooth, coloured bloom around the galaxy core (no saturated white disc)
    vec2 cd = (uv - uCore) * vec2(uAspect, 1.0);
    float d2 = dot(cd, cd);
    float bloom = exp(-d2 * 900.0) * 0.42
                + exp(-d2 * 70.0) * 0.105
                + exp(-d2 * 14.0) * 0.038;
    col += uCoreCol * bloom * uCoreStrength;
    // blurred album-cover wash (pre-blurred 128px texture) — this is what
    // anchors the whole scene to the actual record being played
    if (uBgMix > 0.001) {
        vec2 buv = vec2(uv.x, 0.5 + (uv.y - 0.5) / max(uAspect, 1.0));
        vec2 bUV = clamp(buv, vec2(0.002), vec2(0.998));
        vec3 wash = mix(texture(uBgOld, bUV).rgb,
                        texture(uBgNew, bUV).rgb, uBgFade);
        float wl = dot(wash, vec3(0.299, 0.587, 0.114));
        wash = mix(vec3(wl), wash, 0.86);
        wash = pow(max(wash, vec3(0.0)), vec3(1.32));
        col = mix(col, col * 0.72 + wash * 0.32, uBgMix * 0.92);
    }
    // soft aurora ribbons, almost subliminal
    float ribbon = sin((uv.x * 2.3 + uv.y * 1.7 + n1 * 0.8 - uTime * 0.018) * 6.28318);
    col += uColC * smoothstep(0.55, 0.98, ribbon * 0.5 + 0.5) * 0.018 * n2;
    // cinematic vignette
    vec2 vq = (uv - 0.5) * vec2(1.08, 1.18);
    col *= 1.0 - 0.60 * smoothstep(0.36, 0.92, length(vq));
    // fine film grain
    col += (hash(gl_FragCoord.xy + fract(uTime) * 100.0) - 0.5) * 0.010;
    FragColor = vec4(max(col, 0.0), 1.0);
}
"""
VERT_V = """
#version 330 core
layout(location=0) in vec2 aPos;
uniform vec2 uCenter;
uniform vec2 uScale;
uniform float uAngle;
out vec2 vUV;
out vec2 vLocal;
void main(){
    float ca = cos(uAngle);
    float sa = sin(uAngle);
    vec2 p = vec2(aPos.x * ca - aPos.y * sa,
                  aPos.x * sa + aPos.y * ca);
    vUV = vec2(p.x * 0.5 + 0.5, 0.5 - p.y * 0.5);
    vLocal = p;
    gl_Position = vec4(p * uScale + uCenter, 0.0, 1.0);
}
"""
FRAG_V = """
#version 330 core
in vec2 vUV;
in vec2 vLocal;
uniform sampler2D uTex;
uniform vec3 uTint;
out vec4 FragColor;
void main(){
    float r = length(vLocal);
    if (r > 1.0) discard;
    const float labelR = 0.62;
    vec3 col;
    if (r < labelR) {
        // map the complete square cover into the circular label
        vec2 uvLabel = (vUV - 0.5) / labelR + 0.5;
        vec3 cover = texture(uTex, uvLabel).rgb;
        float vign = smoothstep(labelR, labelR - 0.14, r);
        col = cover * (0.96 + 0.06 * vign);
        col *= 1.0 - 0.35 * smoothstep(labelR - 0.055, labelR, r);
        // hairline ring around the label
        float ring = smoothstep(labelR - 0.014, labelR - 0.004, r)
                   * (1.0 - smoothstep(labelR - 0.004, labelR + 0.004, r));
        col += uTint * ring * 0.45;
    } else {
        float g = sin((r - labelR) * 235.0) * 0.5 + 0.5;
        float sheen = exp(-pow((vLocal.x * 0.72 + vLocal.y * 0.55 + 0.30)
                               / 0.30, 2.0));
        vec3 groove = vec3(0.030, 0.033, 0.050) * (0.65 + 0.55 * g);
        groove += vec3(0.065, 0.072, 0.105) * sheen;
        groove += uTint * 0.035 * (1.0 - r) * (0.4 + 0.6 * g);
        col = groove;
    }
    // spindle hole and outer edge
    col = mix(col, vec3(0.010, 0.012, 0.020),
              1.0 - smoothstep(0.030, 0.048, r));
    float rim = smoothstep(0.925, 0.972, r) * (1.0 - smoothstep(0.978, 1.0, r));
    col += uTint * rim * 0.42;
    float edge = 1.0 - smoothstep(0.972, 1.0, r);
    FragColor = vec4(col, edge);
}
"""
VERT_CARD = """
#version 330 core
layout(location=0) in vec2 aPos;
uniform vec2 uCenter;
uniform vec2 uHalf;
uniform float uAngle;
out vec2 vUV;
out vec2 vLocal;
void main(){
    float ca = cos(uAngle);
    float sa = sin(uAngle);
    vec2 p = vec2(aPos.x * ca - aPos.y * sa,
                  aPos.x * sa + aPos.y * ca);
    vLocal = p;
    vUV = vec2(p.x * 0.5 + 0.5, 0.5 - p.y * 0.5);
    gl_Position = vec4(p * uHalf + uCenter, 0.0, 1.0);
}
"""
FRAG_CARD = """
#version 330 core
in vec2 vUV;
in vec2 vLocal;
uniform sampler2D uTexOld;
uniform sampler2D uTexNew;
uniform float uMix;
uniform vec2 uHalfPx;
uniform float uRadius;
uniform vec3 uTint;
out vec4 FragColor;
void main(){
    vec2 p = vLocal * uHalfPx;
    vec2 q = abs(p) - (uHalfPx - vec2(uRadius));
    float sd = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - uRadius;
    if (sd > 1.0) discard;
    float alpha = 1.0 - smoothstep(-0.8, 0.8, sd);
    vec2 uv = clamp(vUV, vec2(0.002), vec2(0.998));
    vec3 col = mix(texture(uTexOld, uv).rgb,
                   texture(uTexNew, uv).rgb, uMix);
    // soft inner sheen + frosted hairline edge
    float sheen = exp(-pow((vLocal.x * 0.72 + vLocal.y * 0.58 + 0.18)
                           / 0.22, 2.0));
    col += vec3(0.055, 0.065, 0.085) * sheen;
    float edge = 1.0 - smoothstep(-5.0, 0.0, sd);
    col += uTint * 0.16 * edge;
    col *= 0.93 + 0.07 * smoothstep(0.0, 1.0, 1.0 - uv.y);
    FragColor = vec4(col, alpha);
}
"""

# default semantic palette: bass / mid-inner / mid-outer / treble / vocal
DEFAULT_PAL = {
    "bass": (70, 104, 255),
    "mid_a": (64, 202, 255),
    "mid_b": (158, 112, 255),
    "vocal": (255, 132, 180),
    "treb": (255, 206, 132),
}

FONT_CN = "Microsoft YaHei UI"
FONT_EN = "Segoe UI"
FONT_UI = ("Microsoft YaHei UI", "Yu Gothic UI", "Segoe UI")

GL_BLEND = 0x0BE2
GL_SRC_ALPHA = 0x0300
GL_ONE = 0x0001
GL_ONE_MINUS_SRC_ALPHA = 0x0303
GL_FLOAT = 0x1406
GL_POINTS = 0x0000
GL_LINES = 0x0001
GL_TRIANGLE_STRIP = 0x0005
GL_TRIANGLES = 0x0004
GL_TEXTURE_2D = 0x0DE1
GL_RGBA = 0x1908
GL_UNSIGNED_BYTE = 0x1401
GL_TEXTURE_MIN_FILTER = 0x2801
GL_TEXTURE_MAG_FILTER = 0x2800
GL_TEXTURE_WRAP_S = 0x2802
GL_TEXTURE_WRAP_T = 0x2803
GL_CLAMP_TO_EDGE = 0x812F
GL_LINEAR = 0x2601
GL_TEXTURE0 = 0x84C0
GL_PROGRAM_POINT_SIZE = 0x8642
GL_COLOR_BUFFER_BIT = 0x4000
GL_DEPTH_TEST = 0x0B71
GL_CULL_FACE = 0x0B44


def _cover_layout(w, h, bass, t):
    """Return the cover's center and half-size in logical pixels."""
    pulse = 1.0 + 0.008 * bass
    drift = 3.0 * math.sin(t * 0.31)
    if w / h > 1.45:
        # Preserve the widescreen layout, allowing for tilt near the edge.
        radius = min(h * 0.235, w * 0.148)
        return w * 0.840, h * 0.410 + drift, radius * pulse
    # On narrower displays the galaxy is centered. Move the artwork
    # above its right arm and leave the lyric area at the bottom clear.
    radius = min(w, h) * 0.115
    return w * 0.840, h * 0.155 + drift, radius * pulse


def _mix(a, b, k):
    return a * (1.0 - k) + b * k


def _approach(cur, target, dt, attack, release):
    tau = attack if target > cur else release
    k = 1.0 - math.exp(-dt / max(0.001, tau))
    return cur + (target - cur) * k


def _soft_cap(x, cap, knee=0.78):
    """Linear below the knee, exponential approach to `cap` above it."""
    x = np.maximum(np.asarray(x, dtype=np.float32), 0.0)
    cap = np.maximum(np.asarray(cap, dtype=np.float32), 1e-4)
    t = cap * knee
    span = np.maximum(cap - t, 1e-4)
    over = np.maximum(x - t, 0.0)
    return np.where(x <= t, x, t + span * (1.0 - np.exp(-over / span)))


# =================================================================== viz ====
class GLViz(QOpenGLWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setMinimumSize(320, 200)
        self.hide_hud = bool(os.environ.get("MUSICVIZ_NOHUD"))
        self._preset = 0
        self._preset_prev = 0
        self.fps = 60.0
        self._ui_hint = False
        self._playing = True

        # media text kept for API compatibility
        self._title = ""
        self._artist = ""
        self._lyric_text = ""

        # audio envelopes
        self._bands = np.zeros(64, dtype=np.float32)
        self._bands_smooth = np.zeros(64, dtype=np.float32)
        self._beat = self._beat_raw = 0.0
        self._beat_raw_prev = 0.0
        self._beat_age = 2.0
        self._beat_pulse = 0.0
        self._bass = self._mid = self._treble = self._energy = self._vocal = 0.0
        self._bass_s = self._mid_s = self._treb_s = self._voc_s = 0.0
        self._energy_s = 0.0
        self._intensity = 0.35
        self._t = 0.0
        self._ang = 0.0
        self._last_tick = time.perf_counter()
        self._kick = 0.0
        self._zoom = 0.0
        # acoustic feature states (see audio.py / main.py)
        self._width = 0.0          # Mid/Side width 0..1
        self._env = 0.0            # smoothed RMS envelope 0..1
        self._bright = 0.4         # spectral centroid 0..1
        self._low = 0.0            # low-end energy (slow breath source)
        self._high = 0.0           # high-band transient (snare/hat)
        self._pluck = 0.0          # mid transient (piano/plucked notes)
        self._width_s = 0.0
        self._flow = 0.0           # sustained envelope → tangential flow
        self._bright_s = 0.4
        self._lowslow = 0.0        # bass → slow whole-galaxy breathing
        self._high_s = 0.0
        self._pluck_s = 0.0
        self._phrase = 0.0         # slow vocal/phrase RMS envelope
        self._vocal_swell = 0.0    # slow vocal-presence envelope
        self._air_slow = 0.0       # slow treble envelope → outer dust glow
        self._short_env = 0.0
        self._long_env = 0.0
        self._onset_heat = 0.0
        self._section = 0.35       # slow 8–30 s section energy
        self._vinyl_angle = -0.35
        # macro evolution (cumulative music energy) is independent of the
        # rapid audio envelopes used for the micro rhythm
        self._evo = 0.0
        self._dormant_evo = 1.0 / 3.0      # four-arm dormant state
        self._relax = 0.0                  # track-change gravity relaxation
        self._waves = []                   # density-wave pulses [age, strength]
        self._quiet_time = 0.0
        # one-time "singularity" straight-line birth at application startup
        self._genesis = 1.0
        self._genesis_started = False
        self._genesis_t = 0.0
        self._frame_dt = 1.0 / 60.0

        self._pal = {k: np.array(v, dtype=np.float32) / 255.0
                     for k, v in DEFAULT_PAL.items()}
        self._pal_target = {k: v.copy() for k, v in self._pal.items()}

        rng = np.random.default_rng(7)
        self._modes = [self._gen_galaxy(rng), self._gen_sphere(rng),
                       self._gen_nebula(rng)]
        # screen-space stars
        self._star_sx = rng.uniform(-1.0, 1.0, N_STAR).astype(np.float32)
        self._star_sy = rng.uniform(-1.0, 1.0, N_STAR).astype(np.float32)
        self._star_ph = rng.uniform(0, math.tau, N_STAR).astype(np.float32)
        self._star_spd = rng.uniform(0.25, 0.75, N_STAR).astype(np.float32)
        self._star_sz = rng.uniform(0.6, 1.3, N_STAR).astype(np.float32)
        self._star_col = rng.uniform(0.0, 1.0, N_STAR).astype(np.float32)
        # treble fireflies are born inside the two arms
        self._sp_r = (0.18 + 1.00 * rng.random(N_SPARK) ** 0.88) \
            .astype(np.float32)
        sp_arm = (rng.integers(0, 2, N_SPARK) * math.pi).astype(np.float32)
        self._sp_th = (sp_arm + self._sp_r * 4.0
                       + rng.normal(0, 0.15 + 0.10 * self._sp_r,
                                    N_SPARK)).astype(np.float32)
        self._sp_z = rng.normal(0, 0.035, N_SPARK).astype(np.float32)
        self._sp_k = rng.uniform(0.0, 1.0, N_SPARK).astype(np.float32)
        self._sp_ph = rng.uniform(0, math.tau, N_SPARK).astype(np.float32)
        self._sp_spd = rng.uniform(0.5, 1.25, N_SPARK).astype(np.float32)
        # core geometry
        v = rng.normal(0, 1, (N_NUC, 2))
        v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-6
        self._co2 = v.astype(np.float32)
        self._co_rad = (rng.random(N_NUC) ** 0.75).astype(np.float32)
        self._co_rand = rng.random(N_NUC).astype(np.float32)
        self._co_hue = rng.random(N_NUC).astype(np.float32)
        # flare jitter
        nh = int(N_FLARE * 0.56)
        nv = N_FLARE - nh
        self._flare_jy = rng.normal(0, 1.1, nh).astype(np.float32)
        self._flare_jx = rng.normal(0, 1.1, nv).astype(np.float32)
        # phases for gentle organic motion
        self._g_ph1 = rng.uniform(0, math.tau, N_GAL).astype(np.float32)
        self._g_ph2 = rng.uniform(0, math.tau, N_GAL).astype(np.float32)
        self._g_rand = rng.uniform(0.55, 1.15, N_GAL).astype(np.float32)
        self._rib_scatter = rng.normal(0, 1.0, N_RIBBON).astype(np.float32)
        self._rib_rj = rng.normal(0, 1.0, N_RIBBON).astype(np.float32)
        self._rib_z = rng.normal(0, 0.020, N_RIBBON).astype(np.float32)

        # vertex staging buffers
        self._buf = np.zeros((N_TOT, STRIDE_FLT), dtype=np.float32)
        self._buf_lines = np.zeros((N_GAL * 2, STRIDE_FLT), dtype=np.float32)
        self._buf_spine = np.zeros((N_SPINE_VERTS, STRIDE_FLT),
                                   dtype=np.float32)
        self._prev_sx = np.zeros(N_GAL, dtype=np.float32)
        self._prev_sy = np.zeros(N_GAL, dtype=np.float32)
        self._have_prev = False

        # GL objects
        self._glf = None
        self._prog_p = None
        self._prog_bg = None
        self._prog_vinyl = None
        self._prog_card = None
        self._vbo_pts = None
        self._vbo_lines = None
        self._vbo_spine = None
        self._vbo_quad = None
        self._vbo_vinyl = None
        self._tex_cover = 0
        self._tex_cover_prev = 0
        self._cover_mix = 1.0
        self._cover_fade = False
        self._tex_bg = 0
        self._tex_bg_prev = 0
        self._bg_fade = False
        self._bg_fade_mix = 1.0
        self._bg_pending = None
        self._bg_mix = 0.0
        self._bg_target = 0.0
        self._cover_ready = False
        self._cover_pending = None
        self._gl_ok = False
        self._err_once = set()
        self._quality = 1.0
        self._low_power = False
        self._gains = {
            "kick": 1.0, "bass": 1.0, "vocal": 1.0,
            "high": 1.0, "pluck": 1.0, "width": 1.0, "centroid": 1.0,
        }
        self._native = None
        if not os.environ.get("MUSICVIZ_NO_NATIVE"):
            try:
                from native.melora_native import NativeBuilder
                self._native = NativeBuilder(self)
            except Exception as e:
                print("native galaxy acceleration unavailable:", e,
                      file=sys.stderr)
        self._last_paint = time.perf_counter()
        # NOTE: no private frame timer. MainWindow drives _tick() together
        # with the audio frame, so smoothing is never stepped twice.

    # ------------------------------------------------ mode base shapes ----
    def _make_macro_stages(self, rng):
        """Pre-compute the four macro morphologies with the same particles.

        Order: 2 arms → 4 arms → 8 arms → disk.  Every particle keeps its
        identity across stages, so blending adjacent stages produces a
        continuous, slow gravitational evolution instead of a cross-fade.
        """
        n = N_GAL
        r_base = np.clip(0.065 + 1.00 * rng.beta(1.50, 1.40, n),
                         0.05, 1.08)
        beta = rng.uniform(0.0, math.tau, n).astype(np.float32)
        is_bulge = rng.random(n) < 0.060
        r_bulge = np.clip(np.abs(rng.normal(0.0, 0.085, n)) + 0.015,
                          0.01, 0.40)
        r = np.where(is_bulge, r_bulge, r_base).astype(np.float32)
        z_noise = rng.normal(0.0, 1.0, n).astype(np.float32)
        z_bulge = (rng.normal(0.0, 0.050, n)
                   * np.clip(1.0 - r / 0.5, 0.25, 1.0)).astype(np.float32)
        kind = rng.random(n)
        scatter = rng.normal(0.0, 1.0, n).astype(np.float32)
        band = np.clip((r - 0.08) / 0.95, 0.0, 0.999).astype(np.float32)
        stages = []
        configs = (
            (2, 3.90, 0.21, 0.66, (1.00, 0.46, 0.26)),
            (4, 2.40, 0.18, 0.56, (0.98, 0.48, 0.28)),
            (8, 1.45, 0.16, 0.50, (0.95, 0.50, 0.30)),
        )
        for arms, k, w_arm, w_halo, wts in configs:
            sector = math.tau / arms
            center = (np.floor(beta / sector) + 0.5) * sector
            sigma = np.where(
                kind < 0.63, w_arm / (0.42 + r),
                np.where(kind < 0.90, w_halo / (0.55 + r), 1.15))
            th_arm = center + r * k + scatter * sigma
            th = np.where(is_bulge, beta, th_arm)
            z_disk = 0.030 * (1.15 - r * 0.50) * z_noise
            z = np.where(is_bulge, z_bulge, z_disk).astype(np.float32)
            w = np.where(is_bulge, 0.62,
                         np.where(kind < 0.63, wts[0],
                                  np.where(kind < 0.90, wts[1],
                                           wts[2]))).astype(np.float32)
            stages.append((r.copy(), th.astype(np.float32), z, band.copy(), w))
        # disk stage: no arms, broad swirl, all dust participates
        th_disk = beta + r * 0.55 + scatter * 0.25
        th_disk = np.where(is_bulge, beta, th_disk).astype(np.float32)
        z_disk = (0.024 * (1.10 - r * 0.40) * z_noise)
        z_disk = np.where(is_bulge, z_bulge, z_disk).astype(np.float32)
        w_disk = np.where(is_bulge, 0.62, 0.85).astype(np.float32)
        stages.append((r.copy(), th_disk, z_disk, band.copy(), w_disk))
        return stages

    def _gen_galaxy(self, rng):
        n = N_GAL
        # Two clean logarithmic arms, but with a warm core bulge and a wide
        # dim inter-arm dust population so the disk feels full instead of
        # looking like two thin strokes. More arms would muddy it; instead
        # the *density and glow* around the two arms does the filling.
        r_disk = np.clip(0.065 + 1.00 * rng.beta(1.50, 1.40, n),
                         0.05, 1.08)
        is_bulge = rng.random(n) < 0.062
        r_bulge = np.clip(np.abs(rng.normal(0, 0.085, n)) + 0.015,
                          0.01, 0.40)
        r = np.where(is_bulge, r_bulge, r_disk).astype(np.float32)
        arm = (np.arange(n) % 2) * math.pi
        # 55% broad arm streams, 26% very wide halo dust, 19% free disk —
        # the two streams are still readable but never look like bare lines.
        kind = rng.random(n)
        sigma = np.where(
            kind < 0.55, 0.34 / (0.42 + r),
            np.where(kind < 0.81, 0.85 / (0.55 + r), 3.0))
        th_arm = arm + r * 4.0 + rng.normal(0, sigma)
        th_bulge = rng.uniform(0, math.tau, n)
        th = np.where(is_bulge, th_bulge, th_arm)
        z_disk = rng.normal(0, 0.030 * (1.15 - r * 0.52), n)
        z_bulge = rng.normal(0, 0.050, n) * np.clip(1.0 - r / 0.5, 0.25, 1.0)
        z = np.where(is_bulge, z_bulge, z_disk)
        band = np.clip((r - 0.08) / 0.92, 0, 0.999)
        w = np.where(is_bulge, 0.62,
                     np.where(kind < 0.55, 1.0,
                              np.where(kind < 0.81, 0.50, 0.36)))
        return (r.astype(np.float32), th.astype(np.float32),
                z.astype(np.float32), band.astype(np.float32),
                w.astype(np.float32))

    def _gen_sphere(self, rng):
        n = N_GAL
        v = rng.normal(0, 1, (n, 3))
        v /= np.linalg.norm(v, axis=1, keepdims=True) + 1e-6
        r = 0.58 + 0.40 * rng.random(n)
        z = v[:, 2] * r
        r_xy = np.sqrt(np.maximum(v[:, 0] ** 2 + v[:, 1] ** 2, 1e-9)) * r
        th = np.arctan2(v[:, 1], v[:, 0])
        band = np.clip((r - 0.35) / 0.62, 0, 0.999)
        return (r_xy.astype(np.float32), th.astype(np.float32),
                z.astype(np.float32), band.astype(np.float32),
                np.ones(n, np.float32))

    def _gen_nebula(self, rng):
        n = N_GAL
        cl = rng.integers(0, 6, n)
        cx = np.array([0.0, 0.48, -0.42, 0.18, -0.30, 0.62])
        cz = np.array([0.0, 0.14, -0.10, 0.34, -0.30, -0.22])
        r = np.abs(rng.normal(cx[cl], 0.15)) + 0.08
        th = rng.uniform(0, math.tau, n)
        z = rng.normal(cz[cl], 0.10)
        band = np.clip((r - 0.08) / 0.80, 0, 0.999)
        return (r.astype(np.float32), th.astype(np.float32),
                z.astype(np.float32), band.astype(np.float32),
                np.ones(n, np.float32))

    # ------------------------------------------------------- public API ----
    def set_palette(self, colors):
        """Adapt the semantic palette from album-art colours."""
        try:
            cols = [np.array([int(c) for c in col[:3]], np.float32) / 255.0
                    for col in colors if col is not None and len(col) >= 3]
        except Exception:
            return
        if not cols:
            return

        def boost(c, smin=0.50, vmin=0.74):
            c = np.clip(c, 0.0, 1.0)
            h, s, v = colorsys.rgb_to_hsv(float(c[0]), float(c[1]),
                                          float(c[2]))
            s = max(s, smin)
            v = max(v, vmin)
            out = np.array(colorsys.hsv_to_rgb(h, s, min(0.97, v)),
                           np.float32)
            return out

        # palette.py returns a cover-faithful hue family
        # [deep, main/outer, analogous inner, highlight].
        cols = [np.clip(c, 0.0, 1.0).astype(np.float32) for c in cols]
        while len(cols) < 4:
            cols.append(np.array(DEFAULT_PAL[("bass", "mid_a", "mid_b",
                                              "vocal")[len(cols)]],
                                 np.float32) / 255.0)
        p = self._pal
        p["bass"] = cols[0]
        p["mid_a"] = cols[1]
        p["mid_b"] = cols[2]
        p["vocal"] = cols[3]
        # treble is a warm pale tint derived from the cover, not pure white
        warm = np.array([1.0, 0.82, 0.62], np.float32)
        p["treb"] = _mix(cols[3], warm, 0.55)

    def set_background(self, top, bottom):
        pass

    def set_transparent(self, on):
        pass

    def set_art_background(self, qimage):
        """Pre-blurred album-art wash for the background shader."""
        if qimage is None or qimage.isNull():
            return
        img = qimage.scaled(
            128, 128, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation)
        if img.width() > 128 or img.height() > 128:
            img = img.copy(max(0, (img.width() - 128) // 2),
                           max(0, (img.height() - 128) // 2), 128, 128)
        self._bg_pending = img
        self._bg_target = 1.0

    def set_nowplaying(self, title, artist=""):
        text = title or ""
        if " - " in text and not artist:
            left, right = text.split(" - ", 1)
            self._title, self._artist = left.strip(), right.strip()
        else:
            self._title = text.strip()
            self._artist = (artist or "").strip()

    def set_lyric(self, text, prev=None, nxt=None):
        self._lyric_text = (text or "").strip()

    def set_ui_hint(self, visible):
        self._ui_hint = bool(visible)

    def set_playing(self, playing):
        self._playing = bool(playing)

    def set_layer_gains(self, gains):
        try:
            for key in self._gains:
                if key in gains:
                    self._gains[key] = max(0.0, min(2.0,
                                                 float(gains[key])))
        except Exception:
            pass

    def set_low_power(self, on):
        was = self._low_power
        self._low_power = bool(on)
        if self._low_power:
            self._quality = min(self._quality, 0.50)
        elif was:
            self._quality = 1.0

    def _macro_color(self, c):
        """Slow section-driven warm/cool shift for the existing palette."""
        macro = max(0.0, min(1.0, self._section))
        t = max(-1.0, min(1.0, (macro - 0.45) / 0.45))
        if t >= 0:
            tint = np.array([1.0, 0.78, 0.55], np.float32)
            k = 0.10 * t
        else:
            tint = np.array([0.55, 0.68, 1.0], np.float32)
            k = 0.08 * (-t)
        c = np.asarray(c, np.float32)
        return (c + (tint - c) * k).astype(np.float32)

    def set_track_change(self):
        """Kept for API compatibility after the visual rollback."""
        return

    def set_audio(self, bands, beat, bass=None, mid=None, treble=None,
                  energy=None, intensity=None, vocal=None,
                  width=None, envelope=None, brightness=None, low=None,
                  high=None, pluck=None):
        try:
            arr = np.asarray(bands, dtype=np.float32).reshape(-1)
        except Exception:
            arr = np.zeros(64, dtype=np.float32)
        if arr.size == 0:
            arr = np.zeros(64, dtype=np.float32)
        self._bands = np.clip(np.nan_to_num(arr), 0, 1)
        try:
            self._beat_raw = max(0.0, min(1.0, float(beat)))
        except Exception:
            self._beat_raw = 0.0

        def f(v, d):
            try:
                return max(0.0, min(1.0, float(v) if v is not None else d))
            except Exception:
                return d

        nn = len(self._bands)
        self._bass = f(bass, float(self._bands[:max(1, nn // 6)].mean()))
        self._mid = f(mid, float(self._bands[nn // 6:nn // 2].mean()))
        self._treble = f(treble, float(self._bands[nn // 2:].mean()))
        self._energy = f(energy, float(self._bands.mean()))
        self._vocal = f(vocal, self._mid)
        self._width = f(width, self._width)
        self._env = f(envelope, self._energy)
        self._bright = f(brightness, self._bright)
        self._low = f(low, self._bass)
        self._high = f(high, self._high)
        self._pluck = f(pluck, self._pluck)
        if intensity is not None:
            self._intensity = f(intensity, self._intensity)

    # ----------------------------------------------------------- GL init ----
    def initializeGL(self):
        try:
            self._glf = self._get_glf()
            if self._glf is None:
                print("GL functions unavailable", file=sys.stderr)
                return
            self._glf.initializeOpenGLFunctions()
        except Exception as e:
            print("GL functions error:", e, file=sys.stderr)
            return
        try:
            self._prog_p = self._build_prog(VERT_P, FRAG_P)
            self._prog_bg = self._build_prog(VERT_Q, FRAG_BG)
            self._prog_vinyl = self._build_prog(VERT_V, FRAG_V)
            self._prog_card = self._build_prog(VERT_CARD, FRAG_CARD)
            if None in (self._prog_p, self._prog_bg, self._prog_vinyl,
                        self._prog_card):
                return
            for name, shape in (("_vbo_pts", self._buf),
                                ("_vbo_lines", self._buf_lines),
                                ("_vbo_spine", self._buf_spine)):
                vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
                vbo.create()
                vbo.bind()
                vbo.allocate(shape.tobytes(), shape.nbytes)
                vbo.release()
                setattr(self, name, vbo)
            self._vbo_quad = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
            self._vbo_quad.create()
            self._vbo_quad.bind()
            quad = np.array([-1, -1, 1, -1, -1, 1, 1, 1], dtype=np.float32)
            self._vbo_quad.allocate(quad.tobytes(), quad.nbytes)
            self._vbo_quad.release()
            self._tex_cover = self._make_cover_tex()
            self._tex_cover_prev = self._make_cover_tex()
            self._tex_bg = self._make_bg_tex()
            self._tex_bg_prev = self._make_bg_tex()
            self._vbo_vinyl = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
            self._vbo_vinyl.create()
            self._vbo_vinyl.bind()
            nd = 96
            ang = np.linspace(0, math.tau, nd + 1, dtype=np.float32)
            rim = np.stack([np.cos(ang), np.sin(ang)], 1)
            vin = np.empty((nd * 3, 2), np.float32)
            vin[0::3] = 0.0
            vin[1::3] = rim[:-1]
            vin[2::3] = rim[1:]
            self._vbo_vinyl.allocate(vin.tobytes(), vin.nbytes)
            self._vbo_vinyl.release()
            self._gl_ok = True
            print("GL_OK particles", N_TOT, file=sys.stderr)
        except Exception as e:
            print("GL init error:", e, file=sys.stderr)

    def _make_cover_tex(self):
        """A small generated placeholder so the vinyl looks finished even
        before album art arrives."""
        gl = self._glf
        tex = int(gl.glGenTextures(1))
        gl.glBindTexture(GL_TEXTURE_2D, tex)
        gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        size = 128
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
        u = (xx + 0.5) / size * 2.0 - 1.0
        v = (yy + 0.5) / size * 2.0 - 1.0
        r = np.sqrt(u * u + v * v)
        a = np.arctan2(v, u)
        wave = 0.5 + 0.5 * np.sin(a * 3.0 + r * 8.0)
        data = np.zeros((size, size, 4), np.uint8)
        data[..., 0] = np.clip(26 + 64 * wave * (1.0 - 0.4 * r), 0, 255)
        data[..., 1] = np.clip(30 + 76 * (1.0 - wave) * (1.0 - 0.3 * r), 0, 255)
        data[..., 2] = np.clip(78 + 116 * wave * (1.0 - 0.2 * r), 0, 255)
        data[..., 3] = 255
        gl.glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, size, size, 0,
                        GL_RGBA, GL_UNSIGNED_BYTE, data.tobytes())
        gl.glBindTexture(GL_TEXTURE_2D, 0)
        self._cover_ready = True
        return tex

    def _make_bg_tex(self):
        tex = int(self._glf.glGenTextures(1))
        self._glf.glBindTexture(GL_TEXTURE_2D, tex)
        self._glf.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER,
                                  GL_LINEAR)
        self._glf.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER,
                                  GL_LINEAR)
        self._glf.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S,
                                  GL_CLAMP_TO_EDGE)
        self._glf.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T,
                                  GL_CLAMP_TO_EDGE)
        data = np.zeros((2, 2, 4), np.uint8)
        data[..., 0], data[..., 1], data[..., 2], data[..., 3] = 8, 10, 24, 255
        self._glf.glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, 2, 2, 0,
                               GL_RGBA, GL_UNSIGNED_BYTE, data.tobytes())
        self._glf.glBindTexture(GL_TEXTURE_2D, 0)
        return tex

    def _upload_bg(self):
        img = self._bg_pending
        if img is None:
            return
        self._bg_pending = None
        try:
            from PyQt6.QtGui import QImage as _QImage
            img = img.convertToFormat(_QImage.Format.Format_RGBA8888)
            w, h = img.width(), img.height()
            b = img.constBits()
            b.setsize(img.sizeInBytes())
            data = np.frombuffer(b, dtype=np.uint8,
                                 count=img.sizeInBytes()).reshape(h, w, 4)
            self._glf.glBindTexture(GL_TEXTURE_2D, self._tex_bg_prev)
            self._glf.glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, w, h, 0,
                                   GL_RGBA, GL_UNSIGNED_BYTE, data.tobytes())
            self._glf.glBindTexture(GL_TEXTURE_2D, 0)
            self._bg_fade_mix = 0.0
            self._bg_fade = True
        except Exception as e:
            print("bg upload error:", e, file=sys.stderr)

    def set_cover_image(self, qimage):
        """Called on the GUI thread. The cover is downsampled to 512² and
        centre-cropped; magnified in the label it reads cleanly."""
        if qimage is None or qimage.isNull():
            return
        img = qimage.scaled(
            512, 512, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation)
        if img.width() > 512 or img.height() > 512:
            img = img.copy(max(0, (img.width() - 512) // 2),
                           max(0, (img.height() - 512) // 2), 512, 512)
        self._cover_pending = img

    def _upload_cover(self):
        img = self._cover_pending
        if img is None:
            return
        self._cover_pending = None
        try:
            from PyQt6.QtGui import QImage as _QImage
            img = img.convertToFormat(_QImage.Format.Format_RGBA8888)
            w, h = img.width(), img.height()
            b = img.constBits()
            b.setsize(img.sizeInBytes())
            data = np.frombuffer(b, dtype=np.uint8,
                                 count=img.sizeInBytes()).reshape(h, w, 4)
            # upload into the spare texture; _draw_cover cross-fades from the
            # current texture over 0.6 s, then swaps them
            self._glf.glBindTexture(GL_TEXTURE_2D, self._tex_cover_prev)
            self._glf.glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, w, h, 0,
                                   GL_RGBA, GL_UNSIGNED_BYTE,
                                   data.tobytes())
            self._glf.glBindTexture(GL_TEXTURE_2D, 0)
            self._cover_mix = 0.0
            self._cover_fade = True
        except Exception as e:
            print("cover upload error:", e, file=sys.stderr)

    def _draw_vinyl(self, w, h):
        """Album-cover vinyl, fully visible on the right, softly glowing."""
        if self._cover_pending is not None:
            self._upload_cover()
        if not self._cover_ready or not self._tex_cover:
            return
        gl = self._glf
        cx_px = w * 0.855
        cy_px = h * 0.405
        R = min(w, h) * 0.232
        R *= 1.0 + 0.012 * self._bass_s
        # micro sway from the smooth mids, no random motion
        cx_px += 2.4 * math.sin(self._t * 0.23) * (0.4 + self._mid_s)
        cy_px += 2.0 * math.sin(self._t * 0.19 + 1.1) * (0.4 + self._mid_s)
        cx = (cx_px - w / 2.0) / (w / 2.0)
        cy = (h / 2.0 - cy_px) / (h / 2.0)
        sx_s = R / (w / 2.0)
        sy_s = R / (h / 2.0)

        gl.glEnable(GL_BLEND)
        gl.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        self._prog_vinyl.bind()
        self._vbo_vinyl.bind()
        self._prog_vinyl.enableAttributeArray(0)
        self._prog_vinyl.setAttributeBuffer(0, GL_FLOAT, 0, 2, 8)
        self._prog_vinyl.setUniformValue("uCenter", float(cx), float(cy))
        self._prog_vinyl.setUniformValue("uScale", float(sx_s), float(sy_s))
        self._prog_vinyl.setUniformValue("uAngle", float(self._vinyl_angle))
        tint = self._pal["vocal"] * 0.55 + self._pal["mid_a"] * 0.45
        self._prog_vinyl.setUniformValue(
            "uTint", QVector3D(float(tint[0]), float(tint[1]),
                               float(tint[2])))
        gl.glActiveTexture(GL_TEXTURE0)
        gl.glBindTexture(GL_TEXTURE_2D, self._tex_cover)
        self._prog_vinyl.setUniformValue("uTex", 0)
        gl.glDrawArrays(GL_TRIANGLES, 0, 96 * 3)
        self._prog_vinyl.disableAttributeArray(0)
        self._vbo_vinyl.release()
        self._prog_vinyl.release()
        gl.glBindTexture(GL_TEXTURE_2D, 0)

    def _draw_cover(self, w, h, dpr=1.0):
        """Large rounded album-art card — the visual anchor on the right."""
        if self._cover_pending is not None:
            self._upload_cover()
        if not self._cover_ready or not self._tex_cover:
            return
        gl = self._glf
        cx_px, cy_px, R = _cover_layout(w, h, self._bass_s, self._t)
        cx = (cx_px - w / 2.0) / (w / 2.0)
        cy = (h / 2.0 - cy_px) / (h / 2.0)
        hx = R / (w / 2.0)
        hy = R / (h / 2.0)
        angle = 0.010 * math.sin(self._t * 0.22)
        gl.glEnable(GL_BLEND)
        gl.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        self._prog_card.bind()
        self._vbo_quad.bind()
        self._prog_card.enableAttributeArray(0)
        self._prog_card.setAttributeBuffer(0, GL_FLOAT, 0, 2, 8)
        self._prog_card.setUniformValue("uCenter", float(cx), float(cy))
        self._prog_card.setUniformValue("uHalf", float(hx), float(hy))
        self._prog_card.setUniformValue("uAngle", float(angle))
        self._prog_card.setUniformValue(
            "uHalfPx", float(R * dpr), float(R * dpr))
        self._prog_card.setUniformValue("uRadius", float(24.0 * dpr))
        tint = self._pal["vocal"] * 0.55 + self._pal["mid_a"] * 0.45
        self._prog_card.setUniformValue(
            "uTint", QVector3D(float(tint[0]), float(tint[1]),
                               float(tint[2])))
        if self._cover_fade:
            self._cover_mix = min(
                1.0, self._cover_mix + max(0.001, self._frame_dt) / 0.60)
            old_tex = self._tex_cover
            new_tex = self._tex_cover_prev
            mix = self._cover_mix
        else:
            old_tex = new_tex = self._tex_cover
            mix = 1.0
        gl.glActiveTexture(GL_TEXTURE0)
        gl.glBindTexture(GL_TEXTURE_2D, old_tex)
        gl.glActiveTexture(GL_TEXTURE0 + 1)
        gl.glBindTexture(GL_TEXTURE_2D, new_tex)
        self._prog_card.setUniformValue("uTexOld", 0)
        self._prog_card.setUniformValue("uTexNew", 1)
        self._prog_card.setUniformValue("uMix", float(mix))
        gl.glDrawArrays(GL_TRIANGLE_STRIP, 0, 4)
        self._prog_card.disableAttributeArray(0)
        self._vbo_quad.release()
        self._prog_card.release()
        gl.glActiveTexture(GL_TEXTURE0 + 1)
        gl.glBindTexture(GL_TEXTURE_2D, 0)
        gl.glActiveTexture(GL_TEXTURE0)
        gl.glBindTexture(GL_TEXTURE_2D, 0)
        if self._cover_fade and self._cover_mix >= 1.0:
            self._tex_cover, self._tex_cover_prev = \
                self._tex_cover_prev, self._tex_cover
            self._cover_fade = False
            self._cover_mix = 1.0

    def _get_glf(self):
        from PyQt6.QtGui import QSurfaceFormat
        ctx = self.context()
        if ctx is None:
            return None
        P = QSurfaceFormat.OpenGLContextProfile
        for ver, prof in (((2, 1), P.CompatibilityProfile), ((2, 1), None),
                          ((2, 0), P.CompatibilityProfile), ((2, 0), None),
                          ((4, 1), P.CoreProfile)):
            try:
                vp = QOpenGLVersionProfile()
                vp.setVersion(ver[0], ver[1])
                if prof is not None:
                    vp.setProfile(prof)
                fns = QOpenGLVersionFunctionsFactory.get(vp, ctx)
                if fns is not None and hasattr(fns, "glDrawArrays"):
                    return fns
            except Exception:
                continue
        return None

    def _build_prog(self, vsrc, fsrc):
        prog = QOpenGLShaderProgram(self)
        ok = (prog.addShaderFromSourceCode(
            QOpenGLShader.ShaderTypeBit.Vertex, vsrc)
            and prog.addShaderFromSourceCode(
                QOpenGLShader.ShaderTypeBit.Fragment, fsrc)
            and prog.link())
        if not ok:
            print("GL shader error:", prog.log(), file=sys.stderr)
            return None
        return prog

    def resizeGL(self, w, h):
        pass

    # ----------------------------------------------------------- paint ----
    def paintGL(self):
        if not self._gl_ok or self._glf is None:
            return
        gl = self._glf
        try:
            w = max(2, self.width())
            h = max(2, self.height())
            dpr = max(1.0, self.devicePixelRatioF())
            fw, fh = int(w * dpr), int(h * dpr)
            now = time.perf_counter()
            pdt = now - self._last_paint
            self._last_paint = now
            if 0.0005 < pdt < 0.5:
                self.fps = self.fps * 0.92 + (1.0 / pdt) * 0.08
            self._frame_dt = min(0.25, max(0.001, pdt))

            buf, lbuf, sbuf, only = self._build(w, h, dpr)

            gl.glViewport(0, 0, fw, fh)
            gl.glDisable(GL_DEPTH_TEST)
            gl.glDisable(GL_CULL_FACE)
            gl.glClearColor(*BG)
            gl.glClear(GL_COLOR_BUFFER_BIT)

            # ---- nebula background ----
            if self._bg_pending is not None:
                self._upload_bg()
            self._bg_mix += (self._bg_target - self._bg_mix) * 0.055
            if self._bg_fade:
                self._bg_fade_mix = min(
                    1.0, self._bg_fade_mix + self._frame_dt / 0.8)
                old_bg, new_bg = self._tex_bg, self._tex_bg_prev
                bg_mix2 = self._bg_fade_mix
            else:
                old_bg = new_bg = self._tex_bg
                bg_mix2 = 1.0
            gl.glDisable(GL_BLEND)
            self._prog_bg.bind()
            self._vbo_quad.bind()
            self._prog_bg.enableAttributeArray(0)
            self._prog_bg.setAttributeBuffer(0, GL_FLOAT, 0, 2, 8)
            self._prog_bg.setUniformValue("uTime", float(self._t))
            self._prog_bg.setUniformValue("uEnergy", float(self._energy))
            self._prog_bg.setUniformValue("uMid", float(self._mid_s))
            ca = self._macro_color(self._pal["mid_a"] * 0.75)
            cb = self._macro_color(self._pal["vocal"] * 0.7
                                   + self._pal["mid_b"] * 0.3)
            cc = self._macro_color(self._pal["mid_b"] * 0.8)
            self._prog_bg.setUniformValue(
                "uColA", QVector3D(float(ca[0]), float(ca[1]), float(ca[2])))
            self._prog_bg.setUniformValue(
                "uColB", QVector3D(float(cb[0]), float(cb[1]), float(cb[2])))
            self._prog_bg.setUniformValue(
                "uColC", QVector3D(float(cc[0]), float(cc[1]), float(cc[2])))
            ccol = (self._pal["mid_a"] * 0.27
                    + self._pal["vocal"] * 0.73)
            ccol = self._macro_color(ccol)
            self._prog_bg.setUniformValue(
                "uCoreCol", QVector3D(float(ccol[0]), float(ccol[1]),
                                      float(ccol[2])))
            asp = max(0.2, w / max(1, h))
            self._prog_bg.setUniformValue(
                "uCore", float(0.425 if asp > 1.45 else 0.5), float(0.365))
            self._prog_bg.setUniformValue("uAspect", float(asp))
            self._prog_bg.setUniformValue(
                "uCoreStrength",
                float(0.55 + 0.55 * self._bass_s + 0.55 * self._kick))
            gl.glActiveTexture(GL_TEXTURE0)
            gl.glBindTexture(GL_TEXTURE_2D, old_bg)
            gl.glActiveTexture(GL_TEXTURE0 + 1)
            gl.glBindTexture(GL_TEXTURE_2D, new_bg)
            self._prog_bg.setUniformValue("uBgOld", 0)
            self._prog_bg.setUniformValue("uBgNew", 1)
            self._prog_bg.setUniformValue("uBgFade", float(bg_mix2))
            self._prog_bg.setUniformValue("uBgMix", float(self._bg_mix))
            gl.glDrawArrays(GL_TRIANGLE_STRIP, 0, 4)
            self._prog_bg.disableAttributeArray(0)
            self._vbo_quad.release()
            self._prog_bg.release()
            gl.glActiveTexture(GL_TEXTURE0 + 1)
            gl.glBindTexture(GL_TEXTURE_2D, 0)
            gl.glActiveTexture(GL_TEXTURE0)
            gl.glBindTexture(GL_TEXTURE_2D, 0)
            if self._bg_fade and self._bg_fade_mix >= 1.0:
                self._tex_bg, self._tex_bg_prev = self._tex_bg_prev, self._tex_bg
                self._bg_fade = False
                self._bg_fade_mix = 1.0

            # ---- additive particle pass ----
            gl.glEnable(GL_BLEND)
            gl.glBlendFunc(GL_SRC_ALPHA, GL_ONE)
            gl.glEnable(GL_PROGRAM_POINT_SIZE)
            self._prog_p.bind()
            self._prog_p.setUniformValue("uViewport", float(fw), float(fh))
            self._prog_p.setUniformValue("uMaxSize", float(MAX_GL_POINT))
            s = STRIDE_FLT * 4

            # galaxy silk trails
            if self._quality > 0.55 and only in ("", "galaxy"):
                self._prog_p.setUniformValue("uSoft", 0.0)
                self._vbo_lines.bind()
                self._vbo_lines.allocate(lbuf.tobytes(), lbuf.nbytes)
                for loc, off, tsz in ((0, 0, 2), (1, 8, 4), (2, 24, 1)):
                    self._prog_p.enableAttributeArray(loc)
                    self._prog_p.setAttributeBuffer(loc, GL_FLOAT, off, tsz, s)
                gl.glDrawArrays(GL_LINES, 0,
                                int(N_GAL * self._quality) * 2)
                for loc in (0, 1, 2):
                    self._prog_p.disableAttributeArray(loc)
                self._vbo_lines.release()

            self._prog_p.setUniformValue("uSoft", 1.0)
            self._vbo_pts.bind()
            self._vbo_pts.allocate(buf.tobytes(), buf.nbytes)
            for loc, off, tsz in ((0, 0, 2), (1, 8, 4), (2, 24, 1)):
                self._prog_p.enableAttributeArray(loc)
                self._prog_p.setAttributeBuffer(loc, GL_FLOAT, off, tsz, s)

            draw_ranges = [
                (T0, N_STAR, 1.0),          # backdrop stars
                (G0, N_GAL, self._quality), # spiral dust
                (E0, N_RIBBON, 1.0),        # polar waveform gravity orbit
                (S0, N_SPARK, self._quality),
                (C0, N_CORE, 1.0),
            ]
            for start, count, q in draw_ranges:
                n = max(0, int(count * q))
                if n:
                    gl.glDrawArrays(GL_POINTS, start, n)
            for loc in (0, 1, 2):
                self._prog_p.disableAttributeArray(loc)
            self._vbo_pts.release()
            self._prog_p.release()

            # ---- vinyl, foreground right ----
            if not self.hide_hud:
                self._draw_cover(w, h, dpr)
        except Exception as e:
            key = str(e)[:64]
            if key not in self._err_once:
                self._err_once.add(key)
                import traceback
                print("paintGL error:", e, file=sys.stderr)
                traceback.print_exc()

    # ----------------------------------------------------------- tick ----
    def _tick(self):
        """MainWindow drives this together with set_audio once per frame."""
        self._on_tick()

    def _on_tick(self):
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self._last_tick))
        self._last_tick = now
        self._t += dt
        try:
            if len(self._bands_smooth) != len(self._bands):
                self._bands_smooth = np.zeros_like(self._bands)
            raw = self._bands
            sm = self._bands_smooth
            k = np.where(raw > sm, 1.0 - math.exp(-dt / 0.055),
                         1.0 - math.exp(-dt / 0.24)).astype(np.float32)
            self._bands_smooth = (sm + (raw - sm) * k).astype(np.float32)

            self._bass_s = _approach(self._bass_s, self._bass, dt, .045, .32)
            self._mid_s = _approach(self._mid_s, self._mid, dt, .10, .38)
            self._treb_s = _approach(self._treb_s, self._treble, dt, .045, .20)
            self._air_slow = _approach(self._air_slow, self._treb_s, dt,
                                       .30, .95)
            self._voc_s = _approach(self._voc_s, self._vocal, dt, .20, .48)
            self._energy_s = _approach(self._energy_s, self._energy, dt,
                                       .12, .45)
            self._width_s = _approach(self._width_s, self._width, dt,
                                      .22, .65)
            self._flow = _approach(self._flow, self._env, dt, .28, .75)
            self._bright_s = _approach(self._bright_s, self._bright, dt,
                                       .12, .40)
            self._lowslow = _approach(self._lowslow, self._low, dt,
                                      .65, 1.50)
            self._high_s = _approach(self._high_s, self._high, dt,
                                     .03, .16)
            self._pluck_s = _approach(self._pluck_s, self._pluck, dt,
                                      .035, .22)
            self._phrase = _approach(self._phrase, self._env, dt,
                                     .55, 1.35)
            self._vocal_swell = _approach(self._vocal_swell, self._voc_s,
                                          dt, .40, 1.10)

            incoming = self._beat_raw
            self._beat = max(self._beat * math.exp(-dt * 5.2), incoming)
            self._kick = max(self._kick, incoming * 0.95)
            # A pulse leaves the core on every fresh beat attack; its radial
            # front travels outward along BOTH arms (see _build).
            attacked = (incoming > 0.22
                        and incoming > self._beat_raw_prev + 0.06)
            if attacked:
                self._beat_age = 0.0
                self._beat_pulse = max(self._beat_pulse,
                                       min(1.0, incoming))
            else:
                self._beat_age = min(2.0, self._beat_age + dt)
            self._beat_raw_prev = incoming
            self._beat_pulse *= math.exp(-dt * 1.35)
            self._beat_raw *= math.exp(-dt * 9.0)
            self._kick *= math.exp(-dt * 4.2)
            # --- slow 8–30 s section state (macro only, never per-beat) ---
            self._onset_heat *= math.exp(-dt / 10.0)
            if attacked:
                self._onset_heat = min(1.5, self._onset_heat + 0.05)
            self._short_env = _approach(self._short_env, self._energy_s,
                                        dt, 1.8, 2.8)
            self._long_env = _approach(self._long_env, self._energy_s,
                                       dt, 8.0, 12.0)
            if self._long_env > 0.01:
                lift = max(-1.0, min(1.0,
                                     (self._short_env - self._long_env) / 0.25))
            else:
                lift = 0.0
            target = max(0.0, min(1.0,
                                  0.60 * self._short_env
                                  + 0.25 * min(1.0, self._onset_heat)
                                  + 0.15 * (0.5 + 0.5 * lift)))
            self._section = _approach(self._section, target, dt, 4.0, 8.0)
            # beat-driven zoom: snappy attack on clear transients, quick
            # release; sustained notes do not move this envelope
            self._zoom *= math.exp(-dt * 3.4)
            if self._kick > self._zoom:
                self._zoom = self._kick
            # smooth camera + internal rotation.  Sustained envelope drives
            # tangential swirl speed; kick owns only the radial bounce.
            self._ang += dt * (0.12 + (0.45 + 0.25 * self._intensity)
                               * self._flow)
            if self._playing or self._energy_s > 0.03:
                self._vinyl_angle -= dt * (0.32 + 0.62 * self._mid_s)
        except Exception:
            pass
        # adaptive quality: keep the composition fluid on weaker GPUs
        # Low-power mode caps quality at 0.50 and paces the GUI at 30 fps.
        # Do not treat that deliberate cap as spare headroom (no upscaling);
        # only pull the particle count down on a genuinely slow frame.
        lo = 20 if self._low_power else 44
        hi = 999 if self._low_power else 57
        qcap = 0.50 if self._low_power else 1.0
        if self.fps < lo and self._quality > 0.5:
            self._quality = max(0.5, self._quality - 0.02)
        elif self.fps > hi and self._quality < qcap:
            self._quality = min(qcap, self._quality + 0.01)
        self.update()

    # ----------------------------------------------------------- build ----
    def _isolate_layer(self, only):
        spans = {"galaxy": (G0, G1), "stars": (T0, T1),
                 "arms": (E0, E1), "sparks": (S0, S1),
                 "core": (C0, C1),
                 "nucleus": (C0 + N_GLOW, C0 + N_GLOW + N_NUC),
                 "flare": (C0 + N_GLOW + N_NUC, C1)}
        for name, (a, bnd) in spans.items():
            if name == only:
                continue
            if only == "core" and name in ("nucleus", "flare"):
                continue
            if only in ("nucleus", "flare") and name == "core":
                continue
            self._buf[a:bnd, 5] = 0.0
        if only != "galaxy":
            self._buf_lines[:, 5] = 0.0

    def _build(self, w, h, dpr=1.0):
        only = os.environ.get("MUSICVIZ_LAYER") or ""
        if self._native is not None:
            self._native.build(self, w, h, dpr)
            if only:
                self._isolate_layer(only)
            return self._buf, self._buf_lines, self._buf_spine, only
        t = self._t
        bass, mid, treb = self._bass, self._mid, self._treble
        voc = self._voc_s
        bass_s, mid_s = self._bass_s, self._mid_s
        treb_s = self._treb_s
        beat, inten = self._beat, self._intensity
        kick = self._kick
        beat_age, beat_pulse = self._beat_age, self._beat_pulse
        pulse_front = 0.16 + beat_age * 1.30
        pulse_on = pulse_front <= 1.12
        energy = self._energy_s
        flow = self._flow
        width = self._width_s
        bright = self._bright_s
        lowslow = self._lowslow
        high = self._high_s
        phrase = self._phrase
        vocal_swell = self._vocal_swell
        air_slow = self._air_slow
        g = self._gains
        kg = float(g.get("kick", 1.0))
        bg = float(g.get("bass", 1.0))
        vg = float(g.get("vocal", 1.0))
        hg = float(g.get("high", 1.0))
        wg = float(g.get("width", 1.0))
        cg = float(g.get("centroid", 1.0))
        pg = float(g.get("pluck", 1.0))
        zoom = min(2.0, self._zoom * kg)
        kick = min(1.5, self._kick * kg)
        beat_pulse = min(1.5, beat_pulse * kg)
        lowslow = min(1.5, lowslow * bg)
        flow = min(1.5, flow * vg)
        high = min(1.5, high * hg)
        air_slow = min(1.5, air_slow * hg)
        pluck = min(1.5, self._pluck_s * pg)
        width = max(0.0, min(1.0, width * wg))
        bright = max(0.0, min(1.0, bright * cg))
        # slow vocal/phrase channel: only the mid-radius hill of the ring
        # swells with it, never the whole composition at once
        ring_swell = max(0.0, min(1.5, (0.70 * phrase
                                        + 0.45 * vocal_swell) * vg))
        pulse = min(1.0, 0.40 * lowslow + 0.75 * kick)
        center_light = energy * (1.0 - width)
        side_light = energy * width
        # loudness only scales the sharp transient punch, not every layer
        drive = 1.0 - math.exp(
            -2.4 * max(0.0, min(1.0, 0.35 * inten + 0.65 * energy)))
        kick_scale = 0.012 + 0.008 * drive     # 1.2% .. 2% whole-frame kick
        kick_rr = 0.050 + 0.022 * drive        # inner-ring punch only
        pluck_rr = 0.050
        pluck_scale = 0.016
        bass_rr = 0.026
        vocal_rr = 0.050
        # interior brightness reference.  Every outer particle is capped
        # below this line so the periphery can never outshine the centre.
        core_lum = 0.95 + 0.32 * pulse + 0.55 * center_light
        macro = max(0.0, min(1.0, self._section))
        macro_drift = macro - 0.5
        bands = self._bands_smooth
        n_b = max(1, len(bands))
        buf = self._buf
        lbuf = self._buf_lines
        now = time.perf_counter()

        aspect = max(0.2, w / max(1, h))
        # composition: a little left of centre, leaving the right for vinyl
        cx_n = 0.425 if aspect > 1.45 else 0.5
        cy_n = 0.365
        cx = cx_n * 2.0 - 1.0
        cy = 1.0 - cy_n * 2.0

        # fixed camera tilt; the galaxy spins internally instead of the
        # camera yawing until the disk collapses into a vertical line
        pitch = (0.91 + (0.018 + 0.006 * macro_drift)
                 * math.sin(t * 0.055)
                 + (0.004 + 0.002 * macro_drift) * math.sin(t * 0.13))
        cxp, sxp = math.cos(pitch), math.sin(pitch)
        cam = 2.55 + (0.025 + 0.010 * macro_drift) * math.sin(t * 0.04)
        # camera scale is nearly fixed; only a small kick component is
        # global.  Every other channel moves a different radial zone.
        scale = 1.72 * (1.0 + kick_scale * zoom + pluck_scale * pluck)
        roll = (0.007 + 0.003 * macro_drift) * math.sin(t * 0.031 + 0.4)
        cr, sr = math.cos(roll), math.sin(roll)
        pan_x = (0.006 + 0.003 * macro_drift) * math.sin(t * 0.027 + 0.8)
        pan_y = (0.005 + 0.0025 * macro_drift) * math.sin(t * 0.021 + 0.2)
        unit_px = (scale / cam) * (h * 0.5)

        def project(x, y, z):
            y2 = y * cxp - z * sxp
            z3 = y * sxp + z * cxp + cam
            z3 = np.maximum(z3, 0.5)
            f = scale / z3
            sx = cx + x * f / aspect + pan_x
            sy = cy + y2 * f + pan_y
            if abs(roll) > 1e-6:
                dx, dy = sx - cx, sy - cy
                sx = cx + dx * cr - dy * sr
                sy = cy + dx * sr + dy * cr
            depth = np.clip(1.18 - (z3 - cam) * 0.42, 0.55, 1.25)
            return sx, sy, depth

        pal = self._pal
        bass_c = self._macro_color(pal["bass"])
        mid_a = self._macro_color(pal["mid_a"])
        mid_b = self._macro_color(pal["mid_b"])
        treb_c = self._macro_color(pal["treb"])
        voc_c = self._macro_color(pal["vocal"])
        white = np.array([1.0, 1.0, 1.0], np.float32)

        def write(seg, sx, sy, rgb, alpha, size):
            seg[:, 0] = sx
            seg[:, 1] = sy
            seg[:, 2] = np.clip(rgb[:, 0], 0, 1)
            seg[:, 3] = np.clip(rgb[:, 1], 0, 1)
            seg[:, 4] = np.clip(rgb[:, 2], 0, 1)
            seg[:, 5] = np.clip(alpha, 0, 1)
            seg[:, 6] = np.clip(size, 0.8, MAX_GL_POINT)

        # ============ background stars (screen space) ============
        seg = buf[T0:T1]
        # spectral centroid changes in-place scintillation speed only
        star_sin = np.sin(
            t * self._star_spd * (0.5 + 2.2 * bright) + self._star_ph)
        tw = np.clip(0.5 + 0.5 * star_sin, 0.0, 1.0)
        tw = tw ** 1.6
        sx = self._star_sx + 0.004 * np.sin(t * 0.017 + self._star_ph)
        sy = self._star_sy + 0.003 * np.cos(t * 0.013 + self._star_ph * 1.3)
        cool = _mix(np.full((N_STAR, 3), np.array([0.62, 0.74, 1.0],
                                                  np.float32), np.float32),
                    np.broadcast_to(mid_a, (N_STAR, 3)),
                    self._star_col[:, None] * 0.35)
        cols = cool * (0.55 + 0.45 * tw)[:, None]
        alpha = (0.045 + 0.18 * tw) * (0.65 + 0.35 * energy)
        star_vis = np.clip((0.55 + 0.45 * macro - self._star_col) / 0.10,
                           0.0, 1.0)
        alpha = alpha * (0.40 + 0.60 * star_vis)
        size = (0.75 + 1.05 * tw) * self._star_sz * dpr
        write(seg, sx, sy, cols, alpha, size)

        # ============ spiral galaxy (mids) ============
        r0, th0, z0, bandk, gw = self._modes[self._preset % len(self._modes)]
        band_idx = np.minimum((bandk * n_b).astype(np.int32), n_b - 1)
        amp = bands[band_idx]
        seg = buf[G0:G1]
        th = (th0 + self._ang * (1.0 - 0.16 * r0)
              + 0.028 * np.sin(r0 * 7.0 + t * 0.24 + self._g_ph1))
        rip = np.sin(r0 * 9.0 - t * 1.7 + self._g_ph2)
        pulse_gal = (beat_pulse
                     * np.exp(-((r0 - pulse_front) / 0.13) ** 2)
                     if pulse_on else np.zeros(N_GAL, np.float32))
        # each channel owns a different radial territory:
        #   kick  → inner core punch;  bass → slow disk breath;
        #   vocal → mid-ring swell (calm songs still undulate)
        kick_w = np.exp(-(r0 / 0.38) ** 2)
        bass_w = 0.30 + 0.70 * np.exp(-(r0 / 0.55) ** 2)
        vocal_w = np.exp(-((r0 - 0.62) / 0.26) ** 2)
        piano_w = 0.32 + 0.68 * np.exp(-((r0 - 0.62) / 0.42) ** 2)
        rr = r0 * (1.0 + kick_rr * zoom * kick_w
                   + bass_rr * lowslow * bass_w
                   + vocal_rr * ring_swell * vocal_w
                   + pluck_rr * pluck * piano_w)
        zz = z0 \
            + (0.018 + 0.020 * inten) * np.sin(th0 * 3.0 + t * 0.33
                                               + self._g_ph1) * r0
        x = rr * np.cos(th)
        y = rr * np.sin(th)
        sxg, syg, depth = project(x, y, zz)
        tt = np.clip(r0, 0.0, 1.0)[:, None]
        base = _mix(np.broadcast_to(mid_b, (N_GAL, 3)),
                    np.broadcast_to(mid_a, (N_GAL, 3)),
                    np.clip(tt * 1.10, 0.0, 1.0))
        core_col = _mix(voc_c, white, 0.12)
        core_k = np.exp(-r0 * 4.2)[:, None] * 0.48
        cols = _mix(base, np.broadcast_to(core_col, (N_GAL, 3)), core_k)
        arm_phase = (0.5 + 0.5 * np.sin(th0 * 3.0 + t * 0.10
                                         + self._g_ph2))[:, None]
        cols = _mix(cols, np.broadcast_to(voc_c, (N_GAL, 3)),
                    arm_phase * 0.16)
        cols = _mix(cols, np.broadcast_to(_mix(voc_c, white, 0.22),
                                          (N_GAL, 3)),
                    np.full((N_GAL, 1), 0.14 * float(np.clip(voc, 0, 1)),
                            np.float32))
        cols = _mix(cols, np.broadcast_to(white, (N_GAL, 3)),
                    (0.065 * pulse_gal)[:, None])
        gr = self._g_rand
        # width: reverb / harmony / wide pads light the outer dust
        outer_w = np.clip((r0 - 0.25) / 0.75, 0.0, 1.0)
        gr_rank = np.clip((gr - 0.55) / 0.60, 0.0, 1.0)
        dust_vis = np.clip((0.55 + 0.45 * macro - gr_rank) / 0.10,
                           0.0, 1.0)
        side_k = side_light * outer_w
        # spectral centroid: in-place scintillation (positively no coord
        # changes); brighter timbre → faster twinkle
        flick = 0.5 + 0.5 * np.sin(
            t * (2.0 + 7.0 * bright) + gr * 6.283 + r0 * 5.0)
        # sustained RMS envelope: a brightness density wave runs outward
        # along the existing spiral arms (no coordinate or radius change)
        flow_wave = 0.5 + 0.5 * np.sin(
            r0 * 9.0 - t * (1.6 + 2.8 * flow)
            + self._g_ph1 + th0 * 1.0)
        lum = (1.05 + 0.32 * amp + 0.20 * pulse_gal
               + 0.12 * (depth - 0.9)
               + 0.10 * ring_swell * vocal_w
               + 0.08 * pluck * piano_w
               + 0.08 * air_slow * outer_w
               + 0.12 * side_k
               + (flick - 0.5) * (0.10 + 0.28 * bright
                                  + 0.18 * high * outer_w)
               + (flow_wave - 0.5) * (0.14 + 0.10 * flow))
        lum = _soft_cap(lum, core_lum * (1.0 - 0.34 * outer_w))
        wlum = 0.55 + 0.45 * gw
        walpha = 0.45 + 0.55 * gw
        wsize = 0.65 + 0.35 * gw
        cols = cols * (0.86 - 0.20 * np.clip(r0, 0, 1))[:, None] \
            * (lum * wlum)[:, None] * (0.76 + 0.36 * gr)[:, None]
        alpha = (0.070 + 0.32 * amp + 0.10 * pulse_gal
                 + 0.06 * side_k + 0.04 * air_slow * outer_w) \
            * depth * (1.16 - 0.50 * np.clip(r0, 0, 1)) * walpha \
            * (0.72 + 0.42 * gr) \
            * (1.0 + (flick - 0.5) * (0.30 * bright
                                     + 0.16 * high * outer_w)) \
            * (1.0 + (flow_wave - 0.5) * 0.26 * flow) \
            * (1.0 + 0.12 * ring_swell * vocal_w) \
            * (1.0 + 0.06 * pluck * piano_w) \
            * (1.0 - 0.14 * outer_w) \
            * (1.0 - 0.35 * outer_w * (1.0 - dust_vis))
        size = (1.20 + 1.40 * amp + 0.25 * pulse_gal) \
            * (0.72 + 0.42 * depth) * (0.82 + 0.30 * gr) * wsize * dpr
        write(seg, sxg, syg, cols, alpha, size)

        # ============ arm-centred audio ribbons ============
        seg = buf[E0:E1]
        PER = N_RIB_PER
        rib_r = np.tile(np.linspace(0.16, 1.07, PER, dtype=np.float32), 2)
        rib_arm = np.repeat(np.array([0.0, math.pi], np.float32), PER)
        rib_bandk = np.clip((rib_r - 0.10) / 0.88, 0.0, 0.999)
        rib_bi = np.minimum((rib_bandk * n_b).astype(np.int32), n_b - 1)
        rib_amp = bands[rib_bi]
        rib_th = (rib_arm + rib_r * 4.0
                  + self._ang * (1.0 - 0.16 * rib_r)
                  + self._rib_scatter * (0.075 + 0.135 * rib_r)
                  + 0.025 * np.sin(rib_r * 7.0 + t * 0.24 + rib_arm * 0.7))
        rib_kick_w = np.exp(-(rib_r / 0.38) ** 2)
        rib_bass_w = 0.30 + 0.70 * np.exp(-(rib_r / 0.55) ** 2)
        rib_vocal_w = np.exp(-((rib_r - 0.62) / 0.26) ** 2)
        rib_piano_w = 0.32 + 0.68 * np.exp(-((rib_r - 0.62) / 0.42) ** 2)
        rib_rr = rib_r * (1.0 + kick_rr * zoom * rib_kick_w
                          + bass_rr * lowslow * rib_bass_w
                          + vocal_rr * ring_swell * rib_vocal_w
                          + pluck_rr * pluck * rib_piano_w) \
            + self._rib_rj * (0.022 + 0.035 * rib_r)
        rx = rib_rr * np.cos(rib_th)
        ry = rib_rr * np.sin(rib_th)
        rz = self._rib_z + 0.012 * np.sin(
            rib_r * 14.0 - t * 1.5 + rib_arm * 2.1)
        sxa, sya, da = project(rx, ry, rz)
        # sustained RMS envelope: the brightness wave runs faster along the
        # spiral, so held notes keep flowing forward instead of trembling
        travel = (0.5 + 0.5 * np.sin(rib_r * 10.0 - t * (2.8 + 2.0 * flow)
                                      + rib_arm * 1.7)) ** 2.2
        aw = np.clip(rib_amp * (0.16 + 0.84 * travel), 0.0, 1.25)
        tc = np.clip((rib_r - 0.16) / 0.91, 0.0, 1.0)[:, None]
        inner_c = _mix(voc_c, white, 0.26)
        mid_mix = np.clip(tc / 0.45, 0.0, 1.0)
        outer_mix = np.clip((tc - 0.38) / 0.62, 0.0, 1.0)
        rcol = _mix(np.broadcast_to(inner_c, (N_RIBBON, 3)),
                    np.broadcast_to(mid_b, (N_RIBBON, 3)), mid_mix)
        rcol = _mix(rcol, np.broadcast_to(mid_a, (N_RIBBON, 3)), outer_mix)
        rcol = _mix(rcol, np.broadcast_to(white, (N_RIBBON, 3)),
                    np.clip(aw * 0.20, 0, 0.70)[:, None])
        side_rib = side_light * outer_mix[:, 0]
        rflick = 0.5 + 0.5 * np.sin(
            t * (2.2 + 7.0 * bright) + self._rib_rj * 6.283 + rib_r * 6.0)
        rib_factor = (0.84 + 0.55 * aw + 0.12 * side_rib
                      + 0.08 * ring_swell * (1.0 - outer_mix[:, 0])
                      + (rflick - 0.5) * (0.10 + 0.26 * bright
                                          + 0.16 * high * outer_mix[:, 0]))
        rib_factor = _soft_cap(
            rib_factor, core_lum * (1.0 - 0.30 * outer_mix[:, 0]))
        rcol = rcol * rib_factor[:, None]
        ralpha = np.clip(
            (0.13 + 0.55 * aw + 0.08 * side_rib
             + 0.06 * ring_swell * (1.0 - outer_mix[:, 0]))
            * (0.72 + 0.28 * mid_s) * da,
            0.0, 0.92)
        ralpha *= (1.0 - 0.14 * outer_mix[:, 0])
        rsize = (1.35 + 1.40 * aw) \
            * (0.80 + 0.35 * da) * dpr
        write(seg, sxa, sya, rcol, ralpha, rsize)

        # ============ treble fireflies living inside the arms ============
        seg = buf[S0:S1]
        sp_kick_w = np.exp(-(self._sp_r / 0.38) ** 2)
        sp_bass_w = 0.30 + 0.70 * np.exp(-(self._sp_r / 0.55) ** 2)
        sp_vocal_w = np.exp(-((self._sp_r - 0.62) / 0.26) ** 2)
        sp_piano_w = 0.32 + 0.68 * np.exp(-((self._sp_r - 0.62) / 0.42) ** 2)
        sr = (self._sp_r * (1.0 + kick_rr * zoom * sp_kick_w
                            + bass_rr * lowslow * sp_bass_w
                            + vocal_rr * ring_swell * sp_vocal_w
                            + pluck_rr * pluck * sp_piano_w)
              + 0.012 * np.sin(t * 0.30 + self._sp_ph))
        sth = (self._sp_th + self._ang * (1.0 - 0.16 * self._sp_r)
               + 0.018 * np.sin(t * 0.21 + self._sp_ph * 0.7))
        sz = (self._sp_z
              + 0.012 * np.sin(t * 0.50 + self._sp_ph))
        sxsp, sysp, dsp = project(sr * np.cos(sth), sr * np.sin(sth), sz)
        sb_amp = bands[np.minimum(
            (np.clip((self._sp_r - 0.10) / 0.88, 0, 0.999) * n_b)
            .astype(np.int32), n_b - 1)]
        tw_raw = np.sin(
            t * self._sp_spd * (0.5 + 2.4 * bright) + self._sp_ph)
        tw = np.clip(
            0.5 + (0.5 + 0.22 * high) * tw_raw, 0.0, 1.0) ** 2.4
        fcol = _mix(treb_c[None, :], voc_c[None, :],
                    (0.20 * self._sp_k)[:, None])
        side_sp = side_light * np.clip((self._sp_r - 0.3) / 0.7, 0.0, 1.0)
        outer_sp = np.clip((self._sp_r - 0.3) / 0.7, 0.0, 1.0)
        sp_vis = np.clip((0.50 + 0.50 * macro - self._sp_k) / 0.12,
                         0.0, 1.0)
        sp_factor = ((0.72 + 0.28 * tw) * (0.86 + 0.24 * sb_amp)
                     + 0.08 * air_slow * outer_sp)
        sp_factor = _soft_cap(sp_factor, core_lum * (1.0 - 0.24 * outer_sp))
        cols = fcol * sp_factor[:, None]
        alpha = (0.040 + 0.44 * tw * (0.35 + 0.65 * treb_s)
                 + 0.08 * side_sp) \
            * (0.75 + 0.25 * treb_s) * dsp * (0.45 + 0.55 * sp_vis)
        size = (0.90 + 1.35 * tw * (0.55 + 0.45 * self._sp_k)) * dpr
        write(seg, sxsp, sysp, cols, alpha, size)

        # ============ glowing core ============
        zx, zy, _zd = project(np.zeros(1, np.float32),
                              np.zeros(1, np.float32),
                              np.zeros(1, np.float32))
        sx0, sy0 = float(zx[0]), float(zy[0])
        # 1) nucleus: compact, crisp, saturated rather than a white blob
        seg = buf[C0 + N_GLOW:C0 + N_GLOW + N_NUC]
        rad_px = unit_px * (0.008 + 0.030 * self._co_rad
                            * (1.0 + 0.12 * lowslow + 0.18 * kick))
        sx = sx0 + self._co2[:N_NUC, 0] * rad_px / (w / 2.0)
        sy = sy0 + self._co2[:N_NUC, 1] * rad_px / (h / 2.0)
        ncol = _mix(np.broadcast_to(mid_a, (N_NUC, 3)),
                    np.broadcast_to(_mix(voc_c, white, 0.16),
                                    (N_NUC, 3)),
                    self._co_hue[:, None] * 0.72)
        # Mid-heavy content (singer / solo instrument centred) lights the
        # white core; this is independent of how wide the mix is.
        core_raw = (0.70 + 0.30 * pulse + 0.22 * self._co_rand
                    + 0.55 * center_light)
        ncol = ncol * _soft_cap(core_raw, core_lum)[:, None]
        alpha = np.clip(0.06 + 0.11 * self._co_rand + 0.06 * pulse
                        + 0.16 * center_light, 0.0, 0.56)
        size = (0.95 + 1.30 * self._co_rand + 0.25 * lowslow
                + 0.35 * kick + 0.45 * center_light) * dpr
        write(seg, sx, sy, ncol, alpha, size)

        # 2) anamorphic ray dust: tapered, never a hard white cross
        seg = buf[C0 + N_GLOW + N_NUC:C1]
        nh = int(N_FLARE * 0.56)
        nv = N_FLARE - nh
        uh = np.linspace(-1.0, 1.0, nh, dtype=np.float32)
        uv = np.linspace(-1.0, 1.0, nv, dtype=np.float32)
        span_x = unit_px * (0.28 + 0.16 * lowslow + 0.14 * kick)
        span_y = unit_px * (0.16 + 0.10 * lowslow + 0.09 * kick)
        sx = np.concatenate([sx0 + uh * span_x / (w / 2.0),
                             sx0 + self._flare_jx * dpr / (w / 2.0)])
        sy = np.concatenate([sy0 + self._flare_jy * dpr / (h / 2.0),
                             sy0 + uv * span_y / (h / 2.0)])
        taper = (1.0 - np.abs(np.concatenate([uh, uv])) ** 1.5) ** 1.8
        ray_c = _mix(mid_a, voc_c, 0.35)
        cols = ray_c[None, :] * (0.70 + 0.30 * taper)[:, None]
        alpha = _soft_cap(taper * (0.085 + 0.12 * lowslow + 0.14 * kick
                                   + 0.26 * center_light), 0.44)
        size = (1.0 + 1.6 * taper) * dpr
        write(seg, sx, sy, cols, alpha, size)

        # ============ optional layer isolation ============
        if only:
            self._isolate_layer(only)

        # ============ galaxy silk trails ============
        cur_x = buf[G0:G1, 0]
        cur_y = buf[G0:G1, 1]
        preset_changed = self._preset != self._preset_prev
        if self._have_prev and not preset_changed:
            jump = (cur_x - self._prev_sx) ** 2 \
                + (cur_y - self._prev_sy) ** 2
            ok = (jump < 0.012).astype(np.float32)
            lbuf[0::2, 0] = self._prev_sx
            lbuf[0::2, 1] = self._prev_sy
            lbuf[0::2, 2:5] = buf[G0:G1, 2:5] * 0.30
            lbuf[0::2, 5] = buf[G0:G1, 5] * 0.24 * ok
            lbuf[0::2, 6] = 1.0
            lbuf[1::2, 0] = cur_x
            lbuf[1::2, 1] = cur_y
            lbuf[1::2, 2:5] = buf[G0:G1, 2:5] * 0.30
            lbuf[1::2, 5] = buf[G0:G1, 5] * 0.24 * ok
            lbuf[1::2, 6] = 1.0
        else:
            lbuf[:, 5] = 0.0
            self._have_prev = True
        self._prev_sx[:] = cur_x
        self._prev_sy[:] = cur_y
        self._preset_prev = self._preset

        return buf, lbuf, self._buf_spine, only


def create_visualizer(parent=None):
    return GLViz(parent)
