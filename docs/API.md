# Melora：播放器读取与歌词/封面接口说明

本文记录 Melora 当前实际使用的读取链路、第三方接口，以及无法从播放器本身稳定获得数据时的替代办法。接口属于第三方服务，可能限流、改版、要求登录或按地区下架；请以实际返回为准。

## 1. 一键重取

当前歌曲已有歌词或封面后，仍可强制重新获取两者：

- 在主窗口按 `R`。
- 打开 `SET`，在“歌词源”页点击“重新获取当前歌词/封面”。
- 托盘菜单选择“重新获取歌词/封面 (R)”。

它会清除当前歌曲的歌词、封面和失败记忆缓存，然后在后台分别请求歌词与封面。封面只查询当前播放器对应的曲库；都没找到时会保留程序生成的占位封面。没有歌曲时按键会给出提示。

`+` / `-` 调当前歌曲的歌词偏移，`L` 把当前句的起点对齐到此刻，`0` 清零当前歌曲的偏移。设置 → 调音 → 歌词同步里的“全局输出延迟补偿”保存在 `viz_config.json` 的 `output_latency_ms`（−1000 到 +1000 ms，默认 0），正值让歌词延后、负值让歌词提前；它只移动歌词时钟，不改变音频，并与每首歌的偏移叠加。`L` 锚定时会把全局延迟一起算进去，反复按不会继续漂移。

诊断当前状态（不出窗口，采样 10 秒后写文件）：

```powershell
Melora.exe --probe current_state.json
```

JSON 包含 `time`、`version`、`platform`、`base_dir`，以及 `smtc`（播放器会话、选择结果）和 `local.kugou`、`local.kuwo`、`local.netease`、`local.qq`（UIA / PlayerCore / `cloudmusic.dll` 只读采样）。另外有 `config`（增益、设备、低功耗、延迟、歌词源、录屏分辨率与声音开关摘要）、`tokens`（只有是否已配置的布尔值）、`ui`（`--probe` 时为空对象，GUI 导出时是窗口状态）和 `extra`（例如歌词缓存文件数；GUI 导出另有 `recording` 状态）。本地采样里的 `seek_seq` 是“跳转序号”：播放器进度发生正常播放无法解释的变化时递增，主程序据此立即重新对齐歌词时钟，不再等待两次轮询。调试独立版时不需要额外的控制台构建。

### 媒体快捷键与诊断导出（v1.2.0）

窗口聚焦时 `Space` 播放/暂停、小键盘 `4` / `6` 上一首/下一首；任何窗口下 `Ctrl+Alt+Space`、`Ctrl+Alt+小键盘 4` / `6` 使用同一组动作。主程序不调用播放器私有接口：`smtc_state.control(action)` 先按当前曲目、播放器和播放状态选择匹配的 SMTC 会话，再调用 `try_toggle_play_pause_async` / `try_skip_next_async` / `try_skip_previous_async`。如果系统里**没有任何 SMTC 会话**（本机网易云 3.1.45 实测如此），或者有会话但都不匹配当前曲目、且没有其它会话正在播放，就回退到 `VK_MEDIA_PLAY_PAUSE` / `VK_MEDIA_NEXT_TRACK` / `VK_MEDIA_PREV_TRACK`；匹配不到当前曲目、且另一个会话正在播放时不会猜测或发送媒体键，避免误控别的播放器。实测 QQ 后台暂停（有会话）时媒体键仍到达正在播放的网易云，QQ 保持暂停。小键盘 NumLock 关闭时，全局和窗口内都会同时识别 `VK_LEFT` / `VK_RIGHT`（或 Qt 的小键盘左右键）。

设置 → 诊断 使用 `diagnostics.collect_diagnostics` 生成与 `--probe` 相同的结构，并可用 `diagnostics.save_json` 导出；`sanitize()` 会把 `art` 等字节替换为长度标记、截断过长字符串并丢弃名字含 token / password / secret 的键。令牌字段只有布尔值；歌词正文和封面不会被写入诊断文件。

### 内置录屏（v1.2.2，v1.2.3 修复节奏）

主窗口用 `Ctrl+Alt+R`（`VK_R`，Ctrl+Alt 组合，边沿触发，75 ms 轮询）调用 `recorder.ScreenRecorder` 开始/停止；设置 → 录屏 的开始/停止按钮走同一个 `_toggle_recording()`。窗口内按 `R` 仍只重取歌词/封面，带 Ctrl+Alt 时不会触发。

