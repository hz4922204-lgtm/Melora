"""音频捕获（WASAPI loopback，捕获系统正在播放的声音）与频谱分析。"""
import threading
import time

import numpy as np

# 目标分析采样率
TARGET_SR = 44100
CHUNK = 2048


class LoopbackCapture:
    """捕获系统播放声音（如网易云音乐），持续输出 2048 帧 PCM 块。"""

    def __init__(self, on_chunk):
        self.on_chunk = on_chunk          # callback(np.ndarray[float32] 单声道 [-1,1])
        self.running = False
        self.sample_rate = TARGET_SR
        self.ok = False
        self.error = ""
        self._thread = None

    def start(self):
        self.running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self.running = False

    def _run(self):
        try:
            import soundcard as sc
            spk = sc.default_speaker()
            # loopback=True 捕获系统回放声音
            with spk.recorder(samplerate=TARGET_SR, channels=1, blocksize=512) as mic:
                self.ok = True
                leftover = np.zeros(0, dtype=np.float32)
                while self.running:
                    data = mic.record(numframes=512)  # [512, 1]
                    if data is None or len(data) == 0:
                        continue
                    mono = data.mean(axis=1).astype(np.float32)
                    buf = np.concatenate([leftover, mono])
                    n = len(buf) // CHUNK
                    for i in range(n):
                        chunk = buf[i * CHUNK:(i + 1) * CHUNK]
                        self.on_chunk(chunk)
                    leftover = buf[n * CHUNK:]
        except Exception as e:
            self.error = repr(e)
            self.ok = False


class SpectrumAnalyzer:
    """滑动窗口频谱分析：输出 log 频段能量（驱动晶格高度）。"""

    N_BANDS = 24
    HOP = 512          # 控制帧间隔 ~11.6ms，动画更跟手
    SMOOTH = 0.62      # 时间平滑（越大越拖尾）
    FREQ_SMOOTH = 3    # 频率方向平滑窗口

    def __init__(self, sample_rate=TARGET_SR, nfft=4096):
        self.sr = sample_rate
        self.nfft = nfft
        self._window = np.hanning(CHUNK).astype(np.float32)
        self._buf = np.zeros(CHUNK, dtype=np.float32)
        self._buf_pos = 0
        self._hop_acc = 0
        self.bands = np.zeros(self.N_BANDS, dtype=np.float32)
        self.level = 0.0
        self.beat = 0.0
        self._low_energy_history = []
        self._build_band_map()

    def _build_band_map(self):
        freqs = np.fft.rfftfreq(self.nfft, 1.0 / self.sr)
        f_min, f_max = 45.0, 14000.0
        edges = np.geomspace(f_min, f_max, self.N_BANDS + 1)
        self.band_slices = []
        self.band_norms = []
        for i in range(self.N_BANDS):
            idx = np.where((freqs >= edges[i]) & (freqs < edges[i + 1]))[0]
            if len(idx) == 0:
                idx = np.array([np.argmin(np.abs(freqs - (edges[i] + edges[i + 1]) / 2))])
            self.band_slices.append(idx)
            self.band_norms.append(max(1.0, float(len(idx))))
        self.freqs = freqs

    def push(self, chunk: np.ndarray):
        n = len(chunk)
        if n < CHUNK:
            chunk = np.concatenate([chunk, np.zeros(CHUNK - n, dtype=np.float32)])
        self._buf = chunk[:CHUNK]
        self._hop_acc += n
        if self._hop_acc < self.HOP:
            return None
        self._hop_acc = 0
        return self._analyze()

    def _analyze(self):
        win = self._buf * self._window
        spec = np.fft.rfft(win, n=self.nfft)
        mag = np.abs(spec).astype(np.float32)
        # 轻度频率平滑，减少频谱抖动
        k = self.FREQ_SMOOTH
        if k > 1:
            kernel = np.ones(k, dtype=np.float32) / k
            mag = np.convolve(mag, kernel, mode="same")

        bands = np.zeros(self.N_BANDS, dtype=np.float32)
        for i in range(self.N_BANDS):
            idx = self.band_slices[i]
            bands[i] = float(mag[idx].sum() / self.band_norms[i])

        # dB 压缩 + 归一化
        db = 20.0 * np.log10(bands + 1e-9)
        db = np.clip((db + 55.0) / 55.0, 0.0, 1.0)

        # 时间平滑
        self.bands = self.SMOOTH * self.bands + (1.0 - self.SMOOTH) * db
        self.level = float(self.bands.mean())

        # 简易低频节拍检测
        low = float(self.bands[:4].mean())
        self._low_energy_history.append(low)
        if len(self._low_energy_history) > 43:
            self._low_energy_history.pop(0)
        avg = float(np.mean(self._low_energy_history))
        self.beat = max(self.beat * 0.90, max(0.0, low - avg * 1.35) * 3.0)

        return self.bands
