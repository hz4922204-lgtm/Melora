# -*- coding: utf-8 -*-
"""Layer tuner, live meter and lyric-source settings panel (Ctrl+Alt+G)."""
import os
import threading
import time

from PyQt6.QtCore import Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QPixmap
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QGridLayout, QGroupBox, QHBoxLayout,
    QInputDialog, QLabel, QMessageBox, QProgressBar, QPushButton, QSlider,
    QPlainTextEdit, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

import diagnostics
import melora_version
import updates
from i18n import tr

CHANNELS = (
    ("kick", "鼓点 Kick", "Kick"),
    ("bass", "低频 Bass", "Bass"),
    ("vocal", "人声", "Vocal"),
    ("high", "高频瞬态", "High transient"),
    ("pluck", "钢琴 / 拨弦", "Piano / pluck"),
    ("width", "声场宽度", "Stereo width"),
    ("centroid", "频谱质心", "Spectral centroid"),
)
PRESETS = {
    "ballad": {"kick": 0.80, "bass": 1.00, "vocal": 1.25,
               "high": 0.75, "pluck": 1.15, "width": 1.00,
               "centroid": 0.90},
    "explosive": {"kick": 1.25, "bass": 1.10, "vocal": 1.00,
                  "high": 1.15, "pluck": 1.00, "width": 1.10,
                  "centroid": 1.10},
    "balanced": {"kick": 1.00, "bass": 1.00, "vocal": 1.00,
                 "high": 1.00, "pluck": 1.00, "width": 1.00,
                 "centroid": 1.00},
}
PRESET_NAMES = {
    "ballad": ("抒情", "Ballad"),
    "explosive": ("爆燃", "Explosive"),
    "balanced": ("综合", "Balanced"),
}


