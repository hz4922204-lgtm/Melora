"""Pure tests for the recorder helpers, muxing and persisted settings."""
import json
import os
import tempfile
import time
import types
import unittest
from fractions import Fraction
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import av
import numpy as np

import diagnostics
import main
import recorder


class PathAndResolutionTests(unittest.TestCase):
    def test_default_output_is_the_profile_videos_folder(self):
        with mock.patch.dict(os.environ,
                             {"USERPROFILE": r"C:\Users\Tester"}):
            self.assertEqual(recorder.videos_dir(), r"C:\Users\Tester\Videos")
            self.assertEqual(recorder.default_output_dir(),
                             r"C:\Users\Tester\Videos")

    def test_empty_output_falls_back_to_default(self):
        with mock.patch.dict(os.environ,
                             {"USERPROFILE": r"C:\Users\Tester"}):
            self.assertEqual(recorder.normalize_output_dir("   "),
                             r"C:\Users\Tester\Videos")
            self.assertEqual(recorder.normalize_output_dir('""'),
                             r"C:\Users\Tester\Videos")

    def test_output_dir_is_made_absolute_and_trimmed(self):
        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, "clips")
            self.assertEqual(
                recorder.normalize_output_dir('  "' + target + '"  '),
                os.path.abspath(target))

    def test_resolution_names(self):
        for value in ("", "source", "screen", "native", "follow", None):
            self.assertEqual(recorder.normalize_resolution(value), "source")
        self.assertEqual(recorder.normalize_resolution("1080p"), "1080")
        self.assertEqual(recorder.normalize_resolution("720"), "720")
        for bad in ("4k", "900", "bogus", "1081"):
            self.assertEqual(recorder.normalize_resolution(bad), "source")

    def test_target_size_preserves_aspect_and_never_upscales(self):
        self.assertEqual(recorder.target_size(1920, 1080, "source"),
                         (1920, 1080))
        self.assertEqual(recorder.target_size(1920, 1080, "720"),
                         (1280, 720))
        self.assertEqual(recorder.target_size(1920, 1080, "480"),
                         (852, 480))
        self.assertEqual(recorder.target_size(2560, 1440, "1080"),
                         (1920, 1080))
        # A target taller than the screen falls back to native size.
        self.assertEqual(recorder.target_size(1920, 1080, "2160"),
                         (1920, 1080))
        self.assertEqual(recorder.target_size(1366, 768, "720"),
                         (1280, 720))

    def test_effective_resolution_discards_too_tall_targets(self):
        self.assertEqual(recorder.effective_resolution("2160", 1080),
                         "source")
        self.assertEqual(recorder.effective_resolution("720", 1080), "720")
        self.assertEqual(recorder.effective_resolution("1080", 1440), "1080")
        self.assertEqual(recorder.effective_resolution("source", 1080),
                         "source")

    def test_resolution_choices_only_offer_downscales(self):
        choices = recorder.resolution_choices(1920, 1080)
        values = [value for value, _label in choices]
        self.assertEqual(values, ["source", "720", "480"])
        self.assertTrue(all(
            value == "source" or int(value) < 1080
            for value, _label in choices))
        self.assertTrue(any("1920×1080" in label for _, label in choices))
        self.assertIn("Follow window", choices[0][1])
        four_k = recorder.resolution_choices(3840, 2160)
        self.assertEqual([v for v, _l in four_k],
                         ["source", "1440", "1080", "720", "480"])

    def test_duration_format(self):
        self.assertEqual(recorder.format_duration(0), "00:00")
        self.assertEqual(recorder.format_duration(59), "00:59")
        self.assertEqual(recorder.format_duration(60), "01:00")
        self.assertEqual(recorder.format_duration(3599), "59:59")
        self.assertEqual(recorder.format_duration(3600), "1:00:00")
        self.assertEqual(recorder.format_duration(3661), "1:01:01")
        self.assertEqual(recorder.format_duration("bad"), "00:00")

    def test_frame_slots_follow_wall_clock_when_encoding_falls_behind(self):
        # PTS is derived from real elapsed time, so a late encoder skips
        # ahead instead of stretching the content into slow motion.
        self.assertEqual(recorder._frame_slot(0.0, 30), 0)
        self.assertEqual(recorder._frame_slot(1.0, 30), 30)
        self.assertEqual(recorder._frame_slot(10.0, 30), 300)
        self.assertEqual(recorder._frame_slot(1.9999, 30), 59)
        self.assertEqual(recorder._frame_slot(2.5, 30), 75)
        self.assertEqual(recorder._frame_slot(-3.0, 30), 0)

    def test_tail_padding_bridges_only_the_stop_gap_and_is_capped(self):
        self.assertEqual(recorder._tail_pad_end(-1, 300, 30), 0)
        self.assertEqual(recorder._tail_pad_end(299, 300, 30), 300)
        self.assertEqual(recorder._tail_pad_end(295, 300, 30), 300)
        # Encoder 6.7 s behind: at most 0.4 s (12 frames) of frozen padding.
        self.assertEqual(recorder._tail_pad_end(100, 300, 30), 113)

    def test_unique_output_path_avoids_collisions(self):
        with tempfile.TemporaryDirectory() as folder:
            now = 1800000000
            base = "Melora_" + time.strftime(
                "%Y-%m-%d_%H-%M-%S", time.localtime(now))
            first = os.path.join(folder, base + ".mp4")
            open(first, "wb").close()
            second = recorder.unique_output_path(folder, now=now)
            self.assertEqual(second, os.path.join(folder, base + "_2.mp4"))
            open(second, "wb").close()
            self.assertEqual(recorder.unique_output_path(folder, now=now),
                             os.path.join(folder, base + "_3.mp4"))


