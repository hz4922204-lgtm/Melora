# 更新记录

## v1.1.1 — 2026-12-30

**我的当前状态：v1.1.1 可用。我在 Windows 10 22H2（Build 19045）64 位上验证过；没有做代码签名；Windows 11 / 多屏混合 DPI 仍未实测。**

### 这一版我改了什么

- 新增全局输出延迟补偿。设置 → 调音 → 歌词同步新增“全局输出延迟补偿”，范围 −1000 到 +1000 ms，正值让歌词延后、负值让歌词提前；只移动歌词时钟，不改变音频。存入 `viz_config.json` 的 `output_latency_ms`（缺省 0，加载时限制范围），对所有歌曲生效；每首歌的 `L` / `+` / `-` 偏移仍与它叠加。新增 `tests/test_sync_settings.py` 覆盖范围限制、显示位置叠加、配置保存和 `L` 锚定。
- 修复 `L` 对当前句的锚定：现在把当前句的起点设为按下时的显示位置（减去全局延迟补偿）；以前已有偏移时使用的是 `+=`，反复按 `L` 会继续向前漂移。`0` 仍只清零当前歌曲的偏移。
- 酷狗窗口隐藏/最小化：`_find_kugou_window()` 不再要求 `IsWindowVisible`，优先可见且未最小化的窗口，其次接受隐藏窗口，并用正常窗口位置判断窗口；隐藏窗口的 UIA Slider 仍然可读。这样 Melora 启动时酷狗已经隐藏到托盘，或运行中才隐藏，都能继续取到真实位置并检测暂停/跳转；窗口销毁或 UIA 不可用时仍回退到最后位置加单调时钟。
- QQ 窗口回退：`_find_qq_window()` 不再要求窗口可见，使用 `GetWindowPlacement` 的正常矩形识别最小化/隐藏的 QQ 主窗口（最小化时 `GetWindowRect` 是 −32000 附近的 160×28 小矩形）；`_qq_loop()` 在 UIA 窗口矩形为 0×0 时跳过“底部 40%”的坐标过滤，改用两个时间标签的时钟格式配对。仍为秒级精度；SMTC 时间轴可用时不受影响。
- 新增 `tests/test_window_discovery.py` 覆盖隐藏酷狗窗口、可见窗口优先、排除桌面歌词、QQ 最小化/隐藏窗口与过小辅助窗口。

### 实测与验证（2026-12-29，发布前）

- `python -m unittest discover -s tests`：**37 项全部通过**（原 23 项 + 新增 14 项）。`layer_selfcheck.py` 6/6 通过；`native/verify_native.py` 通过。
- 网易云真实播放联调（真实 Melora 窗口 + 真实鼠标，曲目《DAY BY DAY (Japanese ver.)》，歌词 56 行）：
  - 播放中拖到 147.8s：应用在 0.13s 内收到 `seek_seq=1`，位置时钟跳到 147.801s；0.15s 后歌词行从 0 跳到 37。
  - 暂停：约 1.3s 后 `playing=False`，位置冻结在 154.268s。
  - 暂停中拖到 59.34s：0.59s 内 `seek_seq=3`，位置变 59.338s；0.61s 后歌词行 38 → 12；随后 `seek_seq=4` 完成稳定。
  - 恢复：0.78s 后 `playing=True`，位置从 59.338s 继续推进到 69.177s，歌词行 12 → 15。
  - 全程 2054 个采样，无 `seek` 丢失、无累计偏移；记录的 `output_latency_ms=200` 在所有采样里都满足 `显示位置 = _pos_sec + 单曲偏移 − 0.2`（2054/2054）。
- 酷狗真实播放：播放中最小化（`IsIconic=1`）时 UIA 仍可读；隐藏到托盘（`IsWindowVisible=0`）后从一个新启动的采样进程仍能读到位置并持续前进（`_find_kugou_window` 返回隐藏窗口）。修复前同样场景返回 0 / `None`。
- QQ 真实播放（本地《晴天》）：最小化与隐藏到托盘后，从新启动的采样进程都能读到 `mm:ss` 标签并推断播放（需要两次前进）；修复前最小化/隐藏时返回 0 / `None`。
- 设置面板实机验证：打开真实 Melora 设置，延迟补偿初始从临时配置读成 200 ms；把控件改到 350 ms 后，主窗口 `_output_latency_ms` 与 `viz_config.json` 同步为 350；500×700 面板完整显示新控件（`_audit/tuner_latency.png`）。测试后已恢复并删除临时配置。
- 安装器与安装版实机验证（2026-12-30）：`Melora-Setup.exe` 静默覆盖本机 v1.1.0，退出码 0；“应用和功能”显示 `Melora 1.1.1`；`viz_config.json`、`lyric_offsets.json`、`网易云API.txt` 的 SHA-256 与升级前一致，745 个 `lrc_cache` 文件全部保留；安装后的 `Melora.exe --gl` 启动出可见的 1280×720 窗口、正常渲染当前歌曲并干净退出，`melora_crash.log` 仍为 0 字节。

