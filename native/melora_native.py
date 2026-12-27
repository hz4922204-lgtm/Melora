"""ctypes bridge to the optional native galaxy frame builder.

The pure-Python builder remains the reference implementation.  If the DLL is
missing, or fails to load, GLViz keeps using the Python path.
"""
from __future__ import annotations

import ctypes
import math
import os
import sys

import numpy as np


# Pointer-table indices.  Keep in sync with native/gl_fast.c.
P_R0 = 0
P_TH0 = 1
P_Z0 = 2
P_BANDK = 3
P_GW = 4
P_G_KICK_W = 5
P_G_BASS_W = 6
P_G_VOCAL_W = 7
P_G_PIANO_W = 8
P_G_CORE_K = 9
P_G_BASE_K = 10
P_G_OUTER_W = 11
P_G_GR_RANK = 12
P_G_R_CLIP = 13
P_G_BAND_IDX = 14
P_STAR_SX = 15
P_STAR_SY = 16
P_STAR_PH = 17
P_STAR_SPD = 18
P_STAR_SZ = 19
P_STAR_COL = 20
P_SP_R = 21
P_SP_TH = 22
P_SP_Z = 23
P_SP_K = 24
P_SP_PH = 25
P_SP_SPD = 26
P_SP_KICK_W = 27
P_SP_BASS_W = 28
P_SP_VOCAL_W = 29
P_SP_PIANO_W = 30
P_SP_BI = 31
P_CO2 = 32
P_CO_RAD = 33
P_CO_RAND = 34
P_CO_HUE = 35
P_FLARE_JY = 36
P_FLARE_JX = 37
P_G_PH1 = 38
P_G_PH2 = 39
P_G_RAND = 40
P_RIB_R = 41
P_RIB_ARM = 42
P_RIB_BANDK = 43
P_RIB_SCATTER = 44
P_RIB_RJ = 45
P_RIB_Z = 46
P_RIB_KICK_W = 47
P_RIB_BASS_W = 48
P_RIB_VOCAL_W = 49
P_RIB_PIANO_W = 50
P_RIB_BI = 51
P_BANDS = 52
P_BUF = 53
P_LBUF = 54
P_PREV_SX = 55
P_PREV_SY = 56
P_G_S7 = 57
P_G_C7 = 58
P_G_SZZ = 59
P_G_CZZ = 60
P_G_SARM = 61
P_G_CARM = 62
P_G_SFL = 63
P_G_CFL = 64
P_G_SFLOW = 65
P_G_CFLOW = 66
P_COUNT = 67

# Scalar indices, also shared with native/gl_fast.c.
S_T = 0
S_ANG = 1
S_W = 2
S_H = 3
S_DPR = 4
S_VOC = 5
S_MID_S = 6
S_TREB_S = 7
S_ENERGY = 8
S_FLOW = 9
S_WIDTH = 10
S_BRIGHT = 11
S_LOWSLOW = 12
S_HIGH = 13
S_PHRASE = 14
S_VOCAL_SWELL = 15
S_AIR_SLOW = 16
S_PLUCK = 17
S_ZOOM = 18
S_KICK = 19
S_BEAT_PULSE = 20
S_BEAT_AGE = 21
S_INTEN = 22
S_SECTION = 23
S_GAIN_KICK = 24
S_GAIN_BASS = 25
S_GAIN_VOCAL = 26
S_GAIN_HIGH = 27
S_GAIN_WIDTH = 28
S_GAIN_CENTROID = 29
S_GAIN_PLUCK = 30
S_MID_A_R = 31
S_MID_A_G = 32
S_MID_A_B = 33
S_MID_B_R = 34
S_MID_B_G = 35
S_MID_B_B = 36
S_TREB_C_R = 37
S_TREB_C_G = 38
S_TREB_C_B = 39
S_VOC_C_R = 40
S_VOC_C_G = 41
S_VOC_C_B = 42
S_COUNT = 43


def _f32(x):
    return np.ascontiguousarray(x, dtype=np.float32)


