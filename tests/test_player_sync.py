"""Multi-player clock fallback and active-player selection tests."""
import time
import unittest
from unittest import mock

import player_local
import smtc_state


class ClockLabelTests(unittest.TestCase):
    def test_parse_qq_time_labels(self):
        self.assertEqual(player_local._parse_clock_label("01:09"), 69.0)
        self.assertEqual(player_local._parse_clock_label("1:02:03"), 3723.0)
        self.assertEqual(player_local._parse_clock_label("00:00"), 0.0)
        for bad in ("", "0:0", "--:--", "1:2:3:4", "00:61:xx", "abc"):
            self.assertIsNone(player_local._parse_clock_label(bad))

    def test_label_tracker_detects_playing_pause_and_seek(self):
        tracker = player_local._LabelTracker()
        self.assertFalse(tracker.update(10.0, 269.0, 0.0)[0])
        self.assertFalse(tracker.update(11.0, 269.0, 1.0)[0])
        self.assertTrue(tracker.update(12.0, 269.0, 2.0)[0])
        self.assertTrue(tracker.update(12.0, 269.0, 3.0)[0])
        # A seek while playing keeps playing and bumps the sequence.
        playing, seq = tracker.update(60.0, 269.0, 3.5)
        self.assertTrue(playing)
        self.assertEqual(seq, 1)
        self.assertTrue(tracker.update(60.0, 269.0, 4.5)[0])
        self.assertFalse(tracker.update(60.0, 269.0, 5.8)[0])
        # A seek while paused must not look like playback.
        paused = player_local._LabelTracker()
        paused.update(60.0, 269.0, 0.0)
        playing, seq = paused.update(90.0, 269.0, 0.3)
        self.assertFalse(playing)
        self.assertEqual(seq, 1)