- **录制范围**：只录 Melora 的主窗口（`ScreenRecorder(hwnd=...)`）。`_start_capture()` 用 `windows-capture` 的 `WindowsCapture(cursor_capture=False, window_hwnd=self.hwnd)` 做 Windows Graphics Capture 窗口捕获；`monitor_for_window()` 仍保留给旧调用/诊断，但采集不使用显示器索引。桌面、其它软件、鼠标指针不会入画；窗口被别的窗口遮挡、鼠标停在窗口上也仍然只录 Melora。录制尺寸取主窗口的物理像素宽高（`self.width() * devicePixelRatioF()`），窗口化默认 1280×720，全屏按 1920×1080 屏幕。
- **歌词 HUD 合成**：歌词 HUD 是独立的置顶透明窗口，WGC 窗口捕获抓不到它（尝试把 HUD 当作捕获项会报 `Failed to convert item to GraphicsCaptureItem`）。录制中主窗口的 `_push_rec_overlay()` 每 33 ms 调 `hud.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)`，按 HUD 与主窗口的逻辑几何算出归一化矩形，把预乘 BGRA 数组和矩形交给 `ScreenRecorder.set_overlay()`；`_encode_loop()` 在 `av.VideoFrame.from_ndarray` 之前用 `_composite_overlay()` 把 HUD 按输出分辨率缩放并 alpha 合成到捕获帧的副本上（不修改共享捕获帧，尾帧补齐复用已合成帧）。HUD 不可见时 `clear_overlay()`。所以录出的视频包含可视化、顶栏、歌词、当前歌曲和进度条，但没有任何桌面/其它软件内容。不要把 HUD 改成整屏捕获或试图把 HUD 窗口直接纳入窗口捕获。
- **画面**：`windows-capture` 走 Windows Graphics Capture；回调只保留最新帧（最多约 40 Hz 复制一次），独立编码线程取最新帧、缩放到目标分辨率（PyAV `reformat`，保持比例、宽高取偶），libx264 `ultrafast`、CRF 21、`zerolatency`、YUV420P。
- **节奏（v1.2.3）**：v1.2.2 的 `_composite_overlay()` 用 float32 整块混合，实测 21–24 ms/帧；编码线程只能产出 20–25 帧/秒，但 PTS 按帧序号递增、时间轴固定 30 fps，所以星环被放慢到约 0.7–0.8 倍速；停止时又把最后一帧补齐到实际时长，形成 1–3 秒的冻结尾巴。现在 `_composite_overlay()` 只混合 alpha>0 的 HUD 像素（约 7.9% 非透明），用 uint16 整数运算 `rgb + (under*(255-alpha)+127)//255`，实测约 4–5 ms/帧（与原实现最大差 1 个色阶）。`_encode_loop()` 的 PTS 改为 `_frame_slot(now - t0, fps)`（真实墙钟槽）；编码落后时跳过错过的时隙，视频保持真实时间但掉帧。停止时 `_tail_pad_end()` 只补齐最后一帧到停止时刻的小缺口，上限 0.4 秒（`max_seconds=0.4`）；`duration`、`elapsed()` 和 `_result()` 以最后 PTS 为准，不再用编码帧数推断。窗口化 1280×720 实测稳定 30 fps；全屏 1080p→720p 约 26 fps（跳时隙，真实时间，无冻结尾巴）。全窗口品红遮挡 + 鼠标覆盖时 WGC 仍以 30–44 帧/秒交付窗口帧（捕获不是瓶颈）。
- **系统声音**：SoundCard 的 WASAPI 回环（与可视化音频捕获相同的输出设备选择；`audio_device` 为空时用默认扬声器）由独立线程录制；音频在视频时钟前先起跑，启动阶段的预卷按估算的块时间戳裁掉。每个块编码为 AAC（48 kHz 立体声，160 kbps）写入边车 MP4。
- **保存**：停止时只把 H.264 与 AAC 两条流按 PTS 交错复制进最终 MP4（`mux_recordings`，不重新编码），临时文件名以点开头（`.<名字>.video.tmp.mp4` / `.audio.tmp.mp4` / `.mux.tmp.mp4`），成功后原子替换，失败或异常会清理。默认保存到 `%USERPROFILE%\Videos`，文件名 `Melora_YYYY-MM-DD_HH-MM-SS.mp4`，同秒重名加 `_2`；目录不存在则在首次录制前创建；可用空间低于 150 MB 时拒绝开始。
- **配置**：`viz_config.json` 的 `record_dir`、`record_resolution`（`source` 或目标高度字符串如 `720`）、`record_audio` 不变。分辨率只接受 2160/1440/1080/720/480，且高于当前窗口时按 `source` 处理；下拉框只列出低于当前窗口高度的档位，首项为“跟随窗口（宽×高）”。设置更改立即保存；录制中设置页锁定。
- **提示浮层**：`RecordingIndicator` 为置顶、鼠标穿透、不抢焦点的 `Tool` 窗口；不使用 `WA_TranslucentBackground`，而是不透明绘制 + **Win32 原生圆角窗口区域**（`CreateRoundRectRgn` + `SetWindowRgn`，按设备像素比换算），显示后调用 `SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE=0x11)`。不要改回 Qt `QBitmap`/`QRegion` 蒙版：它在当前 PyQt6 下没有真正裁切这个工具窗口，窗口保持矩形并会露出默认浅色窗口底，在提示条外形成一圈方形白框（已修复并加截图/`GetWindowRgn` 防回归）。窗口捕获本来就不含这个独立窗口；`WDA=0x11` 仍保留为整屏捕获场景的第二道保险，录屏提示始终显示，不再有“WDA 失败就隐藏提示”的降级路径。浮层定位在屏幕可用区域顶部居中，距可用区域顶部 18 px；内容按 `i18n` 显示中文/英文。
- **状态机**：`idle → starting → recording → stopping → idle`；`starting`/`stopping` 期间重复按快捷键会被忽略。`_rec_watchdog` 每 300 ms 检查采集/编码是否意外结束，是则自动进入保存。录制中关闭窗口会忽略第一次关闭并先保存，保存完成后再关闭；关闭期间启动失败也会正常收尾。
- **设置面板**：录制开始时自动隐藏，保存完成或启动失败后恢复（沿用原有 UX；窗口捕获本来就不会包含这个独立窗口，无需靠隐藏来防入画）。
- **依赖 / 冻结版打包**：`windows-capture>=2.0,<3`、`av>=19,<20`。`installer/hooks/hook-av.py` 只收集 PyAV 编译后的 `.pyd`、`__init__.py`/`about.py` 与 `av.libs` 数据，绕开 contrib 钩子分析 PyAV 的 Cython `.py` 源码时拉进来的 Cython、IPython、Matplotlib、Pandas、SQLAlchemy 等约 220 MB 无关包；`av.libs` 只作为数据保留一份（不再既 binary 又 data 导致约 90 MB 重复 DLL）。`cv2` 被排除，`recorder._load_windows_capture()` 在它缺失时安装一个只有 `imwrite` 的 stub（windows-capture 仅在 `save_as_image` 辅助函数里用到它）。v1.2.2 冻结版 252.2 MB / 947 文件（v1.2.1 为 248.5 MB / 932 文件，v1.2.0 为 184.8 MB）。PyAV/FFmpeg 与 windows-capture 的许可证见 `THIRD_PARTY_NOTICES.md`。
- **测试**：`tests/test_recorder.py` 覆盖纯函数（路径、分辨率、命名、时长格式）、“跟随窗口”、墙钟帧槽、尾部补齐上限与透明像素、HUD alpha 合成（不修改捕获帧）与缩放、H.264+AAC 合并、配置持久化和诊断摘要；`tests/test_cover_alignment.py` 覆盖曲库映射、单曲库查询、按曲库缓存隔离、无源不猜、清理、过期结果拒绝和标签保留。真实窗口的封面来源、窗口录屏、遮挡/光标排除、HUD 合成、全屏 720p、480p 关窗保存由 `_audit/live_v123_check.py` 实机验证（41 项，含逐帧运动/冻结段/PTS 节奏）；`_audit/rec_pacing_probe.py` 记录编码事件、内容捕获时间与 PTS 的对照；PyInstaller 冻结版和安装版由 `_audit/window_recording_check.py frozen|installed` 验证（见第 5 节）。

