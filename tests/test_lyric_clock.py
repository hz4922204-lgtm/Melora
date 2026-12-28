"""Deterministic tests for the lyric clock's anchoring and phase rules."""
import os
import types
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from main import VizWindow


def clock_state():
    state = types.SimpleNamespace()
    state._media_key = "song|artist"
    state._media_playing = False
    state._sound_hold_until = 0.0
    state._clock_running = False
    state._clock_at = None
    state._clock_base = 0.0
    state._pos_sec = 0.0
    state._clock_anchored = False
    state._jump_streak = 0
    state._jump_dir = 0.0
    state._seek_seq = 0
    state._was_playing = False
    return state


def snapshot(now, pos, *, playing=True, source="local",
             timeline_ok=True, seek_seq=0, sampled_at=None, pos_age=0.0):
    return {
        "playing": playing, "pos": pos, "pos_age": pos_age,
        "sampled_at": now if sampled_at is None else sampled_at,
        "source": source, "timeline_ok": timeline_ok, "seek_seq": seek_seq,
    }


class LyricClockTests(unittest.TestCase):
    def step(self, clock, st, now, dt=1.0 / 60.0):
        return VizWindow._advance_lyric_clock(clock, st, now, dt, False)

    def test_slow_player_poll_extrapolates_the_full_sample_age(self):
        clock = clock_state()
        now = 100.0
        # The sample is 1.8 s old but still inside the 2 s freshness window.
        st = snapshot(now, 30.0, pos_age=0.25, sampled_at=now - 1.8)
        self.step(clock, st, now)
        self.assertAlmostEqual(clock._pos_sec, 30.0 + 0.25 + 1.8, places=6)
        self.assertTrue(clock._clock_anchored)

    def test_late_lyrics_reanchor_the_clock_on_the_next_tick(self):
        clock = clock_state()
        now = 100.0
        clock._media_playing = True
        clock._was_playing = True
        clock._clock_running = True
        clock._clock_at = now
        clock._clock_base = 12.0
        clock._pos_sec = 12.0
        clock._clock_anchored = True
        clock._lyric_key = "song|artist"
        clock._lyrics = [(0.0, "old")]
        clock._lyric_times = [0.0]
        clock._lyric_words = [None]
        clock._lyric_idx = 0
        # Simulate a lyric API response that arrived several seconds late.
        VizWindow._install_lyrics(
            clock, "song|artist", [(1.0, "one"), (5.0, "two")])
        self.assertFalse(clock._clock_anchored)
        self.step(clock, snapshot(now, 20.0), now)
        self.assertAlmostEqual(clock._pos_sec, 20.0, places=6)
        self.assertTrue(clock._clock_anchored)

    def test_subsecond_phase_error_converges_faster_than_one_second(self):
        clock = clock_state()
        clock._media_playing = True
        clock._was_playing = True
        clock._clock_running = True
        clock._clock_at = 100.0
        clock._clock_base = 10.0
        clock._pos_sec = 10.0
        clock._clock_anchored = True
        truth0 = 10.5
        dt = 1.0 / 60.0
        for i in range(61):
            now = 100.0 + i * dt
            truth = truth0 + (now - 100.0)
            self.step(clock, snapshot(now, truth), now, dt)
        error = (truth0 + 1.0) - clock._pos_sec
        self.assertLess(abs(error), 0.06)

    def test_pause_pins_the_position_and_resume_reanchors(self):
        clock = clock_state()
        clock._media_playing = True
        clock._was_playing = True
        clock._clock_running = True
        clock._clock_at = 100.0
        clock._clock_base = 10.0
        clock._pos_sec = 10.0
        clock._clock_anchored = True
        now = 100.6
        playing = self.step(
            clock, snapshot(now, 10.6, playing=False), now)
        self.assertFalse(playing)
        self.assertFalse(clock._clock_running)
        self.assertAlmostEqual(clock._pos_sec, 10.6, places=6)
        # A later fresh sample after resume must snap to the new position.
        now = 101.0
        playing = self.step(
            clock, snapshot(now, 12.0, playing=True), now)
        self.assertTrue(playing)
        self.assertTrue(clock._clock_running)
        self.assertAlmostEqual(clock._pos_sec, 12.0, places=6)

    def test_explicit_seek_sequence_reanchors_immediately(self):
        clock = clock_state()
        clock._media_playing = True
        clock._was_playing = True
        clock._clock_running = True
        clock._clock_at = 100.0
        clock._clock_base = 10.0
        clock._pos_sec = 10.0
        clock._clock_anchored = True
        now = 100.0
        self.step(clock, snapshot(now, 90.0, seek_seq=1), now)
        self.assertAlmostEqual(clock._pos_sec, 90.0, places=6)
        self.assertEqual(clock._seek_seq, 1)


if __name__ == "__main__":
    unittest.main()