class MuxTests(unittest.TestCase):
    def _make_video(self, path, seconds=0.5, fps=10):
        container = av.open(path, "w", format="mp4")
        stream = container.add_stream("libx264", rate=fps)
        stream.width = 160
        stream.height = 90
        stream.pix_fmt = "yuv420p"
        stream.time_base = Fraction(1, fps)
        stream.options = {"preset": "ultrafast", "crf": "28", "g": "10",
                          "bf": "0", "tune": "zerolatency"}
        for index in range(int(seconds * fps)):
            image = np.zeros((90, 160, 3), dtype=np.uint8)
            image[:, :, index % 3] = (index * 17) % 256
            frame = av.VideoFrame.from_ndarray(
                image, format="bgr24").reformat(format="yuv420p")
            frame.pts = index
            frame.time_base = Fraction(1, fps)
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
        container.close()

    def _make_audio(self, path, seconds=0.5, rate=48000):
        container = av.open(path, "w", format="mp4")
        stream = container.add_stream("aac", rate=rate)
        stream.layout = "stereo"
        stream.bit_rate = 128000
        stream.time_base = Fraction(1, rate)
        count = int(seconds * rate)
        t = np.arange(count) / float(rate)
        tone = (0.15 * np.sin(2 * np.pi * 440 * t) * 32767).astype(np.int16)
        stereo = np.stack([tone, tone], axis=1)
        position = 0
        while position < count:
            block = stereo[position:position + 4800]
            start = position
            position += len(block)
            frame = recorder.av_audio_frame(np.ascontiguousarray(block))
            frame.sample_rate = rate
            frame.pts = start
            frame.time_base = Fraction(1, rate)
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
        container.close()

    def test_mux_copies_video_and_audio_into_one_playable_mp4(self):
        with tempfile.TemporaryDirectory() as folder:
            video = os.path.join(folder, "video.mp4")
            audio = os.path.join(folder, "audio.mp4")
            merged = os.path.join(folder, "merged.mp4")
            self._make_video(video)
            self._make_audio(audio)
            recorder.mux_recordings(video, audio, merged)
            self.assertGreater(os.path.getsize(merged), 2000)

            container = av.open(merged)
            try:
                types_ = [s.type for s in container.streams]
                self.assertEqual(types_, ["video", "audio"])
                video_stream = container.streams.video[0]
                audio_stream = container.streams.audio[0]
                self.assertEqual(video_stream.codec_context.name, "h264")
                self.assertEqual(audio_stream.codec_context.name, "aac")
                self.assertEqual(video_stream.codec_context.width, 160)
                self.assertEqual(video_stream.codec_context.height, 90)
                self.assertEqual(audio_stream.codec_context.sample_rate, 48000)
                self.assertAlmostEqual(container.duration / 1e6, 0.5,
                                       delta=0.12)
            finally:
                container.close()

            video_only = av.open(merged)
            try:
                frames = sum(1 for _ in video_only.decode(
                    video_only.streams.video[0]))
            finally:
                video_only.close()
            self.assertEqual(frames, 5)

            audio_only = av.open(merged)
            try:
                samples = sum(
                    frame.samples
                    for frame in audio_only.decode(audio_only.streams.audio[0]))
            finally:
                audio_only.close()
            self.assertGreater(samples, 20000)