## 2. 播放器读取链路

| 播放器 | Windows SMTC | 补充读取 | 能得到的播放信息 | 说明 |
| --- | --- | --- | --- | --- |
| 网易云音乐 | 部分版本不提供，或时间轴不可用 | **窗口标题 + `cloudmusic.dll` 只读引擎时钟** | 标题、歌手、位置、播放/暂停；时长可由歌词缓存补全 | 本机 3.1.45.205680 暂停时没有 SMTC 会话；只读特征扫描，不写入进程、不注入；特征失效自动回退 |
| QQ 音乐 | 提供 | 窗口标题兜底；**SMTC 时间轴缺失时读窗口时间标签** | 标题、歌手、状态、位置、时长、封面 | 22.22 实测播放时 SMTC 给出有效位置/时长；时间轴缺失时回退到窗口的 `mm:ss` 标签；窗口最小化或隐藏时也能读（2026-12-29 实测） |
| 酷狗音乐 | 提供（状态/封面，时间轴常为 0:00） | **UI Automation 进度条**；窗口标题兜底 | 标题、歌手、状态、封面；UIA 补充位置与时长 | 本机 20.1.71.28046 实测主窗口有“进度” Slider；UIA 新鲜时优先于 SMTC 时间轴；窗口最小化或隐藏到托盘后仍可读（2026-12-29 实测） |
| 酷我音乐 | 9.6.0.0 未提供 | **窗口标题 + PlayerCore 内存只读** | 标题、歌手、位置、时长、播放/暂停 | 版本限定 `9.6.0.0_*`；只读取 `KwService.exe` 中 `PlayerCore.dll` 的已导出对象；不写入进程；暂停时拖动进度条的位置变化要等恢复播放后才写入 PlayerCore |
| iTunes | 播放时通常提供 | 窗口标题兜底 | 标题、歌手、状态、位置、时长、封面 | 传统 iTunes 仍可作为 Apple Music 目录入口 |
| Spotify | 播放时提供 | 窗口标题兜底 | 标题、歌手、状态、位置、时长、封面 | 需要登录并实际播放；歌词 API 需要访问令牌，失败时回退 LRCLIB |
| Apple Music | 播放时提供 | 窗口标题兜底 | 标题、歌手、状态、位置、时长、封面 | Windows 版同样需要登录 Apple ID 后才能播放 |
| Amazon Music | 播放时提供 | 窗口标题兜底 | 标题、歌手、状态、位置、时长、封面 | 官方没有公开歌词 API；使用 LRCLIB 回退 |

SMTC 来自 `Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager`。它提供的 `title`、`artist`、`playback_status`、时间轴和 `thumbnail` 是首选来源；只有时间轴有效（有时长、有更新时间）时才用它校准歌词时钟。网易云不提供可用时间轴时，改用下文只读引擎时钟；歌词在歌曲进行到一半才开始显示时，会按当前最新位置重新对齐，而不是从 0 秒开始播放。

Melora 同时打开多个播放器时，后台暂停的 SMTC 会话（例如一直开着的 QQ 音乐）不会遮住正在播放的本地时钟。选择顺序是：正在播放的 SMTC 会话 → 正在推进的本地时钟（网易云/酷狗/酷我/QQ 窗口回退）对应的播放器窗口 → 其它 SMTC 或窗口候选。本地时钟不再推进时自动交还 SMTC；曾播放过的本地播放器隐藏到托盘时，会复用最后一次的标题/歌手元数据并继续本地位置时钟。多个本地播放器同时在播时优先保持当前播放器。正在播放的 SMTC 会话仍优先于本地时钟，因为它通常精度更高。

### QQ 音乐：SMTC 时间轴与窗口时间标签

QQ 音乐 22.22 本机实测：播放时 SMTC 会话状态为 `4`（Playing），位置和时长随播放更新（采样到 `0.181s / 269.009s`）；暂停后状态为 `5`（Paused），位置停在 `69.93s`，时间轴保留。Melora 优先使用 SMTC 的毫秒级位置。

