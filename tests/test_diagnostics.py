"""Diagnostics payload sanitising, summary text and atomic export."""
import json
import os
import tempfile
import unittest

import diagnostics
import i18n


def _payload():
    return diagnostics.collect_diagnostics(
        "1.1.1", r"C:\Melora",
        smtc={
            "title": "DAY BY DAY", "artist": "T-ara",
            "app": "cloudmusic.exe", "source": "local",
            "playing": True, "pos": 63.4, "art": b"\x89PNG" * 50,
            "token": "must-not-appear",
        },
        local={
            "netease": {"pos": 63.4, "play": True},
            "kugou": None,
            "kuwo": {"pos": 10.2, "play": False},
        },
        ui={
            "title": "DAY BY DAY", "artist": "T-ara",
            "lyric_lines": 56, "lyric_idx": 12,
            "lyric_offset": 0.25, "playing": True,
        },
        config={
            "gains": {"kick": 1.23456, "bass": 1.0},
            "audio_device": "", "low_power": False,
            "output_latency_ms": 200, "lyric_sources": ["netease", "qq"],
            "secret_path": "C:/private", "token": "hidden",
        },
        tokens={"netease": True, "spotify": False},
        extra={"lyric_cache_files": 745},
        now=0,
    )


class SanitizeTests(unittest.TestCase):
    def test_bytes_are_summarised_and_secret_keys_dropped(self):
        out = diagnostics.sanitize({
            "title": "ok", "art": b"12345", "token": "abc",
            "nested": {"oauth_token": "zzz", "ok": 1, "cookie": "c"},
            "long": "a" * 900, "items": list(range(250)),
        })
        self.assertEqual(out["title"], "ok")
        self.assertEqual(out["art"], "<5 bytes>")
        self.assertNotIn("token", out)
        self.assertNotIn("oauth_token", out["nested"])
        self.assertNotIn("cookie", out["nested"])
        self.assertEqual(out["nested"]["ok"], 1)
        self.assertEqual(len(out["long"]), 601)
        self.assertEqual(len(out["items"]), 200)
        # It must also be JSON serialisable.
        json.dumps(out, ensure_ascii=False)

    def test_deep_structure_is_bounded(self):
        value = "leaf"
        for _ in range(12):
            value = {"next": value}
        out = diagnostics.sanitize(value)
        self.assertIsInstance(out, dict)


class ConfigTests(unittest.TestCase):
    def test_summary_keeps_safe_fields_only(self):
        out = diagnostics.summarize_config({
            "gains": {"kick": 1.23456, "bass": "bad"},
            "audio_device": "Speakers", "low_power": True,
            "output_latency_ms": 200,
            "lyric_sources": ["netease", "qq", 3],
            "token": "secret", "secret_path": "C:/private",
            "lyric_offsets": {"a": 1},
        })
        self.assertEqual(out["gains"], {"kick": 1.235})
        self.assertEqual(out["audio_device"], "Speakers")
        self.assertTrue(out["low_power"])
        self.assertEqual(out["lyric_sources"], ["netease", "qq", 3])
        self.assertNotIn("token", out)
        self.assertNotIn("secret_path", out)
        self.assertNotIn("lyric_offsets", out)


class PayloadTests(unittest.TestCase):
    def test_shape_and_no_secret_leak(self):
        payload = _payload()
        for key in ("time", "version", "platform", "base_dir", "ui", "smtc",
                    "local", "config", "tokens", "extra"):
            self.assertIn(key, payload)
        self.assertEqual(payload["version"], "1.1.1")
        self.assertEqual(payload["smtc"]["art"], "<200 bytes>")
        self.assertNotIn("token", payload["smtc"])
        self.assertNotIn("token", payload["config"])
        self.assertNotIn("secret_path", payload["config"])
        self.assertEqual(payload["tokens"],
                         {"netease": True, "spotify": False})
        text = json.dumps(payload, ensure_ascii=False)
        self.assertNotIn("must-not-appear", text)
        self.assertNotIn("hidden", text)
        self.assertNotIn("C:/private", text)

    def test_platform_info(self):
        payload = _payload()
        self.assertTrue(payload["platform"]["system"])
        self.assertTrue(payload["platform"]["python"])

    def test_summary_zh_and_en(self):
        payload = _payload()
        zh = diagnostics.format_summary(payload, lang="zh")
        self.assertIn("版本: 1.1.1", zh)
        self.assertIn("曲目: DAY BY DAY — T-ara", zh)
        self.assertIn("歌词: 56 行", zh)
        self.assertIn("本地时钟", zh)
        self.assertIn("netease=63.4s (play)", zh)
        self.assertIn("kuwo=10.2s (pause)", zh)
        self.assertIn("kugou=—", zh)
        self.assertIn("歌词缓存: 745", zh)
        self.assertIn("netease=set", zh)
        self.assertNotIn("must-not-appear", zh)
        en = diagnostics.format_summary(payload, lang="en")
        self.assertIn("Track: DAY BY DAY — T-ara", en)
        self.assertIn("Local clocks", en)
        self.assertIn("Lyrics: 56 lines", en)

    def test_summary_without_track_or_lyrics(self):
        payload = diagnostics.collect_diagnostics(
            "1.1.1", "/tmp", now=0)
        zh = diagnostics.format_summary(payload, lang="zh")
        self.assertIn("未检测到正在播放的媒体", zh)
        self.assertNotIn("歌词:", zh)
        en = diagnostics.format_summary(payload, lang="en")
        self.assertIn("no active media session", en)


class ExportTests(unittest.TestCase):
    def test_save_json_round_trip(self):
        payload = _payload()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "melora_diagnostics.json")
            saved = diagnostics.save_json(payload, path)
            self.assertEqual(saved, os.path.abspath(path))
            with open(path, encoding="utf-8") as handle:
                loaded = json.load(handle)
            self.assertEqual(loaded["version"], "1.1.1")
            self.assertEqual(loaded["tokens"]["netease"], True)
            self.assertFalse(os.path.exists(path + ".tmp"))


class LanguageRestoreTests(unittest.TestCase):
    def test_format_summary_does_not_change_global_language(self):
        old = i18n.get_language()
        try:
            i18n.set_language("zh")
            diagnostics.format_summary(_payload(), lang="en")
            self.assertEqual(i18n.get_language(), "zh")
        finally:
            i18n.set_language(old)


if __name__ == "__main__":
    unittest.main()
