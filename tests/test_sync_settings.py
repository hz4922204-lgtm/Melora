"""Tests for global output-latency compensation and per-song tap anchoring."""
import json
import os
import tempfile
import types
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import main
from main import VizWindow, _clamp_output_latency_ms


def display_state(pos=0.0, offset=0.0, latency_ms=0.0):
    state = types.SimpleNamespace()
    state._pos_sec = pos
    state._lyric_offset = offset
    state._output_latency_ms = latency_ms
    return state


class LatencyCompensationTests(unittest.TestCase):
    def test_clamp_rejects_bad_values_and_bounds(self):
        self.assertEqual(_clamp_output_latency_ms(None), 0.0)
        self.assertEqual(_clamp_output_latency_ms("not a number"), 0.0)
        self.assertEqual(_clamp_output_latency_ms(float("nan")), 0.0)
        self.assertEqual(_clamp_output_latency_ms(float("inf")), 0.0)
        self.assertEqual(_clamp_output_latency_ms(2500), 1000.0)
        self.assertEqual(_clamp_output_latency_ms(-2500), -1000.0)
        self.assertAlmostEqual(_clamp_output_latency_ms(180), 180.0)

    def test_positive_latency_delays_the_displayed_lyric_position(self):
        state = display_state(pos=30.0, offset=0.0, latency_ms=0.0)
        self.assertAlmostEqual(VizWindow._lyric_display_pos(state), 30.0)
        state._output_latency_ms = 250.0
        self.assertAlmostEqual(VizWindow._lyric_display_pos(state), 29.75)
        state._output_latency_ms = -120.0
        self.assertAlmostEqual(VizWindow._lyric_display_pos(state), 30.12)

    def test_per_song_offset_and_global_latency_stack(self):
        state = display_state(pos=30.0, offset=0.3, latency_ms=120.0)
        self.assertAlmostEqual(VizWindow._lyric_display_pos(state), 30.18)

    def test_apply_latency_clamps_resets_lyric_index_and_saves(self):
        saved = []
        hints = []
        state = types.SimpleNamespace(
            _output_latency_ms=0.0,
            _lyric_idx=4,
            _save_config=lambda: saved.append(1),
            _set_temp_hint=lambda *a, **k: hints.append(a),
        )
        VizWindow._apply_output_latency(state, 2500)
        self.assertEqual(state._output_latency_ms, 1000.0)
        self.assertEqual(state._lyric_idx, -2)
        self.assertEqual(len(saved), 1)
        self.assertEqual(len(hints), 1)
        VizWindow._apply_output_latency(state, "bad")
        self.assertEqual(state._output_latency_ms, 0.0)
        self.assertEqual(len(saved), 2)

    def test_save_config_persists_latency(self):
        with tempfile.TemporaryDirectory() as td:
            state = types.SimpleNamespace(
                _config_path=os.path.join(td, "viz_config.json"),
                _layer_gains=dict(main._DEFAULT_GAINS),
                _audio_device_pref="",
                _low_power=False,
                _output_latency_ms=180.0,
                _lyric_sources=["netease"],
            )
            VizWindow._save_config(state)
            with open(state._config_path, encoding="utf-8") as f:
                data = json.load(f)
            self.assertEqual(data["output_latency_ms"], 180.0)
            self.assertEqual(data["lyric_sources"], ["netease"])


class TapSyncTests(unittest.TestCase):
    def fake(self, pos, offset=0.0, latency_ms=0.0):
        state = display_state(pos=pos, offset=offset, latency_ms=latency_ms)
        state._lyrics = [(10.0, "line one"), (20.0, "line two")]
        state._lyric_idx = 0
        state._clock_anchored = False
        state._save_offset = lambda: None
        state.bar = None
        return state

    def test_tap_sets_current_line_to_now_with_global_latency(self):
        state = self.fake(pos=10.8, offset=0.4, latency_ms=200.0)
        VizWindow._tap_sync(state)
        self.assertAlmostEqual(state._lyric_offset, -0.6)
        self.assertAlmostEqual(VizWindow._lyric_display_pos(state), 10.0)
        self.assertEqual(state._lyric_idx, -2)
        self.assertTrue(state._clock_anchored)

    def test_repeated_taps_in_one_line_do_not_drift_ahead(self):
        state = self.fake(pos=10.5, latency_ms=150.0)
        VizWindow._tap_sync(state)
        self.assertAlmostEqual(VizWindow._lyric_display_pos(state), 10.0)
        state._lyric_idx = 0
        state._pos_sec = 11.1
        VizWindow._tap_sync(state)
        self.assertAlmostEqual(VizWindow._lyric_display_pos(state), 10.0)
        state._lyric_idx = 0
        state._pos_sec = 11.9
        VizWindow._tap_sync(state)
        self.assertAlmostEqual(VizWindow._lyric_display_pos(state), 10.0)

    def test_tap_moves_to_the_next_line_after_it_starts(self):
        state = self.fake(pos=20.4, latency_ms=120.0)
        state._lyric_idx = 1
        VizWindow._tap_sync(state)
        self.assertAlmostEqual(VizWindow._lyric_display_pos(state), 20.0)


if __name__ == "__main__":
    unittest.main()