class LayerTuner(QWidget):
    selfcheck_done = pyqtSignal(bool, str)
    sources_done = pyqtSignal(object)

    def __init__(self, owner, gains, config, on_gains, on_save,
                 on_device, on_low_power, on_sources=None,
                 on_refresh=None, on_output_latency=None,
                 on_check_updates=None, on_diagnostics=None,
                 on_open_data_dir=None):
        super().__init__(
            None,
            Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint,
        )
        self._owner = owner
        self._gains = {c[0]: float(gains.get(c[0], 1.0)) for c in CHANNELS}
        self._on_gains = on_gains
        self._on_save = on_save
        self._on_device = on_device
        self._on_low_power = on_low_power
        self._on_sources = on_sources
        self._on_refresh = on_refresh
        self._on_output_latency = on_output_latency
        self._on_check_updates = on_check_updates
        self._on_diagnostics = on_diagnostics
        self._on_open_data_dir = on_open_data_dir
        self._update_url = updates.RELEASES_URL
        self._last_diag = None
        self.setWindowTitle(tr("Melora 设置", "Melora Settings"))
        self.resize(500, 700)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 8)
        root.setSpacing(8)

        tabs = QTabWidget(self)
        self._tabs = tabs
        self._auto_probed = False

        # ---------------- tuner tab ----------------
        tune_page = QWidget()
        tune_layout = QVBoxLayout(tune_page)
        tune_layout.setContentsMargins(10, 10, 10, 10)
        tune_layout.setSpacing(8)

        channel_box = QGroupBox(tr("通道", "Channels"))
        channel_layout = QGridLayout(channel_box)
        channel_layout.setColumnStretch(1, 1)
        channel_layout.setHorizontalSpacing(8)
        channel_layout.setVerticalSpacing(6)
        self._bars = {}
        self._values = {}
        self._sliders = {}
        for row, item in enumerate(CHANNELS):
            key = item[0]
            name = QLabel(tr(item[1], item[2]))
            val = QLabel(f"{self._gains[key]:.2f}")
            val.setFixedWidth(38)
            val.setAlignment(Qt.AlignmentFlag.AlignRight
                             | Qt.AlignmentFlag.AlignVCenter)
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(0, 200)
            slider.setValue(int(round(self._gains[key] * 100)))
            slider.setToolTip(tr("增益 0.00 到 2.00", "Gain 0.00 to 2.00"))
            slider.valueChanged.connect(
                lambda v, k=key: self._gain_changed(k, v))
            slider.sliderReleased.connect(self._save)
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setTextVisible(False)
            bar.setFixedHeight(8)
            bar.setFixedWidth(64)
            self._bars[key] = bar
            self._values[key] = val
            self._sliders[key] = slider
            channel_layout.addWidget(name, row, 0)
            channel_layout.addWidget(slider, row, 1)
            channel_layout.addWidget(val, row, 2)
            channel_layout.addWidget(bar, row, 3)
        tune_layout.addWidget(channel_box)

        buttons = QHBoxLayout()
        for text, key in ((tr("抒情", "Ballad"), "ballad"),
                          (tr("爆燃", "Explosive"), "explosive"),
                          (tr("综合", "Balanced"), "balanced")):
            b = QPushButton(text)
            b.clicked.connect(lambda checked=False, k=key: self._preset(k))
            buttons.addWidget(b)
        buttons.addStretch(1)
        selfcheck = QPushButton(tr("自检", "Self-check"))
        selfcheck.clicked.connect(self._run_selfcheck)
        buttons.addWidget(selfcheck)
        tune_layout.addLayout(buttons)

        self._check_status = QLabel(tr("自检尚未运行",
                                       "Self-check has not run yet"))
        self._check_status.setWordWrap(True)
        tune_layout.addWidget(self._check_status)

        audio_box = QGroupBox(tr("音频", "Audio"))
        audio_layout = QVBoxLayout(audio_box)
        device_row = QHBoxLayout()
        device_row.addWidget(QLabel(tr("输出设备", "Output device")))
        self._device = QComboBox()
        self._device.addItem(tr("系统默认（自动跟随）",
                                "System default (follow)"), "")
        try:
            for d in owner.capture.list_devices():
                suffix = tr("（默认）", " (default)") if d.get("default") else ""
                self._device.addItem(d.get("name", "") + suffix,
                                     d.get("id", ""))
        except Exception:
            pass
        want = str(config.get("audio_device") or "")
        idx = self._device.findData(want)
        if idx >= 0:
            self._device.setCurrentIndex(idx)
        self._device.currentIndexChanged.connect(self._device_changed)
        device_row.addWidget(self._device, 1)
        audio_layout.addLayout(device_row)

        self._low_power = QCheckBox(tr(
            "低功耗模式（限制到 30 fps，减少粒子）",
            "Low power (cap at 30 fps, fewer particles)"))
        self._low_power.setChecked(bool(config.get("low_power")))
        self._low_power.toggled.connect(self._on_low_power)
        audio_layout.addWidget(self._low_power)

        self._perf = QLabel(tr("FPS —   帧时间 — ms",
                               "FPS —   frame time — ms"))
        audio_layout.addWidget(self._perf)
        tune_layout.addWidget(audio_box)

        sync_box = QGroupBox(tr("歌词同步", "Lyric sync"))
        sync_layout = QVBoxLayout(sync_box)
        latency_row = QHBoxLayout()
        latency_row.addWidget(QLabel(tr("全局输出延迟补偿",
                                         "Global output delay")))
        self._latency = QSpinBox()
        self._latency.setRange(-1000, 1000)
        self._latency.setSingleStep(10)
        self._latency.setSuffix(" ms")
        self._latency.setValue(int(round(float(
            config.get("output_latency_ms") or 0.0))))
        self._latency.setToolTip(tr(
            "播放器报告的进度通常比实际听到的声音早：填正值让歌词延后，"
            "负值让歌词提前。对所有歌曲生效；每首歌仍可用 L / + / - 微调。",
            "Player progress usually leads the sound you hear: positive "
            "values delay the lyrics, negative values advance them. "
            "Applies to every song; per-song L / + / - still work."))
        latency_row.addWidget(self._latency, 1)
        latency_reset = QPushButton(tr("归零", "Reset"))
        latency_reset.setToolTip(tr("把全局输出延迟补偿设为 0",
                                    "Set the global output delay to 0"))
        latency_reset.clicked.connect(
            lambda checked=False: self._latency.setValue(0))
        latency_row.addWidget(latency_reset)
        sync_layout.addLayout(latency_row)
        latency_note = QLabel(tr(
            "正值 = 歌词延后，负值 = 歌词提前；0 为关闭。"
            "这里只调歌词时钟，不改变音频输出。",
            "Positive delays the lyrics, negative advances them; 0 turns "
            "it off. This only shifts the lyric clock, not the audio."))
        latency_note.setEnabled(False)
        latency_note.setWordWrap(True)
        sync_layout.addWidget(latency_note)
        tune_layout.addWidget(sync_box)
        self._latency.valueChanged.connect(self._latency_changed)

        tune_layout.addStretch(1)
        tabs.addTab(tune_page, tr("调音", "Tuner"))

        # ---------------- lyric sources tab ----------------
        source_page = QWidget()
        source_layout = QVBoxLayout(source_page)
        source_layout.setContentsMargins(10, 10, 10, 10)
        source_layout.setSpacing(8)

        source_box = QGroupBox(tr("来源", "Sources"))
        box_layout = QVBoxLayout(source_box)
        self._source_checks = {}
        self._source_ids = []
        try:
            import netease
            providers = netease.list_providers()
        except Exception:
            providers = []
        for p in providers:
            row = QHBoxLayout()
            cb = QCheckBox(p["name"])
            cb.setChecked(bool(p["enabled"]))
            cb.toggled.connect(
                lambda _checked, _pid=p["id"]: self._sources_changed())
            desc = QLabel(p["detail"])
            desc.setEnabled(False)
            row.addWidget(cb)
            row.addWidget(desc, 1)
            box_layout.addLayout(row)
            self._source_checks[p["id"]] = cb
            if p["enabled"]:
                self._source_ids.append(p["id"])

        source_note = QLabel(tr(
            "接口已内置，勾选后自动回退；有逐字歌词时优先使用。\n"
            "Spotify / Apple / Amazon 的歌词接口受限时自动回退 LRCLIB；"
            "封面优先读取播放器自带的专辑图。",
            "Endpoints are built in; enabled sources fall back automatically, "
            "and word-timed lyrics win.\n"
            "Spotify / Apple / Amazon fall back to LRCLIB when their lyric "
            "endpoint is unavailable. Covers prefer the player's own artwork."))
        source_note.setEnabled(False)
        source_note.setWordWrap(True)
        box_layout.addWidget(source_note)

        test_row = QHBoxLayout()
        self._probe_btn = QPushButton(tr("检测已启用来源",
                                         "Test enabled sources"))
        self._probe_btn.clicked.connect(self._run_source_probe)
        test_row.addWidget(self._probe_btn)
        self._fetch_btn = QPushButton(tr("重新获取当前歌词/封面",
                                         "Fetch lyrics + cover now"))
        self._fetch_btn.setToolTip(tr(
            "清除当前歌曲的失败缓存并同时重新请求歌词和封面（快捷键 R）",
            "Clear failed caches for this track and fetch lyrics and cover "
            "again (shortcut R)"))
        self._fetch_btn.clicked.connect(self._refresh_now)
        test_row.addWidget(self._fetch_btn)
        test_row.addStretch(1)
        box_layout.addLayout(test_row)

        token_row = QHBoxLayout()
        import_btn = QPushButton(tr("导入令牌…", "Import token..."))
        import_btn.setToolTip(tr("导入网易云 MUSIC_U 或 Spotify 访问令牌",
                                 "Import a NetEase MUSIC_U or Spotify token"))
        import_btn.clicked.connect(self._import_token)
        token_row.addWidget(import_btn)
        paste_btn = QPushButton(tr("粘贴令牌…", "Paste token..."))
        paste_btn.clicked.connect(self._paste_token)
        token_row.addWidget(paste_btn)
        token_row.addStretch(1)
        box_layout.addLayout(token_row)

        self._token_label = QLabel(self._token_status_text())
        self._token_label.setWordWrap(True)
        box_layout.addWidget(self._token_label)

        self._source_status = QLabel(tr(
            "检测会用当前歌曲测试各来源；无歌曲时用示例曲目 Shape of You。",
            "Testing uses the current track; with nothing playing it uses "
            "Shape of You."))
        self._source_status.setWordWrap(True)
        box_layout.addWidget(self._source_status)
        source_layout.addWidget(source_box)
        source_layout.addStretch(1)
        tabs.addTab(source_page, tr("歌词源", "Lyrics"))

        # ---------------- about tab ----------------
        about_page = QWidget()
        about_layout = QVBoxLayout(about_page)
        about_layout.setContentsMargins(10, 10, 10, 10)
        about_layout.setSpacing(10)

        head = QHBoxLayout()
        icon_label = QLabel()
        icon_label.setFixedSize(76, 76)
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_path = ""
        try:
            owner_icon = getattr(self._owner, "_icon_path", "")
            if owner_icon:
                icon_path = os.path.join(
                    os.path.dirname(os.path.dirname(owner_icon)),
                    "assets", "melora.png")
        except Exception:
            icon_path = ""
        if not icon_path or not os.path.exists(icon_path):
            icon_path = os.path.join(
                os.path.dirname(os.path.abspath(__file__)),
                "assets", "melora.png")
        try:
            if icon_path and os.path.exists(icon_path):
                pm = QPixmap(icon_path)
                if not pm.isNull():
                    icon_label.setPixmap(pm.scaled(
                        72, 72,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation))
        except Exception:
            pass
        head.addWidget(icon_label)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        name_label = QLabel("Melora")
        name_label.setStyleSheet("font-size: 22px; font-weight: 600;")
        ver_label = QLabel(tr(
            f"版本 {melora_version.APP_VERSION}",
            f"Version {melora_version.APP_VERSION}"))
        ver_label.setEnabled(False)
        tagline = QLabel(tr(
            "Windows 桌面音乐可视化：GPU 粒子星河、同步歌词、专辑封面配色",
            "A Windows desktop music visualizer: GPU particle galaxy, "
            "synced lyrics and cover-derived colours"))
        tagline.setWordWrap(True)
        tagline.setEnabled(False)
        title_col.addWidget(name_label)
        title_col.addWidget(ver_label)
        title_col.addWidget(tagline)
        title_col.addStretch(1)
        head.addLayout(title_col, 1)
        about_layout.addLayout(head)

        update_box = QGroupBox(tr("更新", "Updates"))
        update_layout = QVBoxLayout(update_box)
        self._update_status = QLabel(tr(
            "尚未检查更新。", "Not checked yet."))
        self._update_status.setWordWrap(True)
        update_layout.addWidget(self._update_status)
        update_row = QHBoxLayout()
        self._check_update_btn = QPushButton(tr(
            "检查更新", "Check for updates"))
        self._check_update_btn.clicked.connect(self._check_updates_clicked)
        update_row.addWidget(self._check_update_btn)
        self._open_release_btn = QPushButton(tr(
            "打开发布页", "Open releases"))
        self._open_release_btn.clicked.connect(self._open_release_page)
        update_row.addWidget(self._open_release_btn)
        update_row.addStretch(1)
        update_layout.addLayout(update_row)
        update_note = QLabel(tr(
            "启动后会在后台检查一次 GitHub 最新版本；只有发现新版时才在 "
            "HUD 短暂提示，不会弹窗。",
            "A quiet check runs shortly after startup; only a newer release "
            "shows a brief HUD hint, never a popup."))
        update_note.setEnabled(False)
        update_note.setWordWrap(True)
        update_layout.addWidget(update_note)
        about_layout.addWidget(update_box)

        shortcut_box = QGroupBox(tr("快捷键", "Hotkeys"))
        shortcut_layout = QVBoxLayout(shortcut_box)
        shortcut_note = QLabel(tr(
            "窗口聚焦时：空格 播放/暂停，小键盘 4 上一首，小键盘 6 下一首。\n"
            "任何窗口下：Ctrl+Alt+空格 播放/暂停，"
            "Ctrl+Alt+小键盘 4/6 上一首/下一首。\n"
            "只控制当前播放器，不提供歌单或常驻按钮。",
            "When Melora is focused: Space play/pause, numpad 4 previous, "
            "numpad 6 next.\nAnywhere: Ctrl+Alt+Space play/pause, "
            "Ctrl+Alt+numpad 4/6 previous/next.\nControls the current player "
            "only; no playlist or persistent buttons."))
        shortcut_note.setWordWrap(True)
        shortcut_layout.addWidget(shortcut_note)
        about_layout.addWidget(shortcut_box)

        link_box = QGroupBox(tr("项目与许可", "Project and licence"))
        link_row = QHBoxLayout(link_box)
        repo_btn = QPushButton("GitHub")
        repo_btn.setToolTip(updates.REPO_URL)
        repo_btn.clicked.connect(
            lambda checked=False: self._open_url(updates.REPO_URL))
        link_row.addWidget(repo_btn)
        release_btn = QPushButton(tr("发布页", "Releases"))
        release_btn.clicked.connect(
            lambda checked=False: self._open_url(updates.RELEASES_URL))
        link_row.addWidget(release_btn)
        link_row.addStretch(1)
        about_layout.addWidget(link_box)
        licence = QLabel(tr(
            "MIT License · 第三方组件声明见 THIRD_PARTY_NOTICES.md",
            "MIT License · third-party notices in THIRD_PARTY_NOTICES.md"))
        licence.setEnabled(False)
        licence.setWordWrap(True)
        about_layout.addWidget(licence)
        about_layout.addStretch(1)
        tabs.addTab(about_page, tr("关于", "About"))

        # ---------------- diagnostics tab ----------------
        diag_page = QWidget()
        diag_layout = QVBoxLayout(diag_page)
        diag_layout.setContentsMargins(10, 10, 10, 10)
        diag_layout.setSpacing(8)
        status_box = QGroupBox(tr("当前状态", "Current state"))
        status_layout = QVBoxLayout(status_box)
        self._diag_text = QPlainTextEdit()
        self._diag_text.setReadOnly(True)
        self._diag_text.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.NoWrap)
        self._diag_text.setMinimumHeight(250)
        self._diag_text.setStyleSheet(
            "font-family: Consolas, 'Cascadia Mono', monospace;")
        self._diag_text.setPlainText(tr(
            "切换到本页或点击“刷新状态”查看。",
            "Switch to this tab or click Refresh to load a snapshot."))
        status_layout.addWidget(self._diag_text)
        diag_row = QHBoxLayout()
        refresh_btn = QPushButton(tr("刷新状态", "Refresh"))
        refresh_btn.clicked.connect(self._refresh_diagnostics)
        diag_row.addWidget(refresh_btn)
        export_btn = QPushButton(tr("导出诊断 JSON…",
                                    "Export diagnostics JSON..."))
        export_btn.clicked.connect(self._export_diagnostics)
        diag_row.addWidget(export_btn)
        open_btn = QPushButton(tr("打开数据目录", "Open data folder"))
        open_btn.clicked.connect(self._open_data_folder)
        diag_row.addWidget(open_btn)
        diag_row.addStretch(1)
        status_layout.addLayout(diag_row)
        self._diag_status = QLabel(tr(
            "诊断只包含版本、播放器状态、配置摘要和缓存数量；"
            "不包含令牌、歌词正文或封面。",
            "Diagnostics include the version, player state, a settings "
            "summary and cache counts; never tokens, lyric text or covers."))
        self._diag_status.setWordWrap(True)
        self._diag_status.setEnabled(False)
        status_layout.addWidget(self._diag_status)
        diag_layout.addWidget(status_box)
        diag_layout.addStretch(1)
        tabs.addTab(diag_page, tr("诊断", "Diagnostics"))

        tabs.currentChanged.connect(self._tab_changed)

        root.addWidget(tabs, 1)

        self._hint = QLabel(tr(
            "滑块松开后自动保存。歌词源和延迟补偿改动立即生效并保存。",
            "Sliders save on release. Lyric-source and delay changes apply "
            "and save immediately."))
        self._hint.setWordWrap(True)
        root.addWidget(self._hint)

        self.selfcheck_done.connect(self._show_selfcheck)
        self.sources_done.connect(self._show_sources)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh)
        self._timer.start(120)
        self._refresh()

    # ---------------- lyric source settings ----------------
    def _tab_changed(self, index):
        if index == 1 and not self._auto_probed:
            self._auto_probed = True
            QTimer.singleShot(200, self._run_source_probe)
        elif index == 3:
            self._refresh_diagnostics()

    def _sources_changed(self):
        ids = [pid for pid, cb in self._source_checks.items()
               if cb.isChecked()]
        if not ids:
            self._hint.setText(tr("至少保留一个歌词来源。",
                                  "Keep at least one lyric source enabled."))
            for pid in self._source_ids:
                cb = self._source_checks.get(pid)
                if cb is not None:
                    cb.blockSignals(True)
                    cb.setChecked(True)
                    cb.blockSignals(False)
            return
        self._source_ids = ids
        if self._on_sources is not None:
            try:
                self._on_sources(ids)
            except Exception:
                pass
        self._hint.setText(tr("歌词来源已更新。", "Lyric sources updated."))

    def _run_source_probe(self):
        ids = self._source_ids or [
            pid for pid, cb in self._source_checks.items() if cb.isChecked()]
        if not ids:
            self._source_status.setText(tr("没有启用任何来源。",
                                           "No sources are enabled."))
            return
        title = str(getattr(self._owner, "_title", "") or "")
        artist = str(getattr(self._owner, "_artist", "") or "")
        duration = getattr(self._owner, "_media_duration", 0.0) or None
        self._probe_btn.setEnabled(False)
        self._source_status.setText(tr("正在检测：", "Testing: ")
                                    + ", ".join(ids))

        def work():
            try:
                import netease
                results = [netease.probe_provider(pid, title, artist, duration)
                           for pid in ids]
            except Exception as exc:
                results = [{"id": "error", "name": tr("检测失败",
                                                      "Test failed"),
                            "ok": False,
                            "message": f"{type(exc).__name__}: {exc}",
                            "seconds": 0.0}]
            try:
                self.sources_done.emit(results)
            except Exception:
                pass

        threading.Thread(target=work, daemon=True,
                         name="lyric-source-probe").start()

    def _refresh_now(self):
        if self._on_refresh is None:
            return
        try:
            self._on_refresh()
        except Exception as exc:
            self._hint.setText(tr("重新获取失败：", "Fetch failed: ") + str(exc))
            return
        self._hint.setText(tr(
            "已清除当前歌曲的失败缓存，正在重新获取歌词与封面…",
            "Cleared failed caches for the current track; fetching lyrics "
            "and cover again..."))

    def _show_sources(self, results):
        self._probe_btn.setEnabled(True)
        lines = []
        for r in results or []:
            mark = tr("可用", "OK") if r.get("ok") else tr("不可用", "Failed")
            name = r.get("name") or r.get("id") or "?"
            msg = r.get("message") or ""
            secs = r.get("seconds")
            tail = f"  ({secs}s)" if isinstance(secs, (int, float)) else ""
            lines.append(f"{name}：{mark} · {msg}{tail}")
        self._source_status.setText(
            "\n".join(lines) or tr("没有检测结果。", "No test results."))

    def _token_status_text(self):
        try:
            import netease
            ne = (tr("已配置", "set") if netease.token_configured()
                  else tr("未配置（公开搜索可用）",
                          "not set (public search works)"))
            sp = (tr("已配置", "set") if netease.spotify_token_configured()
                  else tr("未配置（自动尝试访客令牌）",
                          "not set (guest token tried)"))
            return tr("网易云令牌：", "NetEase token: ") + ne + "    " \
                + tr("Spotify 令牌：", "Spotify token: ") + sp
        except Exception:
            return tr("令牌状态：未知", "Token status: unknown")

    def _apply_token(self, kind, text):
        try:
            import netease
            if kind == "sp":
                ok = netease.save_spotify_token(text)
            else:
                ok = netease.save_token(text)
        except Exception:
            ok = False
        if ok:
            self._token_label.setText(self._token_status_text())
            self._hint.setText(tr("令牌已保存，下一次歌词获取生效。",
                                  "Token saved; it will be used on the next "
                                  "lyric fetch."))
        else:
            QMessageBox.warning(self, tr("令牌格式不对", "Invalid token"),
                                tr("请粘贴完整的令牌文本，不要包含空格。",
                                   "Paste the complete token with no spaces."))
        return ok

    def _choose_token_kind(self):
        kind, ok = QInputDialog.getItem(
            self, tr("令牌类型", "Token type"),
            tr("选择要导入的令牌：", "Choose a token type:"),
            [tr("网易云 MUSIC_U", "NetEase MUSIC_U"),
             tr("Spotify 访问令牌", "Spotify access token")], 0, False)
        if not ok:
            return ""
        return "sp" if kind.startswith("Spotify") else "ne"

    def _import_token(self):
        kind = self._choose_token_kind()
        if not kind:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, tr("选择令牌文件", "Choose token file"), "",
            tr("文本文件 (*.txt);;所有文件 (*)", "Text files (*.txt);;All files (*)"))
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                text = f.read()
        except Exception as exc:
            QMessageBox.warning(self, tr("读取失败", "Read failed"), str(exc))
            return
        self._apply_token(kind, text)

    def _paste_token(self):
        kind = self._choose_token_kind()
        if not kind:
            return
        label = (tr("Spotify 访问令牌：", "Spotify access token:")
                 if kind == "sp" else tr("MUSIC_U 令牌：", "MUSIC_U token:"))
        text, ok = QInputDialog.getText(self, tr("粘贴令牌", "Paste token"),
                                        label)
        if ok and text.strip():
            self._apply_token(kind, text)

    # ---------------- live meters ----------------
    def _refresh(self):
        vals = getattr(self._owner, "_channel_values", {}) or {}
        for item in CHANNELS:
            key = item[0]
            try:
                v = float(vals.get(key, 0.0))
            except Exception:
                v = 0.0
            v = max(0.0, min(1.0, v))
            self._bars[key].setValue(int(round(v * 100)))
        try:
            w = self._owner.widget
            fps = float(getattr(w, "fps", 0.0))
            ms = float(getattr(w, "_frame_dt", 0.0)) * 1000.0
            self._perf.setText(
                tr(f"FPS {fps:5.1f}   帧时间 {ms:5.1f} ms",
                   f"FPS {fps:5.1f}   frame {ms:5.1f} ms"))
        except Exception:
            pass

    # ---------------- gains/presets ----------------
    def _gain_changed(self, key, value):
        self._gains[key] = max(0.0, min(2.0, value / 100.0))
        self._values[key].setText(f"{self._gains[key]:.2f}")
        try:
            self._on_gains(dict(self._gains), False)
        except Exception:
            pass

    def _save(self):
        try:
            self._on_gains(dict(self._gains), True)
        except Exception:
            pass

    def _preset(self, name):
        gains = PRESETS.get(name)
        if not gains:
            return
        self._gains = dict(gains)
        for item in CHANNELS:
            key = item[0]
            s = self._sliders[key]
            s.blockSignals(True)
            s.setValue(int(round(gains[key] * 100)))
            s.blockSignals(False)
        self._save()
        pname = PRESET_NAMES.get(name)
        self._hint.setText(
            tr("已应用预设：", "Preset applied: ")
            + (tr(*pname) if pname else name))
        self._value_changed()
        self._refresh()

    def _value_changed(self):
        """Reflect saved gains in the value column immediately."""
        for item in CHANNELS:
            key = item[0]
            self._values[key].setText(f"{self._gains[key]:.2f}")

    # ---------------- device / low power ----------------
    def _latency_changed(self, value):
        try:
            if self._on_output_latency is not None:
                self._on_output_latency(int(value))
        except Exception:
            pass

    def _device_changed(self, _index):
        try:
            self._on_device(str(self._device.currentData() or ""))
        except Exception:
            pass

    def _run_selfcheck(self):
        self._check_status.setText(tr("正在运行自检…", "Running self-check..."))

        def work():
            try:
                import layer_selfcheck
                ok, summary = layer_selfcheck.run_selfcheck()
            except Exception as exc:
                ok, summary = False, (
                    tr("自检异常：", "Self-check error: ")
                    + f"{type(exc).__name__}: {exc}")
            try:
                self.selfcheck_done.emit(bool(ok), str(summary))
            except Exception:
                pass

        threading.Thread(target=work, daemon=True,
                         name="layer-selfcheck").start()

    def _show_selfcheck(self, ok, summary):
        self._check_status.setText(
            (tr("全部通过\n", "All checks passed\n") if ok
             else tr("有项目未通过\n", "Some checks failed\n")) + summary)
        self._hint.setText(tr("自检完成，当前设置未改动。",
                              "Self-check complete; settings unchanged."))

    # ---------------- about / updates / diagnostics ----------------
    def _open_url(self, url):
        try:
            if str(url or "").startswith("https://github.com/"):
                QDesktopServices.openUrl(QUrl(str(url)))
        except Exception:
            pass

    def _open_release_page(self):
        self._open_url(self._update_url or updates.RELEASES_URL)

    def _check_updates_clicked(self):
        if callable(self._on_check_updates):
            try:
                self._on_check_updates(True)
            except Exception:
                pass
        else:
            self._update_status.setText(tr(
                "无法启动检查：设置窗口没有连接主程序。",
                "Cannot start the check: settings is not connected."))

    def set_update_checking(self):
        try:
            self._update_status.setText(tr(
                "正在检查更新…", "Checking for updates..."))
        except Exception:
            pass

    def set_update_result(self, result):
        """Show the result of a manual or automatic update check."""
        result = result if isinstance(result, dict) else {}
        current = result.get("current") or melora_version.APP_VERSION
        if result.get("ok"):
            url = str(result.get("url") or "")
            if url.startswith("https://github.com/"):
                self._update_url = url
            if result.get("newer"):
                latest = result.get("latest") or ""
                self._update_status.setText(tr(
                    f"发现新版本 v{latest}（当前 v{current}）。"
                    "可以打开 Release 页面查看。",
                    f"New version v{latest} is available (current "
                    f"v{current}). Open the release page to see it."))
            else:
                self._update_status.setText(tr(
                    f"已是最新版本（v{current}）。",
                    f"You are up to date (v{current})."))
            return
        kind = result.get("error_kind") or ""
        detail = result.get("error_detail") or result.get("error") or ""
        message = tr(
            updates.describe_error(kind, detail, zh=True),
            updates.describe_error(kind, detail, zh=False))
        self._update_status.setText(tr(
            f"检查失败：{message}",
            f"Update check failed: {message}"))

    def _refresh_diagnostics(self):
        try:
            payload = (self._on_diagnostics()
                       if callable(self._on_diagnostics) else {})
            if not isinstance(payload, dict):
                payload = {}
            self._last_diag = payload
            self._diag_text.setPlainText(diagnostics.format_summary(payload))
        except Exception as exc:
            self._diag_text.setPlainText(
                tr("读取状态失败：", "Could not read state: ")
                + f"{type(exc).__name__}: {exc}")

    def _export_diagnostics(self):
        try:
            payload = (self._on_diagnostics()
                       if callable(self._on_diagnostics) else {})
            if not isinstance(payload, dict):
                payload = {}
            self._last_diag = payload
            self._diag_text.setPlainText(diagnostics.format_summary(payload))
        except Exception as exc:
            QMessageBox.warning(
                self, tr("导出失败", "Export failed"),
                f"{type(exc).__name__}: {exc}")
            return
        stamp = time.strftime("%Y%m%d_%H%M%S")
        default = os.path.join(
            os.path.expanduser("~"), f"melora_diagnostics_{stamp}.json")
        path, _selected = QFileDialog.getSaveFileName(
            self, tr("保存诊断 JSON", "Save diagnostics JSON"), default,
            "JSON (*.json);;All files (*)")
        if not path:
            return
        try:
            saved = diagnostics.save_json(payload, path)
            self._diag_status.setText(tr(f"已导出：{saved}",
                                         f"Saved: {saved}"))
            QMessageBox.information(
                self, tr("已导出诊断", "Diagnostics saved"), saved)
        except Exception as exc:
            QMessageBox.warning(
                self, tr("导出失败", "Export failed"),
                f"{type(exc).__name__}: {exc}")

    def _open_data_folder(self):
        if callable(self._on_open_data_dir):
            try:
                self._on_open_data_dir()
                return
            except Exception:
                pass
        try:
            QDesktopServices.openUrl(QUrl.fromLocalFile(
                os.path.dirname(os.path.abspath(__file__))))
        except Exception:
            pass
