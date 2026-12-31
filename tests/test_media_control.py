"""Media-key target selection (pure helpers; no real player needed)."""
import unittest

import smtc_state


class SessionMatchTests(unittest.TestCase):
    def metas(self):
        return [
            {"session": "qq", "app": "QQMusic.exe", "key": "A|B", "playing": True},
            {"session": "ne", "app": "cloudmusic.exe", "key": "C|D", "playing": False},
            {"session": "ne2", "app": "cloudmusic.exe", "key": "A|B", "playing": False},
        ]

    def test_empty_match_is_none(self):
        self.assertIsNone(smtc_state._best_session(self.metas(), "", ""))
        self.assertIsNone(smtc_state._best_session(self.metas(), "other.exe", "X|Y"))

    def test_key_match_beats_app_only(self):
        # QQ has both app and key (6 points); the cloudmusic entry with only
        # the same key has 4.  A player must never be picked by a bare title
        # match when the app also identifies a session.
        chosen = smtc_state._best_session(self.metas(), "QQMusic.exe", "A|B")
        self.assertEqual(chosen["session"], "qq")

    def test_same_title_prefers_matching_app(self):
        # "A|B" exists in QQ and cloudmusic; asking for cloudmusic must pick
        # the cloudmusic session, not whichever session happens to be first.
        chosen = smtc_state._best_session(self.metas(), "cloudmusic.exe", "A|B")
        self.assertEqual(chosen["session"], "ne2")

    def test_app_only_fallback(self):
        chosen = smtc_state._best_session(self.metas(), "cloudmusic.exe", "")
        self.assertEqual(chosen["session"], "ne")

    def test_invalid_action_does_not_touch_any_player(self):
        self.assertFalse(smtc_state.control("stop"))
        self.assertFalse(smtc_state.control(""))
        self.assertEqual(smtc_state._MEDIA_KEYS["toggle"], 0xB3)
        self.assertEqual(smtc_state._MEDIA_KEYS["next"], 0xB0)
        self.assertEqual(smtc_state._MEDIA_KEYS["prev"], 0xB1)


if __name__ == "__main__":
    unittest.main()
