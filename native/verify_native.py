"""Regression check: native frame builder vs the Python reference.

Run from the repository root:
    python native/verify_native.py

It verifies every vertex attribute and the silk-trail buffer, including
layer-isolation modes, and prints a median build-time comparison.
"""
import os
import statistics
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PyQt6.QtWidgets import QApplication


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

app = QApplication.instance() or QApplication([])

os.environ["MUSICVIZ_NO_NATIVE"] = "1"
import gl_viz  # noqa: E402
py_viz = gl_viz.GLViz()
os.environ.pop("MUSICVIZ_NO_NATIVE", None)
native_viz = gl_viz.GLViz()
assert py_viz._native is None
assert native_viz._native is not None, "gl_fast.dll did not load"


SCALARS = [
    "_voc_s", "_mid_s", "_treb_s", "_energy_s", "_flow", "_width_s",
    "_bright_s", "_lowslow", "_high_s", "_phrase", "_vocal_swell",
    "_air_slow", "_pluck_s", "_zoom", "_kick", "_beat_pulse", "_beat_age",
    "_intensity", "_section",
]


def apply_state(viz, state):
    for key, value in state["attrs"].items():
        setattr(viz, key, value)
    viz._t = state["t"]
    viz._ang = state["ang"]
    viz._preset = state["preset"]
    viz._preset_prev = state["prev"]
    viz._have_prev = state["have_prev"]
    viz._bands_smooth = state["bands"]
    viz._gains = state["gains"]


def make_states(seed, count, cycle_presets=False):
    rng = np.random.default_rng(seed)
    for i in range(count):
        attrs = {}
        for key in SCALARS:
            attrs[key] = float(rng.uniform(0.0, 1.0))
        attrs.update({
            "_beat_age": float(rng.uniform(0.0, 3.0)),
            "_beat_pulse": float(rng.uniform(0.0, 1.2)),
            "_zoom": float(rng.uniform(0.0, 1.5)),
            "_kick": float(rng.uniform(0.0, 1.2)),
            "_flow": float(rng.uniform(0.0, 1.2)),
            "_high": float(rng.uniform(0.0, 1.2)),
            "_air_slow": float(rng.uniform(0.0, 1.2)),
            "_pluck_s": float(rng.uniform(0.0, 1.2)),
        })
        preset = int(i % 3) if cycle_presets else 0
        yield {
            "attrs": attrs,
            "t": float(rng.uniform(0.0, 40.0)),
            "ang": float(rng.uniform(0.0, 6.0)),
            "preset": preset,
            "prev": int((i - 1) % 3) if cycle_presets and i else preset,
            "have_prev": i > 0,
            "bands": rng.uniform(0.0, 1.0, 64).astype(np.float32),
            "gains": {k: float(rng.uniform(0.5, 1.5))
                      for k in ("kick", "bass", "vocal", "high",
                                "pluck", "width", "centroid")},
        }


def check(only=None, frames=80, cycle_presets=False, seed=991):
    os.environ["MUSICVIZ_NO_NATIVE"] = "1"
    reference = gl_viz.GLViz()
    os.environ.pop("MUSICVIZ_NO_NATIVE", None)
    candidate = gl_viz.GLViz()
    if only:
        os.environ["MUSICVIZ_LAYER"] = only
    else:
        os.environ.pop("MUSICVIZ_LAYER", None)
    max_buf = 0.0
    max_lines = 0.0
    for state in make_states(seed, frames, cycle_presets):
        apply_state(reference, state)
        apply_state(candidate, state)
        b0, l0, _, _ = reference._build(1280, 720, 1.0)
        b1, l1, _, _ = candidate._build(1280, 720, 1.0)
        max_buf = max(max_buf, float(np.max(np.abs(b0 - b1))))
        max_lines = max(max_lines, float(np.max(np.abs(l0 - l1))))
    os.environ.pop("MUSICVIZ_LAYER", None)
    assert max_buf < 5e-4, (only, "buffer diff", max_buf)
    assert max_lines < 5e-4, (only, "trail diff", max_lines)
    return max_buf, max_lines


def bench(viz, frames=300):
    rng = np.random.default_rng(7)
    attrs = {k: float(rng.uniform(0.2, 0.9)) for k in SCALARS}
    for k, value in attrs.items():
        setattr(viz, k, value)
    viz._preset = 0
    viz._preset_prev = 0
    viz._have_prev = False
    viz._bands_smooth = rng.uniform(0.1, 0.9, 64).astype(np.float32)
    viz._gains = {k: 1.0 for k in
                  ("kick", "bass", "vocal", "high", "pluck", "width", "centroid")}
    samples = []
    for i in range(frames):
        viz._t = 1.3 + i / 60.0
        viz._ang = 0.7 + i / 60.0 * 0.2
        t0 = time.perf_counter()
        viz._build(1280, 720, 1.0)
        samples.append((time.perf_counter() - t0) * 1000.0)
    return statistics.median(samples[20:])


if __name__ == "__main__":
    worst = (0.0, 0.0)
    layers = (None, "galaxy", "stars", "arms", "sparks", "core",
              "nucleus", "flare")
    for i, layer in enumerate(layers):
        result = check(layer, seed=991 + i)
        worst = (max(worst[0], result[0]), max(worst[1], result[1]))
    check(None, frames=90, cycle_presets=True)
    print("equivalence OK: max vertex diff %.2e, max trail diff %.2e" % worst)
    py_ms = bench(py_viz)
    native_ms = bench(native_viz)
    print("build median: python %.2f ms, native %.2f ms, speedup %.1fx" %
          (py_ms, native_ms, py_ms / native_ms))
