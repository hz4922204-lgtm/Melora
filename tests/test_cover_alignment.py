"""Covers must come from the active player's own catalogue.

NetEase, QQ Music and KuGou can expose different artwork for the same
recording.  A parallel race used to show whichever server answered first
(e.g. a dark QQ/KuGou cover while NetEase displayed a white-haired
illustration).  These tests pin the provider selection, per-catalogue cache
isolation and the rule that the player's title/artist labels are not
overwritten by lyric-provider metadata.
"""
import os
import tempfile
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import main
import netease


class CoverSourceTests(unittest.TestCase):
    def test_app_to_catalogue_mapping(self):
        cases = {
            "cloudmusic.exe": "netease",
            "cloudmusic": "netease",
            "NetEase.exe": "netease",
            "QQMusic.exe": "qq",
            "qqmusic": "qq",
            "KuGou.exe": "kugou",
            "kugou": "kugou",
            "KwMusic.exe": "kuwo",
            "kuwo": "kuwo",
            "Spotify.exe": "",
            "iTunes.exe": "",
            "Amazon Music.exe": "",
            "": "",
            None: "",
        }
        for app, expected in cases.items():
            self.assertEqual(netease.cover_source_for_app(app), expected,
                             app)


class CoverCacheTests(unittest.TestCase):
    NETEASE_BYTES = b"\xff\xd8\xff" + b"n" * 600
    QQ_BYTES = b"\xff\xd8\xff" + b"q" * 600
    KUGOU_BYTES = b"\xff\xd8\xff" + b"k" * 600

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._orig = (netease.CACHE_DIR, netease.COVER_DIR)
        netease.CACHE_DIR = self.tmp.name
        netease.COVER_DIR = os.path.join(self.tmp.name, "covers")
        os.makedirs(netease.COVER_DIR, exist_ok=True)
        self._clear_caches()

    def tearDown(self):
        self._clear_caches()
        netease.CACHE_DIR, netease.COVER_DIR = self._orig
        self.tmp.cleanup()

    @staticmethod
    def _clear_caches():
        for cache in (netease._entries, netease._mem_search,
                      netease._mem_lyrics, netease._mem_cover,
                      netease._candidate, netease._negative_until,
                      netease._qq_mem, netease._kugou_mem,
                      netease._kuwo_mem):
            cache.clear()

    @staticmethod
    def _patched_providers(netease_calls, qq_calls, kugou_calls):
        def find(title, artist, duration=None):
            netease_calls.append((title, artist, duration))
            return (12345, "http://example.invalid/cover.jpg")

        def qq(title, artist, duration=None):
            qq_calls.append((title, artist, duration))
            return CoverCacheTests.QQ_BYTES

        def kugou(title, artist, duration=None):
            kugou_calls.append((title, artist, duration))
            return CoverCacheTests.KUGOU_BYTES

        return [
            mock.patch.object(netease, "_find_song", side_effect=find),
            mock.patch.object(netease, "_netease_pic",
                              return_value=CoverCacheTests.NETEASE_BYTES),
            mock.patch.object(netease, "_qq_cover", side_effect=qq),
            mock.patch.object(netease, "_kugou_cover", side_effect=kugou),
            mock.patch.object(netease, "_kuwo_cover", return_value=None),
            mock.patch.object(netease, "_itunes_cover", return_value=None),
            mock.patch.object(netease, "_deezer_cover", return_value=None),
        ]

    def test_only_the_active_players_catalogue_is_queried(self):
        calls = []
        patches = self._patched_providers(calls, calls, calls)
        with patches[0], patches[1], patches[2], patches[3], patches[4], \
                patches[5], patches[6]:
            got = netease.get_cover_bytes(
                "Splendid Radiance", "Jasr / Mking", 111.0,
                preferred_source="netease")
            self.assertEqual(got, self.NETEASE_BYTES)
            # Only NetEase's search was touched; QQ/KuGou were not raced.
            self.assertEqual(len(calls), 1)
            got = netease.get_cover_bytes(
                "Splendid Radiance", "Jasr / Mking", 111.0,
                preferred_source="qq")
            self.assertEqual(got, self.QQ_BYTES)
            self.assertEqual(len(calls), 2)
            got = netease.get_cover_bytes(
                "Splendid Radiance", "Jasr / Mking", 111.0,
                preferred_source="kugou")
            self.assertEqual(got, self.KUGOU_BYTES)
            self.assertEqual(len(calls), 3)

    def test_covers_are_cached_per_catalogue(self):
        calls = []
        patches = self._patched_providers(calls, calls, calls)
        with patches[0], patches[1], patches[2], patches[3], patches[4], \
                patches[5], patches[6]:
            first = netease.get_cover_bytes(
                "Splendid Radiance", "Jasr / Mking", 111.0,
                preferred_source="netease")
            second = netease.get_cover_bytes(
                "Splendid Radiance", "Jasr / Mking", 111.0,
                preferred_source="qq")
            self.assertNotEqual(first, second)
            # Cached reads hit the right catalogue and make no new request.
            again_net = netease.get_cover_bytes(
                "Splendid Radiance", "Jasr / Mking", 111.0,
                preferred_source="netease")
            again_qq = netease.get_cover_bytes(
                "Splendid Radiance", "Jasr / Mking", 111.0,
                preferred_source="qq")
            self.assertEqual(again_net, self.NETEASE_BYTES)
            self.assertEqual(again_qq, self.QQ_BYTES)
            self.assertEqual(len(calls), 2)

    def test_cached_song_returns_only_the_requested_catalogue(self):
        calls = []
        patches = self._patched_providers(calls, calls, calls)
        with patches[0], patches[1], patches[2], patches[3], patches[4], \
                patches[5], patches[6]:
            netease.get_cover_bytes(
                "Splendid Radiance", "Jasr / Mking", 111.0,
                preferred_source="netease")
            netease.get_cover_bytes(
                "Splendid Radiance", "Jasr / Mking", 111.0,
                preferred_source="qq")

        self._clear_caches()        # force reads from disk, not memory
        net = netease.get_cached_song(
            "Splendid Radiance", "Jasr / Mking", 111.0,
            preferred_source="netease")
        qq = netease.get_cached_song(
            "Splendid Radiance", "Jasr / Mking", 111.0,
            preferred_source="qq")
        other = netease.get_cached_song(
            "Splendid Radiance", "Jasr / Mking", 111.0,
            preferred_source="kugou")
        none = netease.get_cached_song(
            "Splendid Radiance", "Jasr / Mking", 111.0,
            preferred_source=None)
        self.assertEqual(net["cover"], self.NETEASE_BYTES)
        self.assertEqual(qq["cover"], self.QQ_BYTES)
        self.assertIsNone(other["cover"])
        self.assertIsNone(none["cover"])

    def test_no_catalogue_means_no_guessed_cover(self):
        calls = []
        patches = self._patched_providers(calls, calls, calls)
        with patches[0], patches[1], patches[2], patches[3], patches[4], \
                patches[5], patches[6]:
            self.assertIsNone(netease.get_cover_bytes(
                "Splendid Radiance", "Jasr / Mking", 111.0,
                preferred_source=None))
            self.assertIsNone(netease.get_cover_bytes(
                "Splendid Radiance", "Jasr / Mking", 111.0,
                preferred_source=""))
            self.assertEqual(calls, [])

    def test_forget_song_removes_every_catalogue_cover(self):
        calls = []
        patches = self._patched_providers(calls, calls, calls)
        with patches[0], patches[1], patches[2], patches[3], patches[4], \
                patches[5], patches[6]:
            netease.get_cover_bytes(
                "Splendid Radiance", "Jasr / Mking", 111.0,
                preferred_source="netease")
            netease.get_cover_bytes(
                "Splendid Radiance", "Jasr / Mking", 111.0,
                preferred_source="qq")
        covers = [os.path.join(netease.COVER_DIR, name)
                  for name in os.listdir(netease.COVER_DIR)]
        self.assertEqual(len(covers), 2)
        netease.forget_song("Splendid Radiance", "Jasr / Mking", 111.0)
        self.assertEqual(os.listdir(netease.COVER_DIR), [])
        self.assertIsNone(netease.get_cached_song(
            "Splendid Radiance", "Jasr / Mking", 111.0,
            preferred_source="netease")["cover"])

    def test_stale_source_result_is_rejected(self):
        state = types.SimpleNamespace(
            _lyric_key="Splendid Radiance|Jasr / Mking",
            _cover_source="netease",
            _smtc_art_key="",
            _cover_key="",
            _title="Splendid Radiance",
            _artist="Jasr / Mking",
            applied=[],
            fallbacks=[],
        )
        state._apply_cover_bytes = lambda data: (
            state.applied.append(bytes(data)) or True)
        state._apply_fallback_cover = lambda *a, **k: state.fallbacks.append(a)
        main.VizWindow._on_fetch_cover(
            state, "Splendid Radiance|Jasr / Mking", b"qq-dark", "qq")
        self.assertEqual(state.applied, [])
        main.VizWindow._on_fetch_cover(
            state, "Splendid Radiance|Jasr / Mking", b"netease-light",
            "netease")
        self.assertEqual(state.applied, [b"netease-light"])
        self.assertEqual(state._cover_key, "Splendid Radiance|Jasr / Mking")


class LabelAlignmentTests(unittest.TestCase):
    def test_provider_resolution_does_not_overwrite_player_artist(self):
        state = types.SimpleNamespace(
            _title="Splendid Radiance",
            _artist="Jasr / Mking",
            labels=[],
        )
        state._set_media_labels = lambda t, a: state.labels.append((t, a))
        main.VizWindow._adopt_resolved_labels(
            state, ("Splendid Radiance", "Jasr"))
        self.assertEqual(state._title, "Splendid Radiance")
        self.assertEqual(state._artist, "Jasr / Mking")
        self.assertEqual(state.labels, [])

    def test_provider_resolution_fills_only_missing_artist(self):
        state = types.SimpleNamespace(
            _title="Splendid Radiance",
            _artist="",
            labels=[],
        )
        state._set_media_labels = lambda t, a: state.labels.append((t, a))
        main.VizWindow._adopt_resolved_labels(
            state, ("Splendid Radiance", "Jasr / Mking"))
        self.assertEqual(state.labels,
                         [("Splendid Radiance", "Jasr / Mking")])


if __name__ == "__main__":
    unittest.main()