class EnrichLocalTests(unittest.TestCase):
    def setUp(self):
        self._old_key = smtc_state._local_key
        self._old_at = smtc_state._local_key_at

    def tearDown(self):
        smtc_state._local_key = self._old_key
        smtc_state._local_key_at = self._old_at

    def _state(self, app, source):
        return {
            "title": "Song", "artist": "Artist", "key": "Song|Artist",
            "app": app, "playing": source == "smtc",
            "pos": 0.0, "pos_age": 0.0, "sampled_at": time.monotonic(),
            "duration": 0.0, "timeline_ok": False, "source": source,
            "seek_seq": 0,
        }

    def _call(self, state, now, getter, data):
        smtc_state._local_key = state["key"]
        smtc_state._local_key_at = now - 1.0
        with mock.patch.object(player_local, getter, return_value=data):
            return smtc_state._enrich_local(state)

    def test_kugou_uia_preferred_even_when_smtc_timeline_is_usable(self):
        now = time.monotonic()
        state = self._state("kugou.exe", "smtc")
        state.update(pos=1.0, duration=220.0, timeline_ok=True,
                     playing=True)
        out = self._call(state, now, "get_kugou_progress", {
            "pos": 131.99, "duration": 220.23, "playing": False,
            "seek_seq": 4, "ts": now,
        })
        self.assertEqual(out["pos"], 131.99)
        self.assertEqual(out["duration"], 220.23)
        self.assertTrue(out["timeline_ok"])
        self.assertEqual(out["source"], "smtc")
        self.assertTrue(out["playing"])
        self.assertEqual(out["seek_seq"], 4)

    def test_qq_window_labels_fill_a_missing_smtc_timeline(self):
        now = time.monotonic()
        state = self._state("QQMusic.exe", "smtc")
        state["playing"] = True
        out = self._call(state, now, "get_qq_progress", {
            "pos": 69.0, "duration": 269.0, "playing": False,
            "seek_seq": 2, "ts": now,
        })
        self.assertTrue(out["timeline_ok"])
        self.assertEqual(out["pos"], 69.0)
        self.assertEqual(out["duration"], 269.0)
        self.assertEqual(out["source"], "smtc")
        self.assertTrue(out["playing"])
        self.assertEqual(out["seek_seq"], 2)

    def test_qq_window_source_only_upgrades_when_playing(self):
        now = time.monotonic()
        state = self._state("QQMusic.exe", "window")
        out = self._call(state, now, "get_qq_progress", {
            "pos": 69.0, "duration": 269.0, "playing": False,
            "seek_seq": 0, "ts": now,
        })
        self.assertFalse(out["timeline_ok"])
        self.assertEqual(out["source"], "window")
        state = self._state("QQMusic.exe", "window")
        out = self._call(state, now, "get_qq_progress", {
            "pos": 69.0, "duration": 269.0, "playing": True,
            "seek_seq": 0, "ts": now,
        })
        self.assertTrue(out["timeline_ok"])
        self.assertEqual(out["source"], "local")
        self.assertTrue(out["playing"])


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self._old_state = dict(smtc_state._state)

    def tearDown(self):
        with smtc_state._lock:
            smtc_state._state.clear()
            smtc_state._state.update(self._old_state)

    @staticmethod
    def _qq(playing=False):
        return {
            "title": "Song", "artist": "Artist", "key": "Song|Artist",
            "app": "QQMusic.exe", "playing": playing, "pos": 0.0,
            "pos_age": 0.0, "sampled_at": time.monotonic(), "duration": 0.0,
            "timeline_ok": playing, "source": "smtc", "seek_seq": 0,
        }

    @staticmethod
    def _window(app):
        return {
            "title": "Song", "artist": "Artist", "key": "Song|Artist",
            "app": app, "playing": False, "pos": 0.0, "pos_age": 0.0,
            "sampled_at": time.monotonic(), "duration": 0.0,
            "timeline_ok": False, "source": "window", "seek_seq": 0,
        }

    def _select(self, best, local, windows):
        def fake_run(coro):
            coro.close()
            return best

        with mock.patch("asyncio.run", side_effect=fake_run), \
                mock.patch.object(smtc_state, "_playing_local_provider",
                                  return_value=local), \
                mock.patch.object(smtc_state, "_poll_windows_all",
                                  return_value=windows), \
                mock.patch.object(smtc_state, "_enrich_local",
                                  side_effect=lambda s: s):
            return smtc_state._poll_once_unlocked(False)

    def test_paused_smtc_does_not_hide_a_playing_local_player(self):
        windows = [self._window("QQMusic.exe"), self._window("KwMusic.exe")]
        out = self._select(self._qq(False), "kuwo", windows)
        self.assertEqual(out["app"], "KwMusic.exe")

    def test_playing_smtc_session_outranks_a_playing_local_player(self):
        windows = [self._window("QQMusic.exe"), self._window("KwMusic.exe")]
        out = self._select(self._qq(True), "kuwo", windows)
        self.assertEqual(out["app"], "QQMusic.exe")

    def test_paused_smtc_is_kept_when_no_local_player_is_playing(self):
        out = self._select(self._qq(False), "", [self._window("QQMusic.exe")])
        self.assertEqual(out["app"], "QQMusic.exe")
        self.assertEqual(out["source"], "smtc")

    def test_hidden_local_player_reuses_cached_metadata(self):
        with smtc_state._lock:
            smtc_state._state.update({
                "title": "Kuwo Song", "artist": "Kuwo Artist",
                "key": "Kuwo Song|Kuwo Artist", "app": "KwMusic.exe",
                "source": "local", "playing": True, "pos": 12.0,
            })
        out = self._select(self._qq(False), "kuwo", [])
        self.assertEqual(out["app"], "KwMusic.exe")
        self.assertEqual(out["title"], "Kuwo Song")
        self.assertEqual(out["source"], "local")
        self.assertEqual(out["pos"], 0.0)  # local enrich fills the live value


if __name__ == "__main__":
    unittest.main()
