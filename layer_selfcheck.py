# -*- coding: utf-8 -*-
"""Offline synthetic checks for the audio → visual channel separation.

Run from the tuner panel or directly:  python layer_selfcheck.py
No sound device is needed: the same SpectrumCapture analyzer is fed
deterministic synthetic stereo signals.
"""
import os
import sys

import numpy as np

from audio import SpectrumCapture, SAMPLE_RATE, BLOCK, N_FFT
from i18n import tr


def _feed(left, right, seconds=4.0):
    cap = SpectrumCapture(SAMPLE_RATE)
    buf = np.zeros(N_FFT, dtype=np.float32)
    low_hits = high_hits = mid_hits = 0
    prev_low = prev_high = prev_mid = 99
    n = min(len(left), int(seconds * SAMPLE_RATE))
    for i in range(0, n - BLOCK, BLOCK):
        l = left[i:i + BLOCK].astype(np.float32)
        r = right[i:i + BLOCK].astype(np.float32)
        mid = 0.5 * (l + r)
        side = 0.5 * (l - r)
        cap._mid_ms_hist.append(
            float(np.mean(np.square(mid), dtype=np.float64)))
        cap._side_ms_hist.append(
            float(np.mean(np.square(side), dtype=np.float64)))
        if len(cap._mid_ms_hist) > 16:
            cap._mid_ms_hist.pop(0)
            cap._side_ms_hist.pop(0)
        cap._mid_rms_block = float(np.sqrt(np.mean(cap._mid_ms_hist)))
        cap._side_rms_block = float(np.sqrt(np.mean(cap._side_ms_hist)))
        buf = np.roll(buf, -BLOCK)
        buf[-BLOCK:] = mid.astype(np.float32)
        cap._analyze(buf)
        if cap._low_gap == 0 and prev_low != 0:
            low_hits += 1
        if cap._high_gap == 0 and prev_high != 0:
            high_hits += 1
        if cap._mid_gap == 0 and prev_mid != 0:
            mid_hits += 1
        prev_low, prev_high, prev_mid = (cap._low_gap, cap._high_gap,
                                         cap._mid_gap)
    return {"cap": cap, "low": low_hits, "high": high_hits,
            "mid": mid_hits,
            "width": cap.width, "brightness": cap.brightness,
            "energy": cap.energy, "beat": cap.beat}


def _signals():
    sr = SAMPLE_RATE
    t = np.arange(int(sr * 4.0)) / sr

    pad = ((0.20 + 0.025 * np.sin(2 * np.pi * 5.2 * t))
           * np.sin(2 * np.pi * 220 * t)
           + 0.12 * np.sin(2 * np.pi * 330 * t
                            + 0.4 * np.sin(2 * np.pi * 5 * t)))

    kick = np.zeros_like(t)
    for start in np.arange(0.1, 3.9, 0.5):
        n0 = int(start * sr)
        n1 = min(len(t), n0 + int(0.16 * sr))
        tt = np.arange(n1 - n0) / sr
        kick[n0:n1] += 0.7 * np.exp(-tt * 30) * np.sin(2 * np.pi * 55 * tt)
    loud_pad = 0.35 * np.sin(2 * np.pi * 200 * t) \
        + 0.2 * np.sin(2 * np.pi * 400 * t)
    compressed = np.tanh(2.8 * (kick + loud_pad)) * 0.95

    rng = np.random.default_rng(1)
    hat = np.zeros_like(t)
    for start in np.arange(0.0, 4.0, 0.25):
        n0 = int(start * sr)
        n1 = min(len(t), n0 + int(0.03 * sr))
        n = n1 - n0
        tt = np.arange(n) / sr
        w = np.diff(np.diff(rng.normal(0, 1, n), prepend=0), prepend=0)
        hat[n0:n1] += w * 0.8 * np.exp(-tt * 120)
    hihat_bass = hat + 0.25 * np.sin(2 * np.pi * 50 * t)

    piano = np.zeros_like(t)
    for start in np.arange(0.1, 3.9, 0.5):
        n0 = int(start * sr)
        n1 = min(len(t), n0 + int(1.2 * sr))
        tt = np.arange(n1 - n0) / sr
        for h in range(1, 8):
            fr = 440.0 * h
            if fr > 8000:
                break
            piano[n0:n1] += (0.22 / h * np.exp(-tt * (2.5 + 0.7 * h))
                             * np.sin(2 * np.pi * fr * tt))

    side = 0.2 * np.sin(2 * np.pi * 500 * t)
    return pad, compressed, hihat_bass, piano, side, t


def run_selfcheck():
    pad, compressed, hihat_bass, piano, side, t = _signals()
    checks = []

    r = _feed(pad, pad)
    ok = r["low"] == 0 and r["high"] == 0 and r["mid"] == 0
    checks.append((tr("长音/颤音 不误触发瞬态",
                      "Sustained tone/vibrato does not trigger transients"), ok,
                   f"low={r['low']} mid={r['mid']} high={r['high']}"))

    r = _feed(compressed, compressed)
    ok = r["low"] >= 6
    checks.append((tr("压缩鼓组 低频瞬态稳定命中",
                      "Compressed drums trigger low transients"), ok,
                   f"low={r['low']} high={r['high']}"))

    r = _feed(hihat_bass, hihat_bass)
    ok = r["high"] >= 6 and r["low"] == 0
    checks.append((tr("踩镲 → 高频通道，不触发径向",
                      "Hi-hats hit the high band, not the radial pulse"), ok,
                   f"low={r['low']} high={r['high']}"))

    r = _feed(piano, piano)
    ok = r["mid"] >= 6
    checks.append((tr("钢琴/拨弦 → 中频击键通道",
                      "Piano/plucks hit the mid transient channel"), ok,
                   f"mid={r['mid']} low={r['low']} high={r['high']}"))

    r1 = _feed(pad, pad)
    r2 = _feed(pad + side, pad - side)
    ok = r1["width"] < 0.10 and r2["width"] > 0.40
    checks.append((tr("Mid/Side 声场宽度可区分",
                      "Mid/Side width is distinguishable"), ok,
                   f"narrow={r1['width']:.2f} wide={r2['width']:.2f}"))

    # spectral centroid: low bass is darker than bright treble
    low = 0.25 * np.sin(2 * np.pi * 60 * t)
    bright = 0.12 * np.sin(2 * np.pi * 4000 * t)
    r1 = _feed(low, low)
    r2 = _feed(bright, bright)
    ok = r2["brightness"] > r1["brightness"] + 0.25
    checks.append((tr("频谱质心：低频暗 / 高频亮",
                      "Spectral centroid: bass dark / treble bright"), ok,
                   f"low={r1['brightness']:.2f} high={r2['brightness']:.2f}"))

    failed = [c for c in checks if not c[1]]
    lines = [f"{'PASS' if c[1] else 'FAIL'}  {c[0]}  ({c[2]})"
             for c in checks]
    return (len(failed) == 0), "\n".join(lines)


if __name__ == "__main__":
    ok, summary = run_selfcheck()
    print(summary)
    sys.exit(0 if ok else 1)
