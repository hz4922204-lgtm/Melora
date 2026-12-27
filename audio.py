# -*- coding: utf-8 -*-
"""System audio capture (WASAPI loopback) + frequency analysis.

Outputs:
  spectrum : float32[N_BANDS]  0..1  (bass-weighted log bands)
  bass/mid/treble/energy/beat  0..1  driving different visual layers
"""
import math
import threading
import time

import numpy as np

try:
    import soundcard as sc
    # WASAPI loopback routinely emits "data discontinuity" warnings on
    # loopback devices; they flood the launcher log without affecting output.
    import warnings
    try:
        from soundcard import SoundcardRuntimeWarning
        warnings.filterwarnings("ignore", category=SoundcardRuntimeWarning)
    except Exception:
        pass
except Exception:
    sc = None

SAMPLE_RATE = 48000
BLOCK = 256           # tiny block → low latency
N_FFT = 4096          # larger FFT → real bass resolution
N_BANDS = 64


def _clip(x, lo, hi):
    return lo if x < lo else (hi if x > hi else x)


class SpectrumCapture:
    def __init__(self, sample_rate=SAMPLE_RATE):
        self.sample_rate = sample_rate
        self.spectrum = np.zeros(N_BANDS, dtype=np.float32)
        self.raw = np.zeros(N_BANDS, dtype=np.float32)
        self.level = 0.0
        self.bass = 0.0
        self.mid = 0.0
        self.treble = 0.0
        self.energy = 0.0
        self.beat = 0.0
        self.low_transient = 0.0    # kick / bass attack → radial bounce
        self.high_transient = 0.0   # snare / hat / pick → brightness only
        self.mid_transient = 0.0    # piano / plucked mid notes → ring bounce
        self.gate = 0.0
        self.intensity = 0.35   # 0 = ballad / 1 = funk-rock blowout
        self.brightness = 0.4   # spectral centroid proxy
        self.vocal = 0.0        # 人声主调 (200–3400 Hz formant region)
        self.width = 0.0        # Mid/Side 声场宽度 0=正中 1=宽阔
        self.envelope = 0.0     # 平滑 RMS 持续包络
        self.bass_slow = 0.0    # 低频能量慢呼吸
        self._mid_rms_block = 0.0
        self._side_rms_block = 0.0
        self._mid_ms_hist = []
        self._side_ms_hist = []
        self._flux_hist = []
        self._low_hist = []
        self._high_hist = []
        self._midflux_hist = []
        self._last_flux = 0.0
        self._low_gap = 99
        self._high_gap = 99
        self._mid_gap = 99
        self.device_pref = ""
        self.device_name = ""
        self._last_dev_log = 0.0
        self._last_dev_err = ""
        self.running = False
        self.error = None
        self._stop = threading.Event()
        self._thread = None

        self._window = np.hanning(N_FFT).astype(np.float32)
        freqs = np.fft.rfftfreq(N_FFT, 1.0 / sample_rate)
        self._freqs = freqs

        # log edges 25Hz .. 16kHz — keep real bass bins
        edges = np.logspace(np.log10(25.0), np.log10(16000.0), N_BANDS + 1)
        self._band_idx = []
        for i in range(N_BANDS):
            idx = np.where((freqs >= edges[i]) & (freqs < edges[i + 1]))[0]
            self._band_idx.append(idx if len(idx) else np.array([0]))

        # band centers for weighting
        self._band_hz = np.array(
            [float(freqs[idx].mean()) if len(idx) else 30.0 for idx in self._band_idx],
            dtype=np.float32,
        )

        # The low log bands often resolve to the same single bin.  Compress
        # those repeated ranges into a small monotonic table so the 64-band
        # energy pass can use two vectorized reduceat calls per audio block.
        keys = []
        key_to_pos = {}
        band_map = []
        for idx in self._band_idx:
            key = (int(idx[0]), int(idx[-1]) + 1)
            pos = key_to_pos.get(key)
            if pos is None:
                pos = len(keys)
                key_to_pos[key] = pos
                keys.append(key)
            band_map.append(pos)
        self._band_starts_v = np.array([k[0] for k in keys], dtype=np.int32)
        band_ends = np.array([k[1] for k in keys], dtype=np.int32)
        self._band_counts_v = (band_ends - self._band_starts_v).astype(np.float32)
        self._band_map_v = np.array(band_map, dtype=np.int32)
        self._band_cut_v = int(band_ends.max())
        covered = np.zeros(self._band_cut_v, dtype=bool)
        for a, b in keys:
            covered[a:b] = True
        self._band_gaps_v = np.where(~covered)[0].astype(np.int32)
        tilt = 1.0 + (200.0 / (self._band_hz + 80.0)) * 0.55
        self._tilt = np.clip(tilt, 1.0, 2.4).astype(np.float32)

        # per-band adaptive noise floor / gain (so bass doesn't get eaten)
        self._band_gain = np.ones(N_BANDS, dtype=np.float32)
        self._band_floor = np.full(N_BANDS, 1e-4, dtype=np.float32)

        # spectral flux for beat
        self._prev_mag = None

        # region maps
        self._bass_idx = np.where(self._band_hz < 160.0)[0]
        self._mid_idx = np.where((self._band_hz >= 160.0) & (self._band_hz < 2500.0))[0]
        self._treble_idx = np.where(self._band_hz >= 2500.0)[0]
        # 人声:  fundamental ~85–400 Hz, formants 300–3400 Hz
        self._vocal_idx = np.where((self._band_hz >= 220.0) & (self._band_hz <= 3400.0))[0]
        if len(self._vocal_idx) == 0:
            self._vocal_idx = self._mid_idx
        if len(self._bass_idx) == 0:
            self._bass_idx = np.array([0, 1, 2])
        if len(self._mid_idx) == 0:
            self._mid_idx = np.array([N_BANDS // 2])
        if len(self._treble_idx) == 0:
            self._treble_idx = np.array([N_BANDS - 1])

        # time smoothing states
        self._gain = 1.0
        # perceptual noise gate (digital loopback is full of -70 dB hiss that
        # nobody hears; do not amplify it into galaxy movement)
        self._gate = 0.0
        self._onset_gap = 99
        self._rms_avg = None

    def start(self):
        if self.running:
            return
        self.running = True
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self.running = False
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _loop(self):
        if sc is None:
            self.error = "soundcard not available"
            self.running = False
            return
        buf = np.zeros(N_FFT, dtype=np.float32)
        while self.running and not self._stop.is_set():
            last_exc = None
            try:
                speaker = self._pick_speaker()
                mic = sc.get_microphone(id=speaker.id, include_loopback=True)
                for channels in (2, 1):
                    try:
                        self._record_loop(mic, buf, channels,
                                          str(getattr(speaker, "name", "")))
                        break
                    except Exception as exc:
                        last_exc = exc
                        if self._stop.is_set():
                            break
                        # some loopback devices are mono-only; retry in mono
                        continue
            except Exception as exc:
                last_exc = exc
            if self._stop.is_set() or not self.running:
                break
            self.error = (f"{type(last_exc).__name__}: {last_exc}"
                          if last_exc is not None else "audio device lost")
            self.device_name = ""
            now = time.monotonic()
            if self.error != self._last_dev_err or now - self._last_dev_log > 15.0:
                print("Audio capture retry:", self.error, flush=True)
                self._last_dev_err = self.error
                self._last_dev_log = now
            time.sleep(1.0)
        self.running = False

    def list_devices(self):
        """Available output/loopback devices for the tuner panel."""
        if sc is None:
            return []
        out = []
        try:
            default = sc.default_speaker()
            default_id = str(getattr(default, "id", ""))
            for sp in sc.all_speakers():
                out.append({"name": str(sp.name), "id": str(sp.id),
                            "default": str(sp.id) == default_id})
        except Exception:
            return []
        return out

    def _pick_speaker(self):
        if self.device_pref:
            try:
                for sp in sc.all_speakers():
                    if (str(getattr(sp, "id", "")) == self.device_pref
                            or str(getattr(sp, "name", "")) == self.device_pref):
                        return sp
            except Exception:
                pass
        return sc.default_speaker()

    def set_device(self, value):
        """Select a loopback device by id/name and reconnect immediately."""
        self.device_pref = str(value or "").strip()
        self.stop()
        self.start()

    def _record_loop(self, mic, buf, channels, speaker_name=""):
            with mic.recorder(samplerate=self.sample_rate, channels=channels,
                              blocksize=BLOCK) as rec:
                self.device_name = speaker_name or str(getattr(mic, "name", ""))
                self.error = ""
                self._last_dev_err = ""
                self._mid_ms_hist.clear()
                self._side_ms_hist.clear()
                print(f"Audio capture: {self.device_name} "
                      f"(loopback, {channels}ch)", flush=True)
                while not self._stop.is_set():
                    data = rec.record(numframes=BLOCK)
                    if data is None or len(data) == 0:
                        continue
                    if data.ndim > 1 and data.shape[1] >= 2:
                        left = np.asarray(data[:, 0], dtype=np.float32)
                        right = np.asarray(data[:, 1], dtype=np.float32)
                        mono = 0.5 * (left + right)
                        side = 0.5 * (left - right)
                        mid_ms = float(np.mean(np.square(mono), dtype=np.float64))
                        side_ms = float(np.mean(np.square(side), dtype=np.float64))
                    else:
                        mono = data[:, 0] if data.ndim > 1 else data
                        mono_arr = np.asarray(mono, dtype=np.float32)
                        mid_ms = float(np.mean(np.square(mono_arr), dtype=np.float64))
                        side_ms = 0.0
                    # ~85 ms sliding window for a stable Mid/Side image
                    self._mid_ms_hist.append(mid_ms)
                    self._side_ms_hist.append(side_ms)
                    if len(self._mid_ms_hist) > 16:
                        self._mid_ms_hist.pop(0)
                        self._side_ms_hist.pop(0)
                    self._mid_rms_block = float(np.sqrt(np.mean(self._mid_ms_hist)))
                    self._side_rms_block = float(np.sqrt(np.mean(self._side_ms_hist)))
                    mono = np.asarray(mono, dtype=np.float32).reshape(-1)
                    buf = np.roll(buf, -len(mono))
                    buf[-len(mono):] = mono
                    self._analyze(buf)

    def _analyze(self, buf):
        windowed = buf * self._window
        mag = np.abs(np.fft.rfft(windowed)).astype(np.float32)
        mag /= (N_FFT / 2.0) + 1e-9

        # --- perceptual loudness gate ---
        # Digital silence / dither / system hiss sits far below the music.
        # Smoothly fade the visual drive out below -58 dBFS and reach full
        # drive at -44 dBFS. A short release avoids flicker at gate edges.
        try:
            rms = float(np.sqrt(np.mean(np.square(buf), dtype=np.float64)))
            rms_db = 20.0 * np.log10(rms + 1e-9)
            x = max(0.0, min(1.0, (rms_db + 58.0) / 14.0))
            gate = x * x * (3.0 - 2.0 * x)       # smoothstep
        except Exception:
            gate = 0.0
        if gate > self._gate:
            self._gate += (gate - self._gate) * 0.50
        else:
            self._gate += (gate - self._gate) * 0.055
        gate = self._gate
        self.gate = gate

        # --- Mid/Side 声场宽度 ---
        # Mid=(L+R)/2 是正中内容，Side=(L-R)/2 是混响/和声/宽广铺底。
        # 单声道设备下 side 为 0，宽度自然为 0（全部集中在中心）。
        mid_rms = self._mid_rms_block
        side_rms = self._side_rms_block
        width_target = 0.0
        if mid_rms + side_rms > 1e-7:
            # soft saturation of the side/mid ratio; wide mixes asymptote
            ratio_ms = side_rms / (mid_rms + 1e-9)
            width_target = float(
                1.0 - math.exp(-1.5 * ratio_ms)) * gate
        self.width += (width_target - self.width) * 0.06

        # --- 持续包络：平滑 RMS，长音/铺底的主驱动 ---
        try:
            env_db = 20.0 * math.log10(mid_rms + 1e-9)
            env_target = _clip((env_db + 50.0) / 40.0, 0.0, 1.0) * gate
        except Exception:
            env_target = 0.0
        self.envelope += (env_target - self.envelope) * (
            0.08 if env_target > self.envelope else 0.025)

        # --- 低频慢呼吸：直接从低频 FFT 幅度取能量，不受稳态消噪影响 ---
        try:
            low_mag = float(mag[1:20].mean())
            low_db = 20.0 * math.log10(low_mag + 1e-8)
            low_target = _clip((low_db + 55.0) / 45.0, 0.0, 1.0) * gate
        except Exception:
            low_target = 0.0
        self.bass_slow += (low_target - self.bass_slow) * (
            0.020 if low_target > self.bass_slow else 0.008)
        # --- spectral flux / beat (improved onset detection) ---
        if self._prev_mag is None:
            self._prev_mag = mag.copy()
        else:
            # multi-band flux: weight lows heavier for kick
            pos_diff = np.maximum(mag - self._prev_mag, 0.0)
            flux = float(pos_diff.mean())
            low_flux = float(pos_diff[1:32].mean())
            high_flux = float(pos_diff[32:700].mean())
            low_peak = max(float(pos_diff[1:32].max()), 1e-6)
            high_peak = max(float(pos_diff[32:700].max()), 1e-6)
            low_spread = int(np.count_nonzero(
                pos_diff[1:32] > low_peak * 0.25))
            high_spread = int(np.count_nonzero(
                pos_diff[32:700] > high_peak * 0.25))
            self._prev_mag = mag
            # dual history: overall + kick
            self._flux_hist.append(flux)
            self._low_hist.append(low_flux)
            self._high_hist.append(high_flux)
            mid_band_diff = pos_diff[20:200]
            mid_flux = float(mid_band_diff.mean())
            mid_peak = max(float(mid_band_diff.max()), 1e-6)
            mid_spread = int(np.count_nonzero(
                mid_band_diff > mid_peak * 0.25))
            self._midflux_hist.append(mid_flux)
            if len(self._flux_hist) > 43:
                self._flux_hist.pop(0)
            if len(self._low_hist) > 43:
                self._low_hist.pop(0)
            if len(self._high_hist) > 43:
                self._high_hist.pop(0)
            if len(self._midflux_hist) > 43:
                self._midflux_hist.pop(0)

            if len(self._flux_hist) > 8:
                # Adaptive z-score onset against the *previous* history.
                # The old hard RMS-jump gate missed compressed masters: on
                # loud, limited tracks a kick barely raises overall RMS but
                # still creates a sharp spectral flux.  Use flux novelty only;
                # legato notes have smooth spectra and stay below threshold.
                def onset_score(history, value, floor_rel=0.12):
                    # `history` includes the current value as its last item.
                    # The reference consumes the previous <=40 values.  A
                    # plain Python loop avoids allocating/converting a numpy
                    # array several times for a tiny 40-element window.
                    prev = history[-41:-1]
                    n = len(prev)
                    if n < 6:
                        return 0.0
                    mean = sum(prev) / n
                    var = sum((v - mean) * (v - mean) for v in prev) / n
                    std = math.sqrt(var)
                    floor = floor_rel * mean
                    if std < floor:
                        std = floor
                    if std < 1e-5:
                        std = 1e-5
                    z = (value - mean) / std
                    out = (z - 1.35) / 2.2
                    return out if out > 0.0 else 0.0

                low_score = onset_score(self._low_hist, low_flux, 0.10)
                high_score = onset_score(self._high_hist, high_flux, 0.12)
                low_score = max(low_score, onset_score(
                    self._flux_hist, flux, 0.12) * 0.25)
                low_score *= gate
                high_score *= gate

                self._low_gap += 1
                # A tonal AM/vibrato pad produces flux in only a couple of
                # low bins; a kick/pluck spreads across the band.  Broadband
                # spread is what lets compressed masters trigger while a
                # sustained vibrato note stays silent.
                if (low_score > 0.06 and self._low_gap >= 12
                        and low_spread >= 9):
                    self._low_gap = 0
                    self.low_transient = float(max(
                        self.low_transient * 0.90, min(1.0, low_score * 1.7)))
                else:
                    self.low_transient *= 0.90

                self._high_gap += 1
                if (high_score > 0.055 and self._high_gap >= 12
                        and high_spread >= 5):
                    self._high_gap = 0
                    self.high_transient = float(max(
                        self.high_transient * 0.90, min(1.0, high_score * 1.7)))
                else:
                    self.high_transient *= 0.90

                # piano / plucked notes: mid-band flux, tonal spread, and
                # clearly stronger than the hi-hat/noise high band
                mid_score = onset_score(
                    self._midflux_hist, mid_flux, 0.10) * gate
                self._mid_gap += 1
                if (mid_score > 0.06 and self._mid_gap >= 12
                        and mid_spread >= 20
                        and mid_flux > 0.55 * high_flux):
                    self._mid_gap = 0
                    self.mid_transient = float(max(
                        self.mid_transient * 0.90,
                        min(1.0, mid_score * 1.7)))
                else:
                    self.mid_transient *= 0.90
                self.beat = self.low_transient
            else:
                self.beat *= 0.90
                self.low_transient *= 0.90
                self.high_transient *= 0.90
                self.mid_transient *= 0.90

        # --- bands (mean+peak blend, vectorized over unique bin ranges) ---
        work = mag[:self._band_cut_v].copy()
        if self._band_gaps_v.size:
            work[self._band_gaps_v] = 0.0
        peak = np.maximum.reduceat(work, self._band_starts_v)
        total = np.add.reduceat(work, self._band_starts_v)
        vals = (0.65 * peak
                + 0.35 * (total / self._band_counts_v)).astype(np.float32)
        bands = vals[self._band_map_v]

        # per-band adaptive noise floor; suppress residual noise much harder
        # than musical transients and additionally weight by SNR
        self._band_floor = np.minimum(self._band_floor * 0.995 + bands * 0.005,
                                      bands + 1e-6)
        floor = self._band_floor
        clean = np.maximum(bands - floor * 1.85, 0.0)
        ratio = bands / (floor + 1e-6)
        snr_w = np.clip((ratio - 1.5) / 1.8, 0.0, 1.0).astype(np.float32)
        clean *= (0.18 + 0.82 * snr_w)

        # log compression with bass tilt
        db = 20.0 * np.log10(clean + 1e-7)
        norm = np.clip((db + 52.0) / 52.0, 0.0, 1.0)

        # bass tilt: give low bands more dynamic range
        norm = np.clip(norm * self._tilt, 0.0, 1.0)

        # gentle AGC, capped so it can never turn silence into a light show
        mean = float(norm.mean()) + 1e-4
        if gate > 0.12:
            self._gain += (0.28 / max(mean, 0.08) - self._gain) * 0.012
        self._gain = _clip(self._gain, 0.5, 2.4)
        target = np.clip(norm * gate * self._gain, 0.0, 1.0)

        # time smoothing: VERY fast attack (low latency), slower release
        prev = self.spectrum
        rise = target > prev
        alpha = np.where(rise, 0.82, 0.22).astype(np.float32)
        self.spectrum = (prev + (target - prev) * alpha).astype(np.float32)
        self.raw = target

        # region features (max in region → punches through)
        self.bass = _clip(float(self.spectrum[self._bass_idx].max()) * 1.15, 0.0, 1.0)
        self.mid = _clip(float(self.spectrum[self._mid_idx].max()), 0.0, 1.0)
        self.treble = _clip(float(self.spectrum[self._treble_idx].max()), 0.0, 1.0)
        self.energy = _clip(float(self.spectrum.mean()) * 1.8, 0.0, 1.0)
        self.level = self.energy

        # 人声:  mid-band energy relative to bass+treble → voice presence
        vocal_raw = float(self.spectrum[self._vocal_idx].mean())
        bass_raw = float(self.spectrum[self._bass_idx].mean())
        treb_raw = float(self.spectrum[self._treble_idx].mean())
        # high vocal / low bass+treble = singing
        ratio = vocal_raw / (vocal_raw + bass_raw + treb_raw + 1e-4)
        self.vocal = _clip(self.vocal * 0.88
                           + min(1.0, ratio * 1.6) * vocal_raw * 2.2 * 0.12,
                           0.0, 1.0)

        # spectral centroid (brightness): 直接由 FFT 幅度算，再对数映射到
        # 0..1，低频暗淡 → 0，高频清亮 → 1；只用于原地闪烁频率
        try:
            total = float(mag[2:].sum()) + 1e-9
            centroid_hz = float(np.dot(mag[2:], self._freqs[2:])) / total
            centroid = math.log2(max(centroid_hz, 80.0) / 80.0) \
                / math.log2(8000.0 / 80.0)
            centroid = _clip(centroid, 0.0, 1.0) * gate
        except Exception:
            centroid = 0.4
        self.brightness += (centroid - self.brightness) * (
            0.10 if centroid > self.brightness else 0.03)

        # intensity: drives funk/rock vs ballad visual character
        raw_i = (
            0.34 * self.energy
            + 0.30 * self.beat
            + 0.20 * self.bass
            + 0.16 * self.brightness
        )
        # slow follow so ballads stay soft, rock stays hot
        self.intensity = _clip(self.intensity * 0.965 + raw_i * 0.035, 0.0, 1.0)