class OverlayTests(unittest.TestCase):
    def test_hud_overlay_is_alpha_blended_and_does_not_mutate_capture(self):
        with tempfile.TemporaryDirectory() as folder:
            rec = recorder.ScreenRecorder(output_dir=folder, hwnd=0)
            frame = np.full((100, 100, 3), 100, dtype=np.uint8)
            overlay = np.zeros((20, 20, 4), dtype=np.uint8)
            overlay[..., 0] = 100          # premultiplied blue
            overlay[..., 3] = 128          # alpha
            rec.set_overlay(overlay, (0.1, 0.1, 0.2, 0.2))
            out = rec._composite_overlay(frame)
            self.assertEqual(int(out[5, 5, 0]), 100)      # outside the HUD
            self.assertEqual(int(frame[15, 15, 0]), 100)  # source untouched
            alpha = 128 / 255.0
            expected_blue = 100 + 100 * (1.0 - alpha)
            expected_green = 100 * (1.0 - alpha)
            self.assertAlmostEqual(float(out[15, 15, 0]),
                                   expected_blue, delta=1.0)
            self.assertAlmostEqual(float(out[15, 15, 1]),
                                   expected_green, delta=1.0)
            rec.clear_overlay()
            self.assertIs(rec._composite_overlay(frame), frame)

    def test_hud_overlay_resizes_to_the_requested_rectangle(self):
        with tempfile.TemporaryDirectory() as folder:
            rec = recorder.ScreenRecorder(output_dir=folder, hwnd=0)
            frame = np.zeros((200, 200, 3), dtype=np.uint8)
            overlay = np.zeros((8, 8, 4), dtype=np.uint8)
            overlay[..., 0] = 200
            overlay[..., 3] = 255
            rec.set_overlay(overlay, (0.1, 0.1, 0.5, 0.5))
            out = rec._composite_overlay(frame)
            self.assertGreater(int(out[50, 50, 0]), 190)
            self.assertEqual(int(out[5, 5, 0]), 0)
            self.assertEqual(out.shape, frame.shape)

    def test_transparent_hud_pixels_leave_the_capture_untouched(self):
        # Only alpha > 0 pixels are blended.  Transparent pixels may carry
        # premultiplied RGB garbage and must not tint the frame.
        with tempfile.TemporaryDirectory() as folder:
            rec = recorder.ScreenRecorder(output_dir=folder, hwnd=0)
            frame = np.zeros((100, 100, 3), dtype=np.uint8)
            frame[..., 0] = 40
            frame[..., 1] = 50
            frame[..., 2] = 60
            overlay = np.full((20, 20, 4), 250, dtype=np.uint8)
            overlay[..., 3] = 0
            overlay[5:10, 5:10, 3] = 255
            rec.set_overlay(overlay, (0.0, 0.0, 0.2, 0.2))
            out = rec._composite_overlay(frame)
            np.testing.assert_array_equal(out[:5, :5], frame[:5, :5])
            np.testing.assert_array_equal(out[10:20, 10:20],
                                          frame[10:20, 10:20])
            self.assertEqual(int(out[7, 7, 0]), 250)
            self.assertEqual(int(out[7, 7, 1]), 250)
            self.assertEqual(int(out[7, 7, 2]), 250)
            self.assertEqual(int(frame[7, 7, 0]), 40)  # source untouched


class SettingsAndDiagnosticsTests(unittest.TestCase):
    def test_save_config_persists_recording_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            state = types.SimpleNamespace(
                _config_path=os.path.join(folder, "viz_config.json"),
                _layer_gains=dict(main._DEFAULT_GAINS),
                _audio_device_pref="",
                _low_power=False,
                _output_latency_ms=0.0,
                _lyric_sources=["netease"],
                _record_dir=os.path.join(folder, "clips"),
                _record_resolution="720",
                _record_audio=False,
            )
            main.VizWindow._save_config(state)
            with open(state._config_path, encoding="utf-8") as handle:
                data = json.load(handle)
            self.assertEqual(data["record_dir"],
                             os.path.join(folder, "clips"))
            self.assertEqual(data["record_resolution"], "720")
            self.assertIs(data["record_audio"], False)

    def test_save_config_still_works_without_recording_attributes(self):
        # Older tests build a minimal state object; _save_config must not
        # silently lose the other settings because a new attribute is absent.
        with tempfile.TemporaryDirectory() as folder:
            state = types.SimpleNamespace(
                _config_path=os.path.join(folder, "viz_config.json"),
                _layer_gains=dict(main._DEFAULT_GAINS),
                _audio_device_pref="",
                _low_power=False,
                _output_latency_ms=180.0,
                _lyric_sources=["netease"],
            )
            main.VizWindow._save_config(state)
            with open(state._config_path, encoding="utf-8") as handle:
                data = json.load(handle)
            self.assertEqual(data["output_latency_ms"], 180.0)
            self.assertEqual(data["record_resolution"], "source")
            self.assertIs(data["record_audio"], True)

    def test_diagnostics_lists_recording_without_leaking_the_folder(self):
        payload = diagnostics.collect_diagnostics(
            "1.2.0", "/tmp",
            config={"record_resolution": "720", "record_audio": False,
                    "record_dir": r"C:\Private\Clips"},
            extra={"recording": {"state": "idle", "target_w": 1280,
                                 "target_h": 720, "audio": False}},
            now=0)
        self.assertEqual(payload["config"]["record_resolution"], "720")
        self.assertIs(payload["config"]["record_audio"], False)
        self.assertNotIn("record_dir", payload["config"])
        text = diagnostics.format_summary(payload, lang="zh")
        self.assertIn("录屏: idle", text)
        self.assertIn("1280×720", text)


if __name__ == "__main__":
    unittest.main()