若某个构建的 SMTC 只有标题/播放状态、时间轴为 0 或缺失，Melora 从 QQ 主窗口缓存底部两个 `Text` 时间标签（`mm:ss`，也支持 `hh:mm:ss`），分别作为当前位置和总时长。标签每秒才更新一次，所以没有 SMTC 状态时，3 秒内两次位置前进判为播放、2.2 秒没有前进判为暂停，大跳变作为 seek 并保留当前播放状态。该回退只在 SMTC 时间轴不可用时启用；SMTC 的播放状态仍优先，所以暂停/继续不会被标签刷新拖慢。窗口最小化或隐藏到托盘时 UIA 仍能读到这些标签；`_find_qq_window()` 用 `GetWindowPlacement` 的正常窗口矩形识别窗口（最小化时 `GetWindowRect` 只有 −32000 附近的 160×28 小矩形），`_qq_loop()` 在 UIA 窗口矩形为 0×0 时跳过“底部 40%”的坐标过滤。若 UIA 不可用或窗口不存在，仍回退到 SMTC 或窗口标题 + 单调时钟。

### 酷狗：UI Automation 进度条

酷狗 20.1.x 的主窗口类名是 `kugou_ui`。窗口内有一个名字为“进度”的 `Slider` 控件，`RangeValue` 的范围和值都是 1/100 秒。本机 20.1.71.28046 实测主窗口仍有这个 Slider（进度值 `131.99s`、总长 `220.23s`），而播放时 SMTC 时间轴仍是 `0/0`。Melora 在后台线程中只按 UIA 控件类型筛选 Slider，再取“最宽的可视 Slider”，因此不依赖界面语言；音量滑块只有约 20 像素宽，不会误选。只要 UIA 样本新鲜，就优先于 SMTC 时间轴；SMTC 的播放/暂停状态仍优先。

如果主窗口最小化或隐藏到托盘，酷狗的 UIA Slider 仍然可读（2026-12-29 实测；隐藏窗口在 `IsWindowVisible=0` 时仍能读到位置并推进）。`_find_kugou_window()` 不再要求窗口可见：优先选择可见且未最小化的窗口，其次接受隐藏/最小化窗口，并用正常窗口位置检查窗口大小；因此 Melora 启动时酷狗已经隐藏也能找到。只有在窗口被销毁或 UIA 暂时不可用时，Melora 才回退到 SMTC 切歌时刻加单调时钟；恢复窗口后重新校准。拖动滑块产生的位置跳变会通过 `seek_seq` 立即传给主程序，播放中暂停则由 SMTC 的播放状态直接同步。

### 网易云：只读引擎时钟

本机实测的网易云 3.1.45.205680（x64）暂停时不提供 SMTC 会话，窗口标题只能给出歌名和歌手，拿不到位置和播放状态。`cloudmusic.dll` 的代码段会持续写入一个 `double` 播放时间（秒）。Melora 在后台线程里扫描这条写入指令的 32 字节特征：

```text
66 0F 2E 15 ?? ?? ?? ??  7A 06  0F 84 C9 00 00 00
F2 0F 11 3D ?? ?? ?? ??  写入播放时间的 movsd [rip+disp32], xmm7
F2 0F 11 35 ?? ?? ?? ??  相邻的时间写入
```

四个 `??` 是随模块基址浮动的 RIP 相对位移，必须通配。特征必须在整个 `cloudmusic.dll` 中唯一命中；随后解析 `movsd` 的目标地址，确认它仍在模块范围内。Melora 只用 `OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION|PROCESS_VM_READ)` 和 `ReadProcessMemory` 读取该地址的 8 字节 `double`，不申请写权限、不注入 DLL、不调用播放器控制。读取值必须是有限数且位于 0–24 小时内，否则丢弃。

位置每约 0.15 秒采样一次。暂停/恢复和拖动跳转由位置变化推断，复用与酷我相同的 `_PlaybackTracker`：位置停止约 0.45 秒判为暂停，连续两次按 1x 前进才判为恢复，异常跳变会递增 `seek_seq` 让歌词时钟立即对齐。标题和歌手仍来自 SMTC 或窗口标题；时长优先由歌词缓存和匹配接口补全。特征失效、命中不唯一或权限不足时自动回退到窗口标题加单调时钟。