### 这一版没有解决的问题

- 酷我 9.6.0.0 暂停时拖动进度条，PlayerCore 仍要恢复播放后才写入新位置；未找到可靠的只读替代来源。
- QQ 的窗口回退仍是秒级精度；QQ 当前版本未暴露 UIA 进度滑块，无法提升到亚秒。
- 网易云特征码仍只对 3.1.45.205680 验证；Windows 11 / 多屏混合 DPI 仍未实测；程序仍未做代码签名。

### English summary

I released Melora v1.1.1. This release adds a global output-delay compensation in Settings → Tuner → Lyric sync (-1000 to +1000 ms; positive delays the lyrics, negative advances them; it shifts only the lyric clock and never the audio; stored as `output_latency_ms` in `viz_config.json` and stacked with each song's `L` / `+` / `-` offset). I fixed `L` anchoring so that it sets the current line's start to the moment it is pressed instead of drifting ahead on repeated presses, and `0` still clears only the per-song offset.

KuGou's read-only UIA progress slider now remains readable while its main window is minimised or hidden to the tray, including from a fresh Melora start while KuGou is already hidden, and falls back to the last position plus the monotonic clock when the window is gone or UIA is unavailable. QQ Music's window time-label fallback now also works while the window is minimised or hidden, still at second resolution and still behind SMTC when SMTC has a usable timeline.

Verification: 37 offline tests pass (23 existing plus 14 new), `layer_selfcheck.py` passes 6/6 and the native framing check passes. I drove a live Melora window with real mouse input on NetEase Cloud Music (`DAY BY DAY (Japanese ver.)`, 56 real lyric lines): a seek while playing re-anchored the clock in 0.13 s and the lyric line jumped from 0 to 37 in 0.15 s; pause, paused seek and resume all re-anchored as expected, and a 200 ms global delay matched all 2054 recorded samples. KuGou and QQ hidden/minimised windows were verified from fresh sampler processes. A clean install of the v1.1.1 installer was verified over v1.1.0 with settings, caches and per-song offsets retained.

Still open: Kuwo 9.6.0.0 only writes a paused seek to PlayerCore after playback resumes; QQ's window fallback stays at second resolution because its current build exposes no UIA progress slider; the NetEase signature is verified only on 3.1.45.205680; Windows 11 and mixed-DPI multi-monitor setups have not been re-tested on this machine; builds remain unsigned.

## v1.1.0 — 2026-12-28

**我的当前状态：v1.1.0 可用。我在 Windows 10 22H2（Build 19045）64 位上验证过；没有做代码签名；显示修复另有一份合并前的 Windows 11 单屏 150% 验证记录，我没有在 Windows 11 上单独复测。**

### 本轮修改

- 合入并复测全屏和竖屏封面修复：顶栏 `FULL` 改用 Qt 原生全屏并覆盖任务栏，鼠标穿透切换后仍保持全屏，退出时恢复原来的窗口位置和大小；竖屏与方形窗口的专辑封面缩小并移到右上方，横屏保留原布局并限制边缘摆动时的最大尺寸。新增 `tests/test_display.py` 回归测试。
- 新增网易云只读引擎时钟：本机网易云 3.1.45.205680 实测不提供可用 SMTC 时间轴（暂停时没有 SMTC 会话），现在通过 `cloudmusic.dll` 中唯一的写入特征定位播放时间变量，只用 `ReadProcessMemory` 读取，不写入进程、不注入；特征不唯一、权限不足或版本不含该特征时自动回退到原来的窗口标题加单调时钟。
- 修复歌词晚到时的对齐：歌词从网络返回后强制按最新播放位置重新对齐；播放进度样本的年龄按完整 2 秒新鲜窗口外推，修复旧实现超过 1.5 秒后最多少算 0.5 秒的问题；暂停后恢复播放也会在首个新鲜样本处立即对齐。
- 加快亚秒级相位修正：误差修正速度从每秒 1.1 倍提升到每秒 3 倍，残留死区从 80 ms 收紧到 50 ms，避免 API 更新慢时歌词持续落后。
- 网易云本地采样复用暂停/恢复/拖动跳转识别，位置跳变通过 `seek_seq` 立即传给歌词时钟。新增 `tests/test_lyric_clock.py` 和 `tests/test_netease_clock.py`。
- QQ、酷狗、酷我同步补齐：QQ 22.22 播放时优先用 SMTC 有效时间轴（实测 `0.181s / 269.009s`，播放状态 `4`、暂停状态 `5`），时间轴缺失时回退到可见窗口的 `mm:ss` 时间标签并继续使用 SMTC 的播放状态；酷狗 20.1.71.28046 改用 UIA 控件类型过滤，看到可见主窗口的“进度” Slider 就采用并优先于无效的 SMTC 时间轴（实测 `131.99 / 220.23`，播放推进）；酷我 9.6.0.0_W1 继续用 PlayerCore 只读位置（实测 `10.3s → 81.88s`，`playing=True`）。
- 修复多播放器抢会话：原先后台暂停的 QQ SMTC 会遮住正在播放的酷我/网易云等本地时钟。现在正在播放的 SMTC 优先，其次是正在推进的本地时钟和对应播放器窗口；只有暂停的 SMTC 时才会回退到它。本地时钟停止推进后自动交还 SMTC；隐藏到托盘的本地播放器会复用最后一次标题元数据。本地进程发现统一改为 Toolhelp 快照，首次挂载时网易云/酷我约 0.2s、QQ 窗口回退约 1.3s、酷狗 UIA 约 1.6s（原来酷狗首次约 4.5s）。
- 新增 `tests/test_player_sync.py`，覆盖 QQ 时间标签解析、QQ 缺失时间轴回退、酷狗 UIA 优先以及多播放器选择。

### English summary

I merged and verified the fullscreen and album-cover fixes: native fullscreen now covers the taskbar, click-through keeps fullscreen, and exiting restores the original window geometry; portrait and square windows keep the cover inside the frame while widescreen placement stays intact.

I released Melora v1.1.0 with a reworked lyric clock and local clock fallbacks for NetEase, QQ Music, Kugou and Kuwo. For NetEase, Melora reads the engine playback clock with a read-only signature scan of `cloudmusic.dll` when SMTC has no usable timeline (verified on 3.1.45.205680). The process is never written to or injected; if the signature is missing, ambiguous or access is denied, the existing window-title and monotonic-clock fallback stays in use. Late lyric responses re-anchor the clock, the full age of a position sample (up to the two-second freshness window) is extrapolated, playback resumes re-anchor immediately, and sub-second phase errors converge faster with a 50 ms deadband. Regression tests cover the display fixes, lyric-clock anchoring and the NetEase fallback.

I also verified the other supported local clocks on this machine: QQ Music 22.22 supplies a valid SMTC position/duration while playing and has a visible time-label fallback if a build omits the timeline; KuGou 20.1.71.28046 exposes its visible progress Slider through UI Automation while its SMTC timeline stays at zero; Kuwo 9.6.0.0_W1 advances through the existing read-only PlayerCore clock. A paused SMTC session left open in another player can no longer hide a local player that is actually playing (for example, QQ paused in the background while Kuwo is playing). Local process discovery now uses a Toolhelp snapshot, cutting first-sample latency for NetEase/Kuwo, QQ and KuGou.

## v1.0.2 — 2026-12-27

**我的当前状态：v1.0.2 可用。我在 Windows 10 22H2（Build 19045）64 位上验证过；没有做代码签名；我还没有在 Windows 11 上单独测试。**

### 本轮修改

- 新增 `native/gl_fast.c`：把 OpenGL 星河的逐帧顶点缓冲计算编译为原生代码，使用 OpenMP 多线程；缺少 DLL 或加载失败时自动回落到原 Python 路径。
- 原样保留画面公式、粒子数量、颜色、投影、图层隔离、着色器和 HUD/UI；顶点缓冲对照最大误差约 `3.4e-5`。
- 64 段频谱能量改为按唯一 FFT 区间向量化计算，onset 统计和标量裁剪去掉小块 NumPy 分配；音频分析从约 `1.77 ms` 降到 `0.55 ms`。
- 原生构帧默认使用 3 个 OpenMP 工作线程（可用 `MELORA_NATIVE_THREADS` 覆盖），避免多线程在整机高负载下互相争抢；本机高负载采样帧间隔中位 `16.4 ms`、均值 `16.3 ms`、p95 `18.7 ms`，构帧中位约 `3.1 ms`。
- 新增单实例保护：重复点击快捷方式只唤醒已运行窗口，不再启动第二个 OpenMP/音频实例。
- 修复启动阶段偶发退出：串行化后台 SMTC/WinRT 轮询，只在真实 SMTC 会话抓取封面；未运行时不再导入 pywinauto/pythonwin/MFC；将播放器监听延后到主窗口创建后，并写入崩溃诊断日志。
- 修复设置 / 调音台窗口关闭后无法再次打开：`import tuner` 原本写在“首次创建”分支里，使 `tuner` 成为局部变量；第二次打开时触发 `UnboundLocalError`，又被 `except Exception: pass` 静默吞掉。现在复用同一个设置窗口，关闭后可再次打开，隐藏/显示切换正常。

### English summary

I released Melora v1.0.2 with a native C/OpenMP galaxy frame builder (three workers by default), a vectorized audio-analysis path, a single-instance guard, and more stable startup polling. The settings panel now reopens correctly after being closed. The OpenGL-only visuals, shaders, particle counts, animation curves and HUD/UI layout stay unchanged. The Windows package is still built with PyInstaller and the per-user Inno Setup installer.

## v1.0.1 — 2026-12-23

**我的当前状态：v1.0.1 可用。我在 Windows 10 22H2（Build 19045）64 位上验证过；没有做代码签名；我还没有在 Windows 11 上单独测试。**

### 本轮修改

- 我移除了旧版 CPU/QPainter 画面；Melora 只保留 OpenGL 星河渲染。
- 启动脚本和快捷方式不再自动切换到 CPU 模式；从源码启动不再创建或覆盖快捷方式。
- 我删除了 `visualizer.py` 和 `make_shortcut.vbs`。
- 安装器改用 Inno Setup 6.7.4：按当前用户安装、关闭占用进程、创建桌面/开始菜单快捷方式、写入 Windows 卸载项；升级保留本地数据，卸载时可选择删除本地数据。

### English summary

I released Melora v1.0.1 with the OpenGL galaxy as the only visualizer. I removed the CPU/QPainter fallback, `visualizer.py` and `make_shortcut.vbs`; launchers stay on GPU and source runs no longer create shortcuts. The installer now uses Inno Setup 6.7.4, installs per user, creates Desktop and Start Menu shortcuts, registers an uninstall entry, closes a running instance, preserves local data on upgrade and offers to remove it on uninstall.

## v1.0.0 — 2026-12-22

**我的当前状态：v1.0.0 可用。我在 Windows 10 22H2（Build 19045）64 位上验证过；没有做代码签名；我还没有在 Windows 11 上单独测试。**

### 本轮新增

- 歌词时钟识别暂停/恢复；本地兜底采样额外记录跳转序号 `seek_seq`，播放中拖动进度条后立即重新对齐。
- 酷狗：UI Automation 只读进度条；酷我：`PlayerCore.dll` 只读位置读取（限定 `9.6.0.0_*`）。
- 封面补充酷狗 `union_cover` 与酷我 `artistpicserver` 来源；封面竞速等待上限 15 秒。
- 一键重取当前歌曲歌词和封面：`R`、托盘菜单、设置页按钮。
- 切换歌曲时立即显示占位封面，真实封面到达后替换。

### 修复

- 修复歌词缓存写入时清空封面字段的竞态。
- 修复酷狗窗口标题中“歌手 - 歌名”顺序和常见前后缀解析。
- 修复暂停/拖动后歌词时钟等待两次轮询才对齐的问题。
- 安装器覆盖更新时先结束旧启动器，再替换文件；替换后等待 GPU 上下文释放再重新启动。

### 我实测过的范围

- 网易云音乐 3.1.45：SMTC 标题、歌手、状态、位置、时长；这条链路我之前验证过，这一版没有重新跑播放测试。
- QQ 音乐 22.22：SMTC 标题、歌手、状态、位置、时长。
- 酷狗 20.1.71：SMTC 标题/封面 + UIA 进度时间轴。
- 酷我 9.6.0.0_W1：窗口标题 + PlayerCore 位置；暂停/恢复、播放中拖动进度条、本地文件均验证。
- 打包版探针：播放中拖动后 `seek_seq` 递增，暂停后 `playing=false` 且位置停止。
- Spotify 1.3.14.3042、Amazon Music 9.4.0.2386、Apple Music 1.1795.14597.0：我已安装并接入，但实际播放要登录对应账号；我目前没有登录后的播放实测数据。

### 已知限制

- 酷我 9.6.0.0 在暂停状态拖动进度条时，PlayerCore 中的新位置要到恢复播放才写入；歌词会在恢复时同步到新位置。
- 酷狗主窗口最小化后 UIA 不提供进度滑块；最小化期间拖动进度条，恢复窗口后重新校准。
- 独立版构建未签名，新系统首次运行可能出现 SmartScreen 提示。

### English summary

I built Melora v1.0.0 as a Windows desktop music visualizer with GPU particle rendering, synced lyrics, cover-derived colour and read-only local fallbacks for KuGou and Kuwo. This build adds pause/resume and seek detection for the lyric clock, explicit seek re-anchoring, extra cover providers and one-key lyric/cover refetch. I verified it on Windows 10 22H2 with NetEase Cloud Music 3.1.45, QQ Music 22.22, Kugou 20.1.71 and Kuwo 9.6.0.0_W1. I installed Spotify, Amazon Music and Apple Music and wired up their matching paths, but I do not have post-login playback results for them yet.