def _i32(x):
    return np.ascontiguousarray(x, dtype=np.int32)


def _load_dll():
    names = ["gl_fast.dll"]
    roots = [os.path.dirname(os.path.abspath(__file__))]
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        roots.append(meipass)
        roots.append(os.path.join(meipass, "_internal"))
    if getattr(sys, "frozen", False):
        roots.append(os.path.dirname(sys.executable))
        roots.append(os.path.join(os.path.dirname(sys.executable), "_internal"))
    for root in roots:
        for name in names:
            path = os.path.join(root, name)
            if os.path.isfile(path):
                try:
                    return ctypes.CDLL(path)
                except OSError:
                    continue
    return None


class NativeBuilder:
    def __init__(self, viz):
        import gl_viz as gv

        self._dll = _load_dll()
        if self._dll is None:
            raise RuntimeError("gl_fast.dll not found")
        self._fn = self._dll.melora_build
        self._fn.restype = None
        self._fn.argtypes = [
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_double),
        ] + [ctypes.c_int] * 10

        self._n_gal = int(gv.N_GAL)
        self._n_star = int(gv.N_STAR)
        self._n_rib_per = int(gv.N_RIB_PER)
        self._n_ribbon = int(gv.N_RIBBON)
        self._n_spark = int(gv.N_SPARK)
        self._n_nuc = int(gv.N_NUC)
        self._n_flare = int(gv.N_FLARE)
        self._n_glow = int(gv.N_GLOW)
        self._n_core = self._n_nuc + self._n_flare
        self._n_b = len(viz._bands_smooth)

        self._ptrs = (ctypes.c_void_p * P_COUNT)()
        self._scalars = (ctypes.c_double * S_COUNT)()
        self._keep = []
        self._mode_id = None

        self._setp = self._set_pointer
        self._arrays = []

        # Static ribbon geometry and weights (same formulas as GLViz._build).
        n_b = self._n_b
        rib_r = _f32(np.tile(np.linspace(0.16, 1.07, self._n_rib_per,
                                         dtype=np.float32), 2))
        rib_arm = _f32(np.repeat(np.array([0.0, math.pi], np.float32),
                                 self._n_rib_per))
        rib_bandk = _f32(np.clip((rib_r - 0.10) / 0.88, 0.0, 0.999))
        rib_bi = _i32(np.minimum((rib_bandk * n_b).astype(np.int32),
                                 n_b - 1))
        rib_weights = [
            _f32(np.exp(-(rib_r / 0.38) ** 2)),
            _f32(0.30 + 0.70 * np.exp(-(rib_r / 0.55) ** 2)),
            _f32(np.exp(-((rib_r - 0.62) / 0.26) ** 2)),
            _f32(0.32 + 0.68 * np.exp(-((rib_r - 0.62) / 0.42) ** 2)),
        ]
        rib_arrays = {
            P_RIB_R: rib_r, P_RIB_ARM: rib_arm, P_RIB_BANDK: rib_bandk,
            P_RIB_SCATTER: _f32(viz._rib_scatter), P_RIB_RJ: _f32(viz._rib_rj),
            P_RIB_Z: _f32(viz._rib_z), P_RIB_KICK_W: rib_weights[0],
            P_RIB_BASS_W: rib_weights[1], P_RIB_VOCAL_W: rib_weights[2],
            P_RIB_PIANO_W: rib_weights[3], P_RIB_BI: rib_bi,
        }
        for idx, arr in rib_arrays.items():
            self._ptrs[idx] = arr.ctypes.data
            self._arrays.append(arr)

        # Static spark geometry and weights.
        sp_r = _f32(viz._sp_r)
        sp_bandk = _f32(np.clip((sp_r - 0.10) / 0.88, 0.0, 0.999))
        sp_bi = _i32(np.minimum((sp_bandk * n_b).astype(np.int32),
                                n_b - 1))
        sp_arrays = {
            P_SP_R: sp_r, P_SP_TH: _f32(viz._sp_th),
            P_SP_Z: _f32(viz._sp_z), P_SP_K: _f32(viz._sp_k),
            P_SP_PH: _f32(viz._sp_ph), P_SP_SPD: _f32(viz._sp_spd),
            P_SP_KICK_W: _f32(np.exp(-(sp_r / 0.38) ** 2)),
            P_SP_BASS_W: _f32(0.30 + 0.70 * np.exp(-(sp_r / 0.55) ** 2)),
            P_SP_VOCAL_W: _f32(np.exp(-((sp_r - 0.62) / 0.26) ** 2)),
            P_SP_PIANO_W: _f32(0.32 + 0.68 * np.exp(-((sp_r - 0.62) / 0.42) ** 2)),
            P_SP_BI: sp_bi,
        }
        for idx, arr in sp_arrays.items():
            self._ptrs[idx] = arr.ctypes.data
            self._arrays.append(arr)

        # Core / flare / star / common phase arrays.
        common = {
            P_CO2: _f32(viz._co2), P_CO_RAD: _f32(viz._co_rad),
            P_CO_RAND: _f32(viz._co_rand), P_CO_HUE: _f32(viz._co_hue),
            P_FLARE_JY: _f32(viz._flare_jy), P_FLARE_JX: _f32(viz._flare_jx),
            P_G_PH1: _f32(viz._g_ph1), P_G_PH2: _f32(viz._g_ph2),
            P_G_RAND: _f32(viz._g_rand),
            P_STAR_SX: _f32(viz._star_sx), P_STAR_SY: _f32(viz._star_sy),
            P_STAR_PH: _f32(viz._star_ph), P_STAR_SPD: _f32(viz._star_spd),
            P_STAR_SZ: _f32(viz._star_sz), P_STAR_COL: _f32(viz._star_col),
            P_BUF: viz._buf, P_LBUF: viz._buf_lines,
            P_PREV_SX: viz._prev_sx, P_PREV_SY: viz._prev_sy,
        }
        for idx, arr in common.items():
            self._ptrs[idx] = arr.ctypes.data
            self._keep.append(arr)

        # Precompute per-mode galaxy weights once (they are spatially static).
        self._modes = []
        gr = _f32(viz._g_rand)
        ph1 = _f32(viz._g_ph1)
        ph2 = _f32(viz._g_ph2)
        for r, th, z, band, gw in viz._modes:
            r = _f32(r)
            th = _f32(th)
            data = {
                P_R0: r, P_TH0: th, P_Z0: _f32(z),
                P_BANDK: _f32(band), P_GW: _f32(gw),
                P_G_KICK_W: _f32(np.exp(-(r / 0.38) ** 2)),
                P_G_BASS_W: _f32(0.30 + 0.70 * np.exp(-(r / 0.55) ** 2)),
                P_G_VOCAL_W: _f32(np.exp(-((r - 0.62) / 0.26) ** 2)),
                P_G_PIANO_W: _f32(0.32 + 0.68 * np.exp(-((r - 0.62) / 0.42) ** 2)),
                P_G_CORE_K: _f32(np.exp(-r * 4.2) * 0.48),
                P_G_BASE_K: _f32(np.clip(np.clip(r, 0.0, 1.0) * 1.10, 0.0, 1.0)),
                P_G_OUTER_W: _f32(np.clip((r - 0.25) / 0.75, 0.0, 1.0)),
                P_G_GR_RANK: _f32(np.clip((gr - 0.55) / 0.60, 0.0, 1.0)),
                P_G_R_CLIP: _f32(np.clip(r, 0.0, 1.0)),
                P_G_BAND_IDX: _i32(np.minimum((band * n_b).astype(np.int32),
                                              n_b - 1)),
                P_G_S7: _f32(np.sin(r * 7.0 + ph1)),
                P_G_C7: _f32(np.cos(r * 7.0 + ph1)),
                P_G_SZZ: _f32(np.sin(th * 3.0 + ph1)),
                P_G_CZZ: _f32(np.cos(th * 3.0 + ph1)),
                P_G_SARM: _f32(np.sin(th * 3.0 + ph2)),
                P_G_CARM: _f32(np.cos(th * 3.0 + ph2)),
                P_G_SFL: _f32(np.sin(gr * 6.283 + r * 5.0)),
                P_G_CFL: _f32(np.cos(gr * 6.283 + r * 5.0)),
                P_G_SFLOW: _f32(np.sin(r * 9.0 + ph1 + th)),
                P_G_CFLOW: _f32(np.cos(r * 9.0 + ph1 + th)),
            }
            self._modes.append(data)

        self._ptrs[P_BANDS] = viz._bands_smooth.ctypes.data

    def _set_pointer(self, idx, arr):
        self._ptrs[idx] = arr.ctypes.data

    def _apply_mode(self, idx):
        data = self._modes[idx % len(self._modes)]
        for key, arr in data.items():
            self._ptrs[key] = arr.ctypes.data
        self._mode_id = idx % len(self._modes)

    def build(self, viz, w, h, dpr):
        mode = viz._preset % len(self._modes)
        if self._mode_id != mode:
            self._apply_mode(mode)
        self._ptrs[P_BANDS] = viz._bands_smooth.ctypes.data
        s = self._scalars
        s[S_T] = viz._t
        s[S_ANG] = viz._ang
        s[S_W] = float(w)
        s[S_H] = float(h)
        s[S_DPR] = float(dpr)
        s[S_VOC] = viz._voc_s
        s[S_MID_S] = viz._mid_s
        s[S_TREB_S] = viz._treb_s
        s[S_ENERGY] = viz._energy_s
        s[S_FLOW] = viz._flow
        s[S_WIDTH] = viz._width_s
        s[S_BRIGHT] = viz._bright_s
        s[S_LOWSLOW] = viz._lowslow
        s[S_HIGH] = viz._high_s
        s[S_PHRASE] = viz._phrase
        s[S_VOCAL_SWELL] = viz._vocal_swell
        s[S_AIR_SLOW] = viz._air_slow
        s[S_PLUCK] = viz._pluck_s
        s[S_ZOOM] = viz._zoom
        s[S_KICK] = viz._kick
        s[S_BEAT_PULSE] = viz._beat_pulse
        s[S_BEAT_AGE] = viz._beat_age
        s[S_INTEN] = viz._intensity
        s[S_SECTION] = viz._section
        g = viz._gains
        s[S_GAIN_KICK] = float(g.get("kick", 1.0))
        s[S_GAIN_BASS] = float(g.get("bass", 1.0))
        s[S_GAIN_VOCAL] = float(g.get("vocal", 1.0))
        s[S_GAIN_HIGH] = float(g.get("high", 1.0))
        s[S_GAIN_WIDTH] = float(g.get("width", 1.0))
        s[S_GAIN_CENTROID] = float(g.get("centroid", 1.0))
        s[S_GAIN_PLUCK] = float(g.get("pluck", 1.0))
        pal = viz._pal
        mid_a = viz._macro_color(pal["mid_a"])
        mid_b = viz._macro_color(pal["mid_b"])
        treb_c = viz._macro_color(pal["treb"])
        voc_c = viz._macro_color(pal["vocal"])
        s[S_MID_A_R], s[S_MID_A_G], s[S_MID_A_B] = map(float, mid_a)
        s[S_MID_B_R], s[S_MID_B_G], s[S_MID_B_B] = map(float, mid_b)
        s[S_TREB_C_R], s[S_TREB_C_G], s[S_TREB_C_B] = map(float, treb_c)
        s[S_VOC_C_R], s[S_VOC_C_G], s[S_VOC_C_B] = map(float, voc_c)
        preset_changed = 1 if viz._preset != viz._preset_prev else 0
        have_prev = 1 if viz._have_prev else 0
        self._fn(
            self._ptrs, s,
            self._n_gal, self._n_star, self._n_rib_per, self._n_spark,
            self._n_nuc, self._n_flare, self._n_glow,
            self._n_b, have_prev, preset_changed,
        )
        viz._have_prev = True
        viz._preset_prev = viz._preset