特征码和“读取 `cloudmusic.dll` 播放时间写入指令”的思路参考了公开项目 [extrant/163MusicMemLyrics](https://github.com/extrant/163MusicMemLyrics)。该仓库未附许可证，Melora 没有复制它的源码；只把公开文档中的特征码在自己的客户端版本上复核，并独立编写了 Python 实现。

### 酷我：窗口标题与 PlayerCore

酷我 9.6.0.0 的窗口标题通常是：

```text
歌名-歌手-酷我音乐
```

部分窗口会写成 `-酷我音乐 歌名-歌手`，Melora 同时处理前后缀和没有空格的分隔符。

9.6.0.0 的播放核心在 `KwService.exe` 加载的 `PlayerCore.dll` 中。`GetPlayerCore` 是导出函数，返回单例地址；单例的字段布局（该版本）为：

```text
+0x084  MSVC std::string  rid  (在线曲目为 MUSIC_<digits>，本地文件为空)
+0x0a8  uint32           时长（秒）
+0x188  uint32           audio backend，原生 DirectSound 路径为 1
+0x2a0  int32            位置（毫秒）
```

Melora 使用 `OpenProcess(PROCESS_QUERY_INFORMATION|PROCESS_VM_READ)` 和 `ReadProcessMemory` 只读采样，连续读两次排除切歌瞬间的撕裂数据。版本字符串必须包含 `9.6.0.0_`，否则直接停用。用位置变化判断播放/暂停：位置停止超过约 0.45 秒即判为暂停，连续两次按正常 1x 速度前进才判为恢复。暂停时歌词时钟冻结，并把当前绝对位置钉在读取值上。

播放器进度源的位置变化若超出正常播放能解释的范围，就视为一次拖动/跳转：Melora 会在当前播放/暂停状态保持不变的前提下递增 `seek_seq`，主程序立即重新对齐；播放器完成跳转后约 1 秒再补一次最终校准，避免解码器在拖动后的短暂“漂移”被误判成恢复播放。酷我 9.6.0.0 在**暂停状态**下拖动时，PlayerCore 的内存位置通常要等恢复播放才更新，因此暂停拖动会在恢复播放时同步，暂停期间的画面仍停在旧位置。

调用者和酷我若运行在不同权限级别，Windows 可能拒绝读取，此时自动退回窗口标题加本机时钟。

### 酷我：可选的 CDP 调试接口

如果需要绕过窗口标题，可用调试端口启动酷我：

```powershell
kwmusic.exe --remote-debugging-port=9224
```

`http://127.0.0.1:9224/json` 返回页面列表，WebSocket `Runtime.evaluate` 可执行：

```js
window.external.callkwmusic('GetPlayStatus')
window.external.callkwmusic('GetNowplaySong')
window.external.callkwmusic('GetVer')
```

`GetNowplaySong` 是 URL 编码的字符串，可解出 `rid`、`name`、`album`、`albumid`、`artist`。在 9.6.0.0 上 `GetPlayingProgress` 与 `GetSongPos` 返回空串，因此播放位置仍使用上面的 PlayerCore 读取。`rid` 可直接传给酷我封面接口。

### 酷狗：可选的高精度 CDP 路径

酷狗桌面版可以把 CEF 的播放信息通过 CDP 暴露出来，端口是 `12233`。普通命令行参数不会打开它；社区工具通过给 `libcef.dll` 打运行参数补丁来启用，需要管理员权限并会修改安装文件。Melora 默认不采用这条路径，只在文档中保留，常规使用 SMTC + UIA 即可。

## 3. 歌词与封面接口

### 封面来源与按曲库缓存（v1.2.2）

- 播放器自己通过 SMTC 提供的缩略图仍然优先；只有没有缩略图时才走网页曲库。
- `netease.cover_source_for_app(app)` 把当前播放器映射到自己的曲库：`cloudmusic` / `netease` → `netease`；`qqmusic` / `qq` → `qq`；`kugou` → `kugou`；`kwmusic` / `kuwo` → `kuwo`；其它（Spotify、Apple Music、Amazon Music 等）→ 空。主窗口在每次媒体快照里用 `st["app"]` 更新 `_cover_source`，调用 `get_cover_bytes(..., preferred_source=...)`，并按同一个 source 过滤异步返回。
- `get_cover_bytes(title, artist="", duration=None, preferred_source=None)` **只查询** `preferred_source` 对应的曲库（`_find_song` / `_qq_cover` / `_kugou_cover` / `_kuwo_cover` 等），不再并发请求多个曲库，也不会在曲库失败后改查别的曲库；`preferred_source` 为空或不在受支持集合时直接返回 `None`，由 SMTC 缩略图或生成的占位封面兜底。
- 缓存条目仍是 `lrc_cache/<sha1(key)>.json`，但封面改为 `covers: {source: 文件名}`；封面文件名为 `sha1(key + "|cover|" + source) + ".img"`。同一首歌在网易云、QQ、酷狗、酷我的封面完全隔离：`Splendid Radiance`（Jasr / Mking）实测网易云 41,167 字节（白发动漫，SHA-256 前缀 `e7446e5daa2b`），QQ 音乐 6,436 字节（深色人像，`d58e96fbcb17`），酷狗 8,352 字节（深色人像，`7842bde2ab18`）。旧条目里的单个 `cover` 字段会被忽略；`forget_song()` 同时删除旧字段和 `covers` 里的所有文件。
- 同一首歌切换播放器（例如 QQ → 网易云）时，主窗口检测到 `cover_source` 变化会清掉 `_cover_key` / SMTC 缩略图状态并重新取当前曲库的封面；旧 source 的封面异步结果直接丢弃，避免串台。
- 标题和歌手以播放器（SMTC/窗口标题）为准。歌词源解析出的 `resolved` 只通过 `_adopt_resolved_labels()` 填补播放器没给的字段；例如播放器的 “Jasr / Mking” 不会再被歌词源的 “Jasr” 覆盖。

### 网易云音乐

```text
搜索：GET https://music.163.com/api/cloudsearch/pc?s=<关键词>&type=1&limit=100
歌词：GET https://music.163.com/api/song/lyric/v1?id=<songId>&lv=-1&yv=-1&tv=-1&rv=-1
      GET https://music.163.com/api/song/lyric?id=<songId>&lv=1&kv=1&tv=-1
封面：搜索结果的 al.picUrl；必要时 GET https://music.163.com/api/song/detail?ids=[<songId>]
```

`MUSIC_U` 令牌可选，登录后部分搜索和播放接口的成功率更高。Melora 会把 `Cookie: MUSIC_U=<token>` 加到请求里。

### QQ 音乐

```text
搜索：GET https://c.y.qq.com/splcloud/fcgi-bin/smartbox_new.fcg?key=<关键词>&format=json&inCharset=utf8&outCharset=utf-8&utf8=1
详情：GET https://c.y.qq.com/v8/fcg-bin/fcg_play_single_song.fcg?songmid=<mid>&format=json
歌词：GET https://c.y.qq.com/lyric/fcgi-bin/fcg_query_lyric_new.fcg?songmid=<mid>&format=json&nobase64=1
封面：https://y.gtimg.cn/music/photo_new/T002R500x500M000<albummid>.jpg
```

请求需要 `Referer: https://y.qq.com/`。

### 酷狗音乐

```text
搜索：GET https://mobiles.kugou.com/api/v3/search/song?format=json&keyword=<关键词>&page=1&pagesize=12&showtype=1
      GET https://songsearch.kugou.com/song_search_v2?keyword=<关键词>&page=1&pagesize=12&platform=WebFilter&tag=em&filter=2&iscorrection=1&privilege_filter=0
歌词候选：GET https://krcs.kugou.com/search?ver=1&man=yes&client=mobi&keyword=&duration=<毫秒>&hash=<fileHash>
歌词下载：GET https://lyrics.kugou.com/download?ver=1&client=pc&id=<id>&accesskey=<key>&charset=utf8&fmt=krc
         把 fmt 改为 lrc 可拿普通 LRC
封面：搜索结果 trans_param.union_cover，替换 {size} 为 480 或 240
```

KRC 是 zlib 压缩后逐字节异或的格式，Melora 在本地解密后解析逐字时间。手机版搜索偶尔比网页版更稳定。

### 酷我音乐

```text
搜索：GET https://www.kuwo.cn/search/searchMusicBykeyWord?
      vipver=1&client=kt&ft=music&cluster=0&strategy=2012&encoding=utf8&rformat=json&mobi=1&issubtitle=1&show_copyright_off=1&pn=0&rn=20&all=<关键词>
歌词/详情：GET https://m.kuwo.cn/newh5/singles/songinfoandlrc?musicId=<rid>
封面：GET https://artistpicserver.kuwo.cn/pic.web?corp=kuwo&type=rid_pic&pictype=500&size=500&rid=<rid>
      返回图片 URL 或 NO_PIC；备用字段是 songinfoandlrc 的 data.songinfo.pic
```

酷我图片 CDN 常见域名为 `img*.kwcdn.kuwo.cn`；部分证书与主机名不匹配，Melora 对这类图片保持服务端返回的 HTTP 协议。

### LRCLIB

```text
搜索：GET https://lrclib.net/api/search?track_name=<歌名>&artist_name=<歌手>
结果取 syncedLyrics；按标题、歌手、版本和时长打分。
```

当前代码没有把时长作为 LRCLIB 查询参数，只在返回的多条结果中比对 `duration`。

### iTunes Search / Deezer / AMLL

```text
iTunes 搜索：GET https://itunes.apple.com/search?term=<歌名 歌手>&entity=song&limit=12
iTunes 封面：结果 artworkUrl100，把尺寸替换为 640x640（Melora 使用 500x500 或 640x640 档）。
Deezer 搜索：GET https://api.deezer.com/search?q=<歌名 歌手>&limit=12
AMLL TTML：
  https://api.amll.dev/v1/lyrics/get?ncmMusicId=<网易云ID>&format=ttml
  https://api.amll.dev/v1/lyrics/get?qqMusicId=<QQ音乐ID>&format=ttml
  https://api.amll.dev/v1/lyrics/get?spotifyId=<Spotify ID>&format=ttml
  https://api.amll.dev/v1/lyrics/get?appleMusicId=<Apple Music ID>&format=ttml
```

AMLL 返回 TTML（含逐字/逐词时间）；Melora 用本地解析器转成行与逐字时间。

### Spotify

```text
访客令牌：GET https://open.spotify.com/get_access_token?reason=transport&productType=web_player
搜索：GET https://api.spotify.com/v1/search?q=<关键词>&type=track&limit=10&market=from_token
歌词：GET https://spclient.wg.spotify.com/color-lyrics/v2/track/<trackId>?format=json&vocalRemoval=false&market=from_token
请求头：Authorization: Bearer <access token>
       Referer: https://open.spotify.com/
       Origin: https://open.spotify.com
       App-Platform: WebPlayer
```

`get_access_token` 在部分地区/时间返回 403。这时可在“设置 → 令牌”导入有效的 Spotify 访问令牌，或者设置环境变量 `SPOTIFY_ACCESS_TOKEN`。没有令牌或接口失败时，Melora 回退 LRCLIB。Spotify 的专辑封面随搜索结果中的 `album.images` 提供；当前歌词解析流程不单独下载该封面，Spotify 没有对应的网页曲库映射，封面使用其 SMTC 缩略图，没有缩略图时显示生成的占位封面。

### Apple Music

当前 Melora 不调用需要 Apple 开发者账号的接口。它使用：

1. iTunes Search API 找曲目 ID、艺人、时长和封面；
2. AMLL 用 Apple Music ID 取 TTML；
3. 没有 TTML 时回退 LRCLIB；
4. 主播放器若在播放，先使用 SMTC 的自带封面。

Apple 的公开 MusicKit/Apple Music API 可以查询目录元数据并返回 `hasLyrics` 标志，但歌词正文接口并非公开稳定文档（常见实现使用 MusicKit/私有 amp-api 路径）。若要自行接入官方 MusicKit：

```text
1. 在 Apple Developer 账号创建 MusicKit Key（.p8、Key ID、Team ID）。
2. 用 ES256 签发 developer token（JWT，iss=Team ID，kid=Key ID，sub=MusicKit）。
3. 请求头 Authorization: Bearer <developer-token>；
   访问用户资料时再带 Music-User-Token: <user-token>。
4. 目录接口：GET https://api.music.apple.com/v1/catalog/<storefront>/search?types=songs&term=<关键词>
   GET https://api.music.apple.com/v1/catalog/<storefront>/songs/<id>
   hasLyrics 可判断是否有词；歌词正文需要 MusicKit 登录态/私有端点，不能当作公开稳定 API。
```

原生 Apple Music 客户端需要登录 Apple ID 后才会播放并发布 SMTC 会话；我已经安装了 Apple Music 1.1795.14597.0，但还没有登录 Apple ID，所以目前没有它的播放数据。

### Amazon Music

Amazon Music 没有面向开发者的公开歌词 API。Melora 只从播放器 SMTC 读取曲名、歌手、时间轴和缩略图；歌词使用 LRCLIB 回退。封面使用 SMTC 缩略图，没有缩略图时显示生成的占位封面（没有对应曲库映射，不去猜网页封面）。我已经安装了 Amazon Music 9.4.0.2386，但实际播放需要登录 Amazon 账号，所以我目前没有它的播放数据。

## 4. 令牌保存位置

配置文件/令牌位于程序所在目录（源码运行时为 `main.py` 所在目录；安装版为 `%LOCALAPPDATA%\Programs\Melora`）：

```text
网易云API.txt         NetEase MUSIC_U
spotify_token.txt     Spotify access token
lrc_cache\            歌词条目 JSON 与 covers\ 封面文件
```

对应的环境变量：`MELORA_NETEASE_TOKEN`、`SPOTIFY_ACCESS_TOKEN`。设置窗口支持导入/粘贴。

获取方式：

- 网易云：登录音乐网页版，在开发者工具的应用/存储 → Cookies 中找到 `MUSIC_U`，复制值后粘贴到 Melora 设置。
- Spotify：登录音乐网页版，在已登录页面的控制台请求 `get_access_token` 接口，或从请求头的 `Authorization: Bearer ...` 取出访问令牌，粘贴到 Melora 设置。
- Apple Music：需要在 Apple Developer 后台建立 MusicKit Key，并用自己的账号签发 developer token；它是开发者凭据，不属于普通歌词源令牌。Melora 当前的公开接口回退不需要它。
- Amazon Music：没有公开的歌词/目录令牌入口，使用播放器 SMTC 元数据与 LRCLIB 回退。

## 5. 已验证范围

我在本机 Windows 10 22H2（10.0.19045）上的验证结果：

| 播放器 | 版本 | 结果 |
| --- | --- | --- |
| 网易云音乐 | 3.1.45.205680 | 暂停时无 SMTC 会话；窗口标题 + `cloudmusic.dll` 只读引擎时钟已实测暂停位置、播放推进和暂停冻结；2026-12-29 在真实 Melora 窗口上完成播放中拖动、暂停、暂停中拖动、恢复联调（拖动在 0.13s 内触发 `seek_seq` 并重锚歌词） |
| QQ 音乐 | 22.22 | 播放时 SMTC 位置/时长有效（实测 `0.181s / 269.009s`），状态 `4`=播放、`5`=暂停；窗口底部时间标签已实测可读（`01:09 / 04:29`），最小化/隐藏到托盘后仍可读（2026-12-29）；本地文件无 SMTC 缩略图，在线封面查询可补 |
| 酷狗音乐 | 20.1.71.28046 | 播放时 SMTC 状态 `4`、时间轴仍为 `0/0`；主窗口 UIA 滑块给出位置/时长（实测 `131.99 / 220.23`，播放推进、暂停冻结）；最小化/隐藏到托盘后 UIA 滑块仍可读（2026-12-29 实测）；只读内存对象方案仍作为未来版本备选，当前不使用 |
| 酷我音乐 | 9.6.0.0_W1 | 无 SMTC；窗口标题 + PlayerCore 位置/时长正常（本机实测 `10.3s → 81.88s`，总长 `269s`，`playing=True`）；本地文件与在线曲目都能推进；暂停/恢复、播放中拖动进度条均验证通过；暂停拖动会在恢复时应用跳转 |
| Apple Music | 1.1795.14597.0 | 我已安装并在 Windows 10 19045 上接受 EULA；我还没有登录 Apple ID，所以目前没有播放实测数据 |
| iTunes | 12.13.9.1 | 我已安装；之前验证过 SMTC 与 Apple 目录封面链路 |
| Spotify | 1.3.14.3042 | 我已安装；目前没有登录后的 SMTC 实时播放实测数据 |
| Amazon Music | 9.4.0.2386 | 我已安装，播放需要登录；歌词走 LRCLIB |
| 媒体快捷键 | v1.2.0 | 窗口内 `Space` / 小键盘 `4` / `6` 和全局 `Ctrl+Alt+Space` / `Ctrl+Alt+小键盘 4` / `6` 在真实 Melora 窗口验证；网易云 3.1.45 没有 SMTC 会话，经系统媒体键完成暂停、继续、下一首和上一首；QQ 音乐 22.22 有 SMTC 会话时直接调用会话的 toggle，从暂停恢复播放成功 |
| 更新检查与诊断 | v1.2.0 | 自动和手动检查都从 GitHub 取到当时的 `v1.1.1` 并判定已是最新（发布前）；设置 → 诊断 面板与 JSON 导出实测通过（`_audit/live_v112_check.py` / `live_v112_diagnostics.json`） |
| 内置录屏 | v1.2.1 | 真实窗口 + 真实 `Ctrl+Alt+R`（64 项）：1080p/30 fps 带 AAC 系统声音（7.30s，219 帧，440 Hz 测试音，`ffmpeg` 解码通过）；720p 无声 3.17s；480p 录制中关窗自动保存；异常输出目录提示且不生成文件；提示浮层 `WDA_EXCLUDEFROMCAPTURE=0x11`，1080p 录屏帧中未出现（模板差异约 40–52），屏幕上为原生圆角区域、四角与背景一致（无白框）。冻结版（19 项）：1080p/30 fps 4.64s、AAC 立体声 440 Hz、`WDA=0x11`、提示未入画（49.24–49.30）、正常退出 0，包 248.5 MB。安装版（20 项）：1080p/30 fps 8.97s、AAC 立体声 440 Hz、`WDA=0x11`、提示未入画（49.29–49.31）、`--probe` 输出 1.2.1、正常退出 0。见 `_audit/live_recording_check.json` / `frozen_recording_check.json` / `installed_recording_check.json` |
| 封面对齐 | v1.2.2 | 《Splendid Radiance》（Jasr / Mking）三套真实响应：网易云 41,167 字节 / `e7446e5daa2b`（白发动漫），QQ 音乐 6,436 / `d58e96fbcb17`、酷狗 8,352 / `7842bde2ab18`（深色人像），`preferred_source=None` 返回空；只查当前曲库，按曲库缓存隔离，清内存后仍分别取回；播放器标签 “Jasr / Mking” 不被歌词源 “Jasr” 覆盖；真实网易云会话 `cover_source=netease`、HUD 歌手与播放器一致。90 项离线测试含 9 项封面对齐。见 `_audit/live_v122_check.json` |
| 窗口录屏 | v1.2.2 | 真实窗口 + 真实 `Ctrl+Alt+R`（38 项）：窗口化 1280×720/30 fps、170 帧、5.70s、4,926,186 字节，AAC 48 kHz 立体声、RMS 0.316、440 Hz 测试音，`ffmpeg` 解码通过；500×420 品红遮挡窗口（桌面截图 >200,000 像素）和鼠标盖在 Melora 上，采样帧品红 0/0/1/0、HUD 亮像素 4,826/4,786/4,743/4,476；全屏 720p 无声 1280×720、96 帧、3.20s，仍含 HUD、无遮挡像素；480p 关窗保存 852×480、67 帧、2.23s，仍含 HUD；无临时文件。最终冻结版（25 项）：1280×720/30 fps、268 帧、8.93s、10,776,439 字节、AAC 立体声 440 Hz（频带信噪比 52.99）、采样帧品红 0/0/0/0、HUD 亮像素 2,742/2,665/2,538/2,352、`WDA=0x11`、正常退出 0、`--probe` 输出 1.2.2。安装版（25 项）：1280×720/30 fps、188 帧、6.30s、7,824,747 字节、AAC 立体声 440 Hz（信噪比 33.08）、采样帧品红 0/0/0/0、HUD 亮像素 2,458/2,189/1,897/1,880、`WDA=0x11`、正常退出 0、`--probe` 输出 1.2.2。见 `_audit/live_v122_check.json` / `frozen_window_recording_check.json` / `installed_window_recording_check.json` |
| 录屏节奏修复 | v1.2.3 | 真实窗口 + 真实 `Ctrl+Alt+R`（41 项）：窗口化 1280×720 带 440 Hz 测试音（5.80s、172 帧、6,831,274 字节、AAC 48 kHz 立体声、RMS 0.239、440 Hz 信噪比 192），172 帧 / 5.733s = 30.0 fps，最长连续静止 1 帧，最后 10 帧变化均值 3.07（最低 0.54），PTS 最大间隔 0.033s；一个 1280×720 品红遮挡窗口（桌面截图 921,600 像素）和鼠标完全盖住 Melora，4 个采样帧品红 0/0/0/0，HUD 完整。全屏 720p 无声：1280×720、82 帧、3.13s、26.17 fps（跳时隙但真实时间），最长静止 1 帧，tail 变化均值 1.74，PTS 间隔 ≤0.067s。480p 关窗：852×480、67 帧、2.23s、30.0 fps，零静止帧，tail 变化均值 2.14。节奏探针：全窗口遮挡 11.07s/326 帧、编码 29–30 次/秒、无冻结段、PTS 与内容捕获时间偏差 ≤0.072s；3 个 CPU 占用进程下 11.2s/332 帧、无冻结段、偏差 ≤0.242s。v1.2.2 的 38 项审计回归通过。冻结版（26 项）：1280×720、221 帧、9.03s、12,486,312 字节，该轮有效 24.65 fps（跳过部分时隙，真实时间；另一轮 30.0 fps / 271 帧），最长连续静止 0 帧，尾段变化均值 5.96，AAC 立体声 440 Hz（信噪比 35.42），采样帧品红 0/0/0/0、HUD 亮像素 1,361/1,458/1,455/8,551，`WDA=0x11`，正常退出 0，`--probe` 输出 1.2.3。安装版（26 项）：1280×720、191 帧、6.50s、10,142,469 字节，29.38 fps，最长连续静止 1 帧，尾段变化均值 4.34，AAC 立体声 440 Hz（信噪比 16.88），品红 0/0/0/0、HUD 亮像素 1,063/1,023/1,023/1,043，`WDA=0x11`，正常退出 0，`--probe` 输出 1.2.3。见 `_audit/live_v123_check.json` / `_audit/pacing_probe_full_20261231_214309/probe.json` / `_audit/frozen_window_recording_check.json` / `_audit/installed_window_recording_check.json` |

## 6. 实现参考

酷我 PlayerCore 结构、版本门禁和 CDP 桥经验参考了 MIT 许可的 [VTB-LINK/Metabox-Nexus-PlayerCap](https://github.com/VTB-LINK/Metabox-Nexus-PlayerCap)。Melora 只移植了只读思路并用 Python 重新实现，没有打包该项目的 Go 二进制。
