"""Offline tests for the read-only NetEase engine-clock fallback."""
import struct
import time
import unittest
from unittest import mock

import player_local
import smtc_state


def signature_blob(disp=0x1234, duplicate=False, corrupt=False):
    pattern = player_local._NCM_AOB
    mask = player_local._NCM_AOB_MASK
    start = 0x40
    blob = bytearray(b"\xAA" * 0x300)
    for j, flag in enumerate(mask):
        if flag == "x":
            blob[start + j] = pattern[j]
        else:
            blob[start + j] = 0x5A
    blob[start + 20:start + 24] = struct.pack("<i", disp)
    blob[start + 28:start + 32] = struct.pack("<i", 0x2222)
    if corrupt:
        blob[start + 8] ^= 0xFF  # break one fixed byte of the signature
    if duplicate:
        start2 = 0x200
        for j, flag in enumerate(mask):
            if flag == "x":
                blob[start2 + j] = pattern[j]
            else:
                blob[start2 + j] = 0x5A
        blob[start2 + 20:start2 + 24] = struct.pack("<i", disp)
    return bytes(blob)


class NetEaseMemoryTests(unittest.TestCase):
    def test_signature_scan_requires_one_exact_match(self):
        blob = signature_blob()
        self.assertEqual(player_local._scan_netease_signature(blob), 0x40)
        self.assertIsNone(
            player_local._scan_netease_signature(
                signature_blob(duplicate=True)))
        self.assertIsNone(
            player_local._scan_netease_signature(
                signature_blob(corrupt=True)))

    def test_rip_relative_target_resolution(self):
        blob = signature_blob(disp=0x1234)
        base = 0x10000000
        target = player_local._resolve_netease_target(base, blob, 0x40)
        self.assertEqual(target, base + 0x40 + 16 + 8 + 0x1234)

    def test_plausible_positions(self):
        for value in (0.0, 52.38, 3600.0, 23 * 3600.0):
            self.assertTrue(player_local._valid_netease_position(value))
        for value in (-1.0, float("nan"), float("inf"), 10 ** 9):
            self.assertFalse(player_local._valid_netease_position(value))


class EnrichLocalTests(unittest.TestCase):
    def setUp(self):
        self._old_key = smtc_state._local_key
        self._old_at = smtc_state._local_key_at

    def tearDown(self):
        smtc_state._local_key = self._old_key
        smtc_state._local_key_at = self._old_at

    def _state(self, source):
        return {
            "title": "Song", "artist": "Artist", "key": "Song|Artist",
            "app": "cloudmusic.exe", "playing": source == "smtc",
            "pos": 0.0, "pos_age": 0.0, "sampled_at": time.monotonic(),
            "duration": 180.0 if source == "smtc" else 0.0,
            "timeline_ok": False, "source": source, "seek_seq": 0,
        }

    def _call(self, state, now, data):
        smtc_state._local_key = state["key"]
        smtc_state._local_key_at = now - 1.0  # settled
        with mock.patch.object(player_local, "get_netease_position",
                               return_value=data):
            return smtc_state._enrich_local(state)

    def test_window_fallback_gets_position_and_inferred_playing(self):
        now = time.monotonic()
        data = {"pos": 52.38, "playing": True, "seek_seq": 3,
                "ts": now - 0.05}
        state = self._call(self._state("window"), now, data)
        self.assertTrue(state["timeline_ok"])
        self.assertEqual(state["source"], "local")
        self.assertTrue(state["playing"])
        self.assertEqual(state["pos"], 52.38)
        self.assertEqual(state["seek_seq"], 3)
        self.assertAlmostEqual(state["sampled_at"], now - 0.05, places=6)

    def test_minimal_smtc_session_keeps_its_play_state(self):
        now = time.monotonic()
        data = {"pos": 52.38, "playing": False, "seek_seq": 0,
                "ts": now - 0.05}
        state = self._call(self._state("smtc"), now, data)
        self.assertTrue(state["timeline_ok"])
        self.assertEqual(state["source"], "smtc")
        self.assertEqual(state["playing"], True)
        self.assertEqual(state["pos"], 52.38)
        self.assertEqual(state["duration"], 180.0)

    def test_missing_local_sample_leaves_state_untouched(self):
        now = time.monotonic()
        state = self._call(self._state("window"), now, None)
        self.assertFalse(state["timeline_ok"])
        self.assertEqual(state["pos"], 0.0)


if __name__ == "__main__":
    unittest.main()
