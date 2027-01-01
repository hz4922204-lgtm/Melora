# 更新记录

## v1.2.4 — 2027-01-01

**我的当前状态：v1.2.4 可用。我在 Windows 10 22H2（Build 19045）64 位上验证过；没有做代码签名；Windows 11、多屏混合 DPI 仍未实测。**

这一版按你的选择**移除内置录屏**，回到 v1.2.0 的稳定功能集，并保留 v1.2.2 的封面/HUD 歌手对齐修复。v1.2.1–v1.2.3 的录屏版本撤回；下面这些版本的录屏说明只作历史记录。

### 为什么移除录屏

- v1.2.2：编码线程只能产出 20–25 fps，却按 30 fps 时间轴播放，星环慢放，停止时又会冻结 1–3 秒。
- v1.2.3：改成真实时间戳、跳时隙后，我检查了你实际录出的 `C:\Users\31376\Videos\Melora_2026-12-31_22-27-34.mp4`：1920×1080、19 分 05 秒、21,051 帧、**18.38 fps 的变帧率（VFR）**，**完全没有音轨**。默认的“电影和电视”把这种 VFR 文件按 30 fps 播放，所以约快 1.6 倍（30 / 18.38）；文件里没有音频流，所以没有声音。我另外录了 13 秒全屏 1080p + 音频的短片，音频正常（`audio_ok=True`），说明音频丢失不是每次必现；这让我无法可靠定位和保证修好。
- 结论：自研录屏链路在真实的长时全屏录制里仍不可靠。与其再发一个可能坏掉的录屏版本，我直接删除内置录屏；以后需要录屏，用 OBS Studio、Xbox Game Bar 等成熟工具。

### 这一版改了什么

- 删除：`recorder.py`、`tests/test_recorder.py`、设置 → 录屏 页签、`Ctrl+Alt+R` 开始/停止录屏、`REC` 提示浮层、录制中的 HUD 合成与录制覆盖逻辑、`record_dir` / `record_resolution` / `record_audio` 的读写与诊断字段、`av` 与 `windows-capture` 依赖、`installer/hooks/hook-av.py`、安装器/CI/文档里的录屏内容。
- 恢复：`main.py`、`tuner.py`、`diagnostics.py`、`Melora.spec`、`requirements.txt`、`installer/Melora.iss`、`.github/workflows/tests.yml`、`THIRD_PARTY_NOTICES.md` 回到 v1.2.0 的录屏前版本；并在此基础上重新应用 v1.2.2 的封面/HUD 对齐修复。
- 保留：封面只来自播放器的 SMTC 缩略图或当前播放器对应的曲库（网易云/QQ/酷狗/酷我），按曲库分别缓存；HUD 的标题和歌手以播放器为准，歌词源只补空缺。v1.2.0 的 M 轨道图标、轻量媒体快捷键、设置 → 关于/更新、设置 → 诊断、逐曲/全局歌词延迟、各播放器只读本地时钟、GitHub Actions 和发布脚本全部保留。画面公式、着色器、粒子数量和 HUD 布局没有改。
- 代码、设置页和依赖里不再有任何录屏入口；已有的 `viz_config.json` 中残留的 `record_*` 键会被旧版配置读取逻辑忽略，不影响使用。

### 验证（2027-01-01）

- 离线测试：`python -m unittest discover -s tests` **75 项全部通过**（v1.2.0 的 66 项 + `tests/test_cover_alignment.py` 9 项）；`pyflakes` 无输出；`py_compile`、`layer_selfcheck.py` 6/6、`native/verify_native.py` 通过。
- 录屏清理检查：`recorder.py`、`tests/test_recorder.py`、`installer/hooks/hook-av.py` 已删除；`main.py` / `tuner.py` / `diagnostics.py` / `requirements.txt` / `Melora.spec` / CI 中都没有 `recorder`、`record_*`、`Ctrl+Alt+R`、`REC`、`av`、`windows-capture` 引用；源代码窗口能正常启动、渲染当前歌曲并干净退出。
- 封面对齐：9 项离线测试通过；此前对网易云 / QQ / 酷狗真实响应的验证结果保留（《Splendid Radiance》三套 41,167 / 6,436 / 8,352 字节，互不相同）；真实网易云会话的 `cover_source` 与 HUD 歌手对齐逻辑重新应用在 v1.2.0 的 `main.py` 上。

### 发布、安装与 CI（2027-01-01）

- 发布：`release.ps1 -Version 1.2.4 -NotesFile ...` 完成测试、构建、提交、打 tag、推送并创建 Release；GitHub Release v1.2.4 已发布并设为 Latest，5 个资产的大小与 SHA-256 与本地一致。提交：`ae69753`（移除录屏、保留封面修复）和 `9fd3d9c`（Release v1.2.4），tag `v1.2.4`。
- 产物（回到录屏前的大小）：安装器 52,229,442 字节、SHA-256 `84FF6AFF2DE6B137337A91785856E318A61E88D9B14CF941B50FEB5B026F7B47`；免安装 zip 75,882,881 字节 / 870 文件、`173508FD0F71DE74CE38F09657B81E8C905400B80B0018DD445B0E85B33CE152`；源码 zip 4,092,599 字节、`A9491B8F4958617EDADB26887EB72CCBB8AAA1684C52AE3C02C3B944CFDDA3A7`；两个演示视频哈希不变。
- 安装器实机验证：静默覆盖本机 v1.2.3，退出码 0；Installed apps 的 `DisplayVersion` 为 `1.2.4`；`viz_config.json`（`BD36E8B9…`）、`lyric_offsets.json`（`B7A47D8B…`）、`网易云API.txt`（`661AAD0C…`）哈希不变；安装后立即检查 795 个 `lrc_cache` 文件全部保留（缺失 0、内容变化 0）；安装的 `Melora.exe` 与最终冻结版一致（`18CEA5C01D0B84CEB421817AA7B5504044E4FBDE78F49C49CC58D80E148B07CB`，8,518,579 字节）。之后启动安装版时程序按既有的 `prune_cache` 策略把封面保留到 240 个（清理 17 个较旧封面；538 个歌词条目保留，现存 778 个缓存文件，原有文件 0 内容变化）。
- 录屏清理验证：安装目录里没有 `recorder`、`windows_capture`、`av.libs`、`ffmpeg`、`libx264` 等残留（0 项）；安装目录 1,654 文件 / 218.5 MB，冻结目录 870 文件 / 184.8 MB（v1.2.3 为 947 文件 / 252.2 MB）；安装版 `Melora.exe --probe` 输出 `version=1.2.4`，`extra` 中没有 `recording`；安装版 README/CHANGELOG 为 v1.2.4，明确写了没有内置录屏；`melora_crash.log` 为 0 字节。
- 桌面快捷方式：`C:\Users\31376\Desktop\Melora.lnk` → 安装版 `Melora.exe --gl`，说明已更新为 `Melora 1.2.4`；通过该快捷方式启动验证：进程路径为最新安装版、窗口正常响应、关闭干净。开始菜单快捷方式指向同一最新版。
- CI：发布提交 `9fd3d9c` 的 `tests` run `53095654659` 为 success；本轮文档提交也会重新跑 CI。

### 还没做 / 已知限制

- 没有内置录屏；需要录视频请用 OBS Studio、Xbox Game Bar 或其他专门的录制工具。
- 封面只来自播放器的 SMTC 缩略图或当前播放器对应的曲库；Spotify、Apple Music、Amazon Music 等没有对应曲库映射，没有缩略图时显示占位封面。
- 网易云只读时钟依赖 3.1.45.205680、QQ 窗口时间标签为秒级、酷我暂停拖动在恢复时生效、多屏/Windows 11 未实测、构建未签名等限制与 v1.2.0 相同。

## v1.2.3 — 2026-12-31

**我的当前状态：v1.2.3 可用。我在 Windows 10 22H2（Build 19045）64 位上验证过；没有做代码签名；Windows 11、多屏混合 DPI 仍未实测。**

这一版修 v1.2.2 录屏的严重问题：录出的星环速度比实际慢，停止前还会卡住。封面/HUD 对齐、只录 Melora 窗口 + 歌词 HUD 合成、新图标、媒体快捷键、关于/诊断、测试和发布工具全部保留；画面公式、着色器、粒子数量和 HUD 布局没有改。

### 录屏节奏修复

- 根因（实测）：v1.2.2 的 `_composite_overlay()` 每帧把 1180×250 的 HUD 和整帧转成 float32 做 alpha 混合，耗时 21–24 ms；加上 `from_ndarray`、`yuv420p` 转换和 x264 编码约 6 ms，编码线程实际只能产出 20–25 帧/秒，但视频时间轴固定为 30 fps，于是录出的内容被放慢到约 0.7–0.8 倍速；停止时又把最后一帧重复补齐到实际时长，形成 1–3 秒甚至更长的“视频在走、画面卡住”的尾巴。按 Win 调出网易云等额外负载会让编码更慢，卡住更明显。窗口捕获本身没有问题：整个 1280×720 窗口被品红遮挡窗口和鼠标盖住时（桌面截图 921,600 个匹配像素），WGC 仍以约 30–44 帧/秒交付窗口帧，问题在编码节奏。
- 修复 1：`_composite_overlay()` 只混合 alpha>0 的 HUD 像素（HUD 约 7.9% 像素非透明），用 uint16 整数公式 `rgb + (under*(255-alpha)+127)//255` 代替 float32 整块运算，合成从 21–24 ms 降到约 4–5 ms，结果与原实现最大相差 1 个色阶。
- 修复 2：`_encode_loop()` 的帧 PTS 改为按真实墙钟取槽（`_frame_slot(now - t0, fps)`）；编码落后时直接跳过错过的时隙，让视频跳到真实时间，而不是把内容拉长成慢动作。停止时只补齐最后一帧到停止时刻之间的小缺口，并用 `_tail_pad_end()` 把补齐上限限制在 0.4 秒；视频和结果时长改为按最后一帧 PTS 计算，不再用编码帧数推断。
- 结果：窗口化 1280×720 恢复稳定 30 fps；全屏 720p 在这台机器上会跳过部分时隙（实测约 26 fps），但时间戳仍是真实时间、没有冻结尾巴；480p 仍为 30 fps。编码线程临时被系统拖慢时，视频会短暂掉帧但不会慢放；只有编码线程真的停住才会出现最长 0.4 秒的尾帧。
- 测试：`tests/test_recorder.py` 新增 3 项（墙钟帧槽、尾部补齐上限、全透明 HUD 像素不改变画面）；离线测试从 90 项增加到 **93 项**。

### 验证（2026-12-31）

- 离线：`python -m unittest discover -s tests` **93 项全部通过**；`pyflakes` 无输出；`py_compile`、`layer_selfcheck.py` 6/6、`native/verify_native.py` 通过。
- 真实窗口审计（`_audit/live_v123_check.py`，**41 项全部通过**，记录在 `_audit/live_v123_check.json`）：真实 `VizWindow` + 真实设置页 + 真实 `Ctrl+Alt+R`。
  - 窗口化 1280×720 带 440 Hz 测试音：5.80s、172 帧、6,831,274 字节；AAC 48 kHz 立体声、RMS 0.239、440 Hz 频带信噪比 192。172 帧 / 5.733s，有效 30.0 fps；最长连续静止 1 帧（0.033s），最后 10 帧画面变化均值 3.07（最低 0.54）；PTS 最大间隔 0.033s。录制时一个 1280×720 的品红遮挡窗口（桌面截图 921,600 个匹配像素）和鼠标指针完全盖住 Melora，4 个采样帧品红像素 0/0/0/0，HUD 完整合成。
  - 全屏 720p 无声：1280×720、82 帧、3.13s，有效 26.17 fps（跳过时隙），最长连续静止 1 帧，最后 10 帧变化均值 1.74（最低 0.28），PTS 最大间隔 0.067s，无冻结尾巴，仍含 HUD、无遮挡像素。
  - 480p 录制中关窗：852×480、67 帧、2.23s，30.0 fps，最长连续静止 0 帧，最后 10 帧变化均值 2.14（最低 0.39），仍含 HUD、无临时文件。
- 节奏探针（`_audit/rec_pacing_probe.py`）：全窗口遮挡 11.07s 录出 326 帧，编码事件稳定 29–30 次/秒，没有任何冻结段；PTS 与内容实际捕获时间最大偏差 0.072s。3 个额外 CPU 占用进程下 11.2s 录出 332 帧、编码仍约 30 次/秒、无冻结段，PTS 偏差最大 0.242s（随调度抖动，无累计漂移）。不遮挡的 10s 录出 300 帧，无冻结段。
- 回归：v1.2.2 的 38 项实时审计在修复后仍全部通过（封面来源、遮挡/光标排除、HUD 合成、全屏 720p、480p 关窗保存等）。

### 发布、安装与 CI（2026-12-31）

- 发布：`release.ps1 -Version 1.2.3 -NotesFile ...` 完成测试、构建、提交、打 tag、推送并创建 Release；GitHub Release v1.2.3 已发布并设为 Latest，5 个资产的大小与 SHA-256 与本地一致，v1.2.2 的 Release 与资产保持原样。提交：`97c9c40`（录屏修复、测试与文档）和 `cf85f37`（Release v1.2.3），tag `v1.2.3`。
- 产物：安装器 70,920,677 字节、SHA-256 `4769988DF69C95583EF10AAB2907432A55EE7E408035A70787573D602281D44F`；免安装 zip 104,021,481 字节 / 944 文件、`DC371DD09F70FB1EFEA293EE1BA3D5ED8B3C36720B4F4D05A1BDD2D0F4BC783C`；源码 zip 4,135,565 字节、`DCE10DC4C346CAD5D13C22EA089A67281D5FEE8C88112817CB1666B9534E7709`；两个演示视频哈希不变（`0C13A396…`、`EC57E9A5…`）。
- 安装器实机验证：静默覆盖本机 v1.2.2，退出码 0；Installed apps 的 `DisplayVersion` 为 `1.2.3`；`viz_config.json`（`0088BE29…`）、`lyric_offsets.json`（`B7A47D8B…`）、`网易云API.txt`（`661AAD0C…`）哈希不变；安装后立即检查 769 个 `lrc_cache` 文件全部保留（缺失 0、内容变化 0）；安装的 `Melora.exe` 与最终冻结版一致（`A215FD64BFD12AD3BC448CE83F657FB4BCEB7426FD61082D5A62E5F8981F98A5`，8,592,452 字节）；安装版 README/CHANGELOG 为 v1.2.3，`melora_crash.log` 为 0 字节。随后启动安装版做录屏审计时，程序按既有的 `prune_cache` 策略把封面文件保留到 240 个（清理了 8 个较旧的封面；522 个歌词条目全部保留，现存 762 个缓存文件）。
- 安装版审计（`_audit/window_recording_check.py installed`，**26 项全部通过**，记录在 `_audit/installed_window_recording_check.json`）：1280×720、191 帧、6.50s、10,142,469 字节，有效 29.38 fps；最长连续静止 1 帧（0.033s），最后 10 帧画面变化均值 4.34（最低 4.16），PTS 最大间隔 0.1s；AAC 48 kHz 立体声、RMS 0.228、440 Hz 测试音（信噪比 16.88）；遮挡窗口（截图 210,000 像素）和光标未入画（采样帧品红 0/0/0/0）、HUD 亮像素 1,063 / 1,023 / 1,023 / 1,043；`WDA=0x11`；无临时文件；正常退出（0）；`--probe` 输出 `version=1.2.3`。
- 冻结版审计（`_audit/window_recording_check.py frozen`，**26 项全部通过**，记录在 `_audit/frozen_window_recording_check.json`）：1280×720、221 帧、9.03s、12,486,312 字节，该次有效 24.65 fps（这台机器上打包版个别时候会跳过时隙，另一轮曾跑到 30.0 fps / 271 帧；无论哪轮都保持真实时间、无冻结段）；最长连续静止 0 帧，最后 10 帧画面变化均值 5.96（最低 4.64），PTS 最大间隔 0.1s；AAC 48 kHz 立体声、RMS 0.284、440 Hz 测试音（信噪比 35.42）；遮挡窗口和光标未入画（品红 0/0/0/0）、HUD 亮像素 1,361 / 1,458 / 1,455 / 8,551；`WDA=0x11`；无临时文件；正常退出（0）；`--probe` 输出 `version=1.2.3`。
- 桌面快捷方式：`C:\Users\31376\Desktop\Melora.lnk` → 安装版 `Melora.exe --gl`，图标为安装版 `assets\melora.ico`，说明已更新为 `Melora 1.2.3`；通过该快捷方式启动验证：进程路径为最新安装版、窗口正常响应、关闭干净。开始菜单快捷方式指向同一最新版。
- CI：发布提交 `cf85f37` 的 `tests` run `52977072238` 为 success；本轮文档提交也会重新跑 CI。

### 还没做 / 已知限制

- 录屏目标 30 fps；窗口化 1280×720 实测稳定 30 fps，全屏 1080p 源缩到 720p 时这台机器约 26 fps。编码跟不上时会跳过时隙（保持真实时间、不慢放），只有编码线程停住才会出现最长 0.4 秒的尾帧。
- 其余限制同 v1.2.2：只录 Melora 窗口 + HUD，没有区域/窗口选择、摄像头、麦克风、画中画或 60 fps；多屏、混合 DPI、Windows 11 未实测。
- 封面只来自播放器的 SMTC 缩略图或当前播放器对应的曲库；其它播放器没有缩略图时显示占位封面。
- 系统声音不可用时仍保存无声视频；网易云只读时钟、QQ 秒级回退、酷我暂停拖动在恢复时生效、构建未签名等与之前版本相同。

## v1.2.2 — 2026-12-31

**我的当前状态：v1.2.2 可用。我在 Windows 10 22H2（Build 19045）64 位上验证过；没有做代码签名；Windows 11、多屏混合 DPI 仍未实测。**

这一版修两个问题：封面和 HUD 歌手必须跟当前播放器一致；录屏只录 Melora 自己的窗口。v1.2.0 / v1.2.1 的图标、媒体快捷键、关于/更新、诊断、录屏、测试和发布工具全部保留；画面公式、着色器、粒子数量和 HUD 布局没有改。

### 封面与播放器标签对齐

- 根因：同一首《Splendid Radiance》（Jasr / Mking）在三个曲库的封面不同——网易云是白发动漫（41,167 字节，SHA-256 前缀 `e7446e5daa2b`），QQ 音乐是深色人像（6,436 字节，`d58e96fbcb17`），酷狗也是深色人像（8,352 字节，`7842bde2ab18`）。旧实现同时向六个封面源发请求、谁先返回用谁，用网易云播放时会拿到更快的 QQ/酷狗封面；同时歌词解析结果会把 HUD 里的歌手从 “Jasr / Mking” 覆盖成 “Jasr”，让错封面看起来更像真的。
- 修复：新增 `netease.cover_source_for_app()`，把当前播放器映射到自己的曲库（网易云 → `netease`、QQ 音乐 → `qq`、酷狗 → `kugou`、酷我 → `kuwo`，其它播放器 → 空）。`get_cover_bytes(..., preferred_source=...)` 只查询当前播放器对应的曲库，不再并发抢答，也不会在失败后改查别的曲库；没有映射时返回 `None`，由播放器的 SMTC 缩略图或占位封面兜底，不猜网页封面。
- 缓存：封面按“歌曲 + 曲库”分别保存（条目里的 `covers: {source: 文件}`，文件名带 source 的哈希）；旧条目里的单个 `cover` 字段被忽略，`forget_song()` 会删除全部曲库封面。同一首歌切换播放器时，主窗口检测到 `cover_source` 变化会清掉旧封面并重新获取；异步返回的旧曲库结果会被丢弃。
- 标签：新增 `_adopt_resolved_labels()`，只在播放器没给标题或歌手时用歌词源的结果补齐，不再覆盖播放器给的 “Jasr / Mking”。
- 测试：新增 `tests/test_cover_alignment.py` **9 项**，覆盖播放器到曲库的映射、只查当前曲库、按曲库缓存隔离、无源不猜、清理、过期结果拒绝、标签保留和只补空缺。离线测试从 88 项增加到 **90 项**。

### 录屏改为只录 Melora 窗口

- 采集从“Melora 所在显示器”改为 Windows Graphics Capture 的**窗口捕获**（`window_hwnd` 为 Melora 主窗口，`cursor_capture=False`）：桌面、其它软件、鼠标指针都不会入画；窗口被别的窗口遮挡、鼠标停在上面也仍然只录 Melora。`REC` 胶囊和设置面板都是独立窗口，本来就不在捕获范围内；`WDA_EXCLUDEFROMCAPTURE (0x11)` 仍保留作为整屏捕获场景的第二道保险。
- 歌词 HUD 是独立的透明窗口，窗口捕获抓不到它（尝试捕获 HUD 窗口会报 `Failed to convert item to GraphicsCaptureItem`）。现在主窗口每 33 ms 把 HUD 渲染成预乘 BGRA 快照，连同 HUD 相对主窗口的归一化矩形交给编码线程；编码线程在送进 libx264 前把 HUD 按输出分辨率透明合成到捕获帧的副本上，不修改共享捕获帧，停止补齐尾帧时复用已合成帧。录出的视频因此包含可视化、顶栏、歌词、当前歌曲和进度条，但不含桌面/其他软件/光标/`REC`。
- 设置 → 录屏 的“屏幕”改为“窗口”，分辨率改为跟随窗口：“跟随窗口（当前宽×高）”（默认）/ 720p / 480p 等，只列出不超过当前窗口高度的档位并保持窗口比例；窗口化时源是 1280×720 窗口，全屏时源是 1920×1080 屏幕。其余行为保留：30 fps、H.264 + AAC 48 kHz 立体声、系统声音可关、默认 C 盘“视频”文件夹、命名去重、磁盘空间/目录检查、录制中关窗先保存、自动收起设置面板、无临时文件残留。
- 测试：`tests/test_recorder.py` 增加 2 项 HUD 合成测试（alpha 混合且不修改捕获帧、缩放），并断言首个分辨率选项为“跟随窗口”；离线测试共 **90 项**。

### 验证（2026-12-31）

- 离线：`python -m unittest discover -s tests` **90 项全部通过**；`pyflakes` 无输出；`py_compile` 通过。
- 真实窗口审计（`_audit/live_v122_check.py`，**38 项全部通过**，记录在 `_audit/live_v122_check.json`）：真实 `VizWindow` + 真实设置页 + 真实 `Ctrl+Alt+R`。
  - 封面：三个曲库的真实响应分别得到上面的 41,167 / 6,436 / 8,352 字节和哈希；`preferred_source=None` 返回空；清理内存缓存后，`get_cached_song()` 仍能按曲库分别取回网易云和 QQ 两张不同封面；播放器标签 “Jasr / Mking” 不被歌词源的 “Jasr” 覆盖。真实网易云会话下 `cover_source` 为 `netease`，HUD 歌手与播放器一致。
  - 窗口录屏（带 440 Hz 测试音）：1280×720、30 fps、170 帧、5.70s、4,926,186 字节；AAC 48 kHz 立体声 5.70s、RMS 0.316、主频 440.0 Hz；`ffmpeg -f null -` 解码退出码 0。录制期间一个 500×420 的品红遮挡窗口（桌面上 >200,000 个匹配像素）和鼠标指针都盖在 Melora 上：4 个采样帧里品红像素为 0 / 0 / 1 / 0（那 1 个是封面插画自身的紫色，远小于遮挡窗口），HUD 区域亮像素 4,826 / 4,786 / 4,743 / 4,476——遮挡窗口、桌面和光标都没有入画，歌词/HUD 完整保留。
  - 全屏：源变为 1920×1080，选择 720p 并关闭声音，录出 1280×720、30 fps、96 帧、3.20s 的无声 H.264，仍含 HUD 且无遮挡像素。
  - 480p 录制中关窗：窗口先等待保存再关闭，产出 852×480、30 fps、67 帧、2.23s 的 MP4，仍含 HUD；无临时文件残留。
- 冻结版审计（`_audit/window_recording_check.py frozen`，**25 项全部通过**，记录在 `_audit/frozen_window_recording_check.json`）：对最终发布构建的 PyInstaller `Melora.exe`，只用真实 `Ctrl+Alt+R` 驱动。录出 1280×720、30 fps、268 帧、8.93s、10,776,439 字节的 MP4；AAC 48 kHz 立体声 8.90s、RMS 0.208、440 Hz 测试音（440 Hz 频带信噪比 52.99）；`ffmpeg` 解码退出码 0；音视频时长相差 0.03s。500×420 的品红遮挡窗口（桌面截图 210,000 个匹配像素）和鼠标指针盖在 Melora 上时，4 个采样帧的品红像素为 0 / 0 / 0 / 0，HUD 亮像素 2,742 / 2,665 / 2,538 / 2,352；REC 胶囊 `WDA=0x11`；无临时文件，`melora_crash.log` 为 0 字节；关闭主窗口后进程自然退出（退出码 0）；`--probe` 输出 `version=1.2.2`。冻结目录 252.2 MB / 947 文件（免安装 zip 944 文件）。

### 发布、安装与 CI（2026-12-31）

- 发布：`release.ps1 -Version 1.2.2 -NotesFile ...` 完成测试、构建、提交、打 tag、推送并创建 Release；GitHub Release v1.2.2 已发布并设为 Latest，5 个资产的大小与 SHA-256 与本地一致，v1.2.1 的 Release 与资产保持原样。提交：`86fa39e`（功能、测试与文档）和 `eb11178`（Release v1.2.2），tag `v1.2.2`。
- 产物：安装器 70,916,557 字节、SHA-256 `40CE2303A156F4FB69A37F734EA8DF41FE4E3C68C6A08BCA29D6A75DFCE713F7`；免安装 zip 104,013,665 字节 / 944 文件、`70D459A981530E4EEBB75439D915551D87CD08649C75C6C99432D56EC6184D99`；源码 zip 4,126,615 字节、`F570A84D65D3833B3FF68C1E497B5E64A9CD8F1BE58FA4BAFFEEE0A3AB2C6CB8`；两个演示视频哈希不变（`0C13A396…`、`EC57E9A5…`）。
- 安装器实机验证：静默覆盖本机 v1.2.1，退出码 0；Installed apps 的 `DisplayVersion` 为 `1.2.2`；`viz_config.json`（`D8FD07…`）、`lyric_offsets.json`（`1A10B1…`）、`网易云API.txt`（`661AAD…`）哈希不变；安装后立即检查 759 个 `lrc_cache` 文件全部保留（缺失 0、内容变化 0）；安装的 `Melora.exe` 与最终冻结版一致（`AECA1294F0B652DD1E1EF43CC7BE104BE9CF1B4DD838040ED116190AAD5AA11E`，8,591,107 字节）；安装版 README/CHANGELOG 为 v1.2.2，`melora_crash.log` 为 0 字节。随后启动安装版做录屏审计时，程序按既有的 `prune_cache` 策略把封面文件保留到 240 个（清理了 8 个较旧的封面；513 个歌词条目全部保留），这是 v1.2.1 已存在的缓存清理行为，不是升级删除。
- 安装版窗口录屏审计（`_audit/window_recording_check.py installed`，**25 项全部通过**，记录在 `_audit/installed_window_recording_check.json`）：1280×720、30 fps、188 帧、6.30s、7,824,747 字节；AAC 48 kHz 立体声 6.30s、RMS 0.219、440 Hz 测试音（频带信噪比 33.08）；遮挡窗口（截图 210,000 像素）和光标未入画，4 个采样帧品红 0 / 0 / 0 / 0、HUD 亮像素 2,458 / 2,189 / 1,897 / 1,880；`WDA=0x11`；无临时文件；正常退出（0）；`--probe` 输出 `version=1.2.2`。
- 桌面快捷方式：`C:\Users\31376\Desktop\Melora.lnk` → 安装版 `Melora.exe --gl`，图标为安装版 `assets\melora.ico`，说明已更新为 `Melora 1.2.2`；通过该快捷方式启动验证：进程路径为最新安装版、窗口正常响应、关闭干净。开始菜单快捷方式指向同一最新版。
- CI：发布提交 `eb11178` 的 `tests` run `52970445529` 为 success；本轮文档提交也会重新跑 CI。
### 还没做 / 已知限制

- 录屏只录 Melora 自己的窗口和歌词 HUD，不提供区域或窗口选择、摄像头、麦克风、画中画或 60 fps；固定 30 fps。窗口捕获依赖 Windows Graphics Capture（Windows 10 1903+，我在 Windows 10 22H2 实测），多屏和混合 DPI 未实测。
- 封面只来自播放器的 SMTC 缩略图或当前播放器对应的曲库（网易云、QQ 音乐、酷狗、酷我）。Spotify、Apple Music、Amazon Music 等没有对应曲库映射，没有 SMTC 缩略图时显示程序生成的占位封面，不去猜网页封面；曲库封面按标题、歌手、版本和时长严格匹配，但仍可能和某个具体版本或重制版不一致。
- 系统声音不可用时仍会保存无声视频；正常浮层标“仅画面”，停止后 HUD 和设置页会说明。
- 更早 Windows（早于 Windows 10 1903）不能使用 WGC 窗口捕获，这一版没有为它们提供整屏降级；Windows 11、多屏混合 DPI 仍未实测。

## v1.2.1 — 2026-12-31

**我的当前状态：v1.2.1 可用。我在 Windows 10 22H2（Build 19045）64 位上验证过；没有做代码签名；Windows 11、多屏混合 DPI 和录屏的多屏/混合 DPI 仍未实测。**

这一版在 v1.2.0 基础上加入内置录屏；v1.2.0 的新图标、轻量媒体快捷键、关于/更新、诊断、测试和发布工具全部保留。画面公式、着色器、粒子数量和 HUD 布局没有改。

### 内置录屏

- 新增 `recorder.py`：`Ctrl+Alt+R`（任何窗口）开始录屏，录制中再按一次同一个快捷键停止并保存。开始先显示 `REC --:-- | 准备中…`，收到第一帧后变成 `REC 00:12 | Ctrl+Alt+R 结束`；停止时显示 `REC 00:12 | 保存中…`，保存完成后 HUD 短暂显示 `录屏已保存：<文件名>`。
- 录制 Melora 所在的那块屏幕（整块屏幕，含鼠标指针和屏幕上原有的其它窗口），不是只录 Melora 窗口。屏幕由 Win32 的显示器枚举定位；显示器索引和画面尺寸用同一份枚举结果。
- 输出：默认到当前用户 C 盘的“视频”文件夹（`%USERPROFILE%\Videos`，文件名 `Melora_YYYY-MM-DD_HH-MM-SS.mp4`，重名加 `_2`）；可在 设置 → 录屏 更改文件夹、打开文件夹或恢复默认。默认分辨率跟随屏幕，可选不高于当前屏幕的 720p / 480p 等档位，按原屏幕比例缩放；默认 30 fps，MP4（H.264 + AAC 48 kHz 立体声）。系统声音默认通过 WASAPI 回环录制，可关闭只录画面。
- 编码链路：`windows-capture`（Windows Graphics Capture，独立采集线程）→ 最新帧槽 → `av`/libx264（`ultrafast`、CRF 21、`zerolatency`，30 fps，YUV420P）；系统声音在独立线程用 SoundCard 回环采集并实时编码成 AAC 边车 MP4；停止时把 H.264 与 AAC 两条流按时间戳复制合并（不二次编码），所以保存很快。编码失败或音频不可用会保留已录画面并在设置页说明。
- 提示浮层：`RecordingIndicator` 是独立的置顶、鼠标穿透、不抢焦点的窗口。它不用逐像素透明（`WA_TranslucentBackground`）的分层窗口（那会让 `SetWindowDisplayAffinity` 失败），而是不透明绘制；窗口区域用 Win32 `CreateRoundRectRgn` + `SetWindowRgn` 裁成圆角胶囊；显示后设置 `WDA_EXCLUDEFROMCAPTURE (0x11)`。**修正白框**：最早用 Qt `QBitmap`/`QRegion` 做蒙版，但它在当前 PyQt6 里没有真正裁切工具窗口，窗口仍是矩形并露出默认浅色窗口底，在提示条外形成一圈方形白框（用户指出）；现在改用原生区域，四角恢复为桌面/画面背景，并加了截图像素与 `GetWindowRgn` 检查防回归。在 1080p 实际录出的帧里，提示位置只剩桌面/画面本身，最近一次模板差异 40.53 / 40.83 / 42.12 / 41.38（多轮运行约 40–52；若提示入画会接近 0）。若系统不支持该标记，会在开始前短暂显示提示，录制期间隐藏浮层，保证提示不入画。
- 设置 → 录屏：增在“歌词源”和“关于”之间；包含输出文件夹（更改/打开/恢复默认）、分辨率、屏幕与输出信息（宽高、30 fps、H.264/AAC 或仅画面）、录制系统声音开关、开始/停止按钮和状态。设置即时保存到 `viz_config.json`（`record_dir`、`record_resolution`、`record_audio`）。录制期间控件锁定，改动下次生效。
- 录制时自动收起设置面板（它是置顶窗口，不收起会被录进整屏视频），停止并保存或启动失败后恢复。录制中关闭窗口会先停止、保存，再关闭程序；启动超时/失败、输出位置不是文件夹、磁盘空间不足（低于 150 MB）、目录不可写、没有收到画面或没有可用声音都有对应提示，不留下半截文件或临时点文件。
- 诊断：`--probe` 之外的 GUI 诊断 JSON 增加 `extra.recording`（状态、输出目录、分辨率、目标宽高、声音、当前输出文件）；`config` 摘要新增 `record_resolution` 与 `record_audio`（仍不写目录路径）；诊断文本新增“录屏”一行。关于页的快捷键说明补上 `Ctrl+Alt+R`。
- 工程：`requirements.txt` 新增 `av>=19,<20`、`windows-capture>=2.0,<3`；`Melora.spec` 改为使用新的 `installer/hooks/hook-av.py`：只收集 PyAV 编译后的 `.pyd`、`__init__.py`/`about.py` 和 `av.libs` 数据，避开 contrib 钩子分析 PyAV 的 Cython `.py` 源码时引入的 Cython、IPython、Matplotlib、Pandas、SQLAlchemy 等无关包（约 220 MB）；`av.libs` 只作为数据保留一份，不再重复作为 binary 收集；同时排除 `cv2`、`Cython`、`IPython` 等无用包（OpenCV 约 110 MB，不打包）。`recorder.py` 在冻结版里用最小 stub 满足 windows-capture 对 cv2 的导入。冻结版 248.5 MB / 932 文件（朴素打包 405.7 MB；v1.2.0 原冻结版 184.8 MB）。`THIRD_PARTY_NOTICES.md` 补 PyAV/FFmpeg（含 x264/x265 等 GPL 库与源码链接）和 windows-capture 的 MIT 许可。

### 验证（2026-12-31）

- 离线测试：`python -m unittest discover -s tests` **79 项全部通过**（原 66 项 + 新增 `tests/test_recorder.py` 13 项）；`pyflakes` 无输出；`py_compile` 通过。新增测试覆盖默认路径、分辨率/比例、只降不升、命名去重、H.264+AAC 合并后的流/帧数/采样数，以及配置持久化和诊断不泄漏目录。
- 真实窗口审计（`_audit/live_recording_check.py`，**64 项全部通过**）：真实 `VizWindow` + 真实设置页 + 真实 `Ctrl+Alt+R`。
  - 1080p/30 fps 全屏可视化录制 7.30s：219 帧、12,459,474 字节；AAC 48 kHz 立体声 7.322s，RMS 0.232，跳过开头后的主频 440.0 Hz（测试音）；`ffmpeg -f null -` 解码退出码 0；音视频时长相差 0.022s。录制期间 GUI 音频分析同时在跑。
  - 提示浮层：录制中 `GetWindowDisplayAffinity` 为 `0x11`，`WA_TranslucentBackground` 为假，原生窗口区域类型为 COMPLEXREGION（圆角）；录出的 1080p 帧在提示位置（840,18,1080,64）与提示模板的平均绝对差为 40.53 / 40.83 / 42.12 / 41.38（4 个采样帧；多轮运行约 40–52），确认未入画。屏幕截图里提示条四角像素与旁边桌面背景一致（如 (3,4,6) 对 (3,4,6)），没有白框。
  - 720p 无声（从设置按钮开始）：1280×720、30 fps、95 帧、3.167s、2,310,427 字节，无音轨；用同一个 `Ctrl+Alt+R` 停止。设置自动收起并在保存后恢复。
  - 480p 录制中关窗：窗口在保存完成前保持打开，保存后关闭（约 0.23s）；852×480、65 帧、2.167s，无音轨，无临时文件残留。
  - 异常路径：输出位置指向一个已存在的文件时提示“无法开始录屏：输出位置不是文件夹：…”，不生成新文件，提示隐藏，设置面板恢复，状态回到未录制。
  - 配置：录制目录、分辨率、声音开关均写入 `viz_config.json` 并在设置页回显；目录变化后预览尺寸同步（1920×1080 → 1280×720 → 852×480）；“更改…”按钮选择的文件夹会生效，“恢复默认位置”回到 C 盘 Videos。
  - 快捷键隔离：真实 `Ctrl+Alt+R` 不会触发窗口内 `R` 的重取歌词/封面。
- 冻结版审计（`_audit/frozen_recording_check.py`，**19 项全部通过**）：PyInstaller 打包后的 `Melora.exe` 只靠真实全局热键操作，未导入源码。
  - 录出 1920×1080、30 fps、139 帧、4.644s、8,545,495 字节的 MP4；AAC 48 kHz 立体声 4.644s，RMS 0.254，主频 440.0 Hz；`ffmpeg` 解码正常；音频与视频时长一致。重建后的第一次冷启动“准备中…”约 3.8–4.4s，系统缓存后约 1.0–1.2s。
  - 冻结版提示窗 `WDA_EXCLUDEFROMCAPTURE=0x11`，录屏帧中提示位置与模板差异 49.24–49.30，未入画；关闭主窗口后进程正常退出（退出码 0），`melora_crash.log` 为 0 字节，无临时文件。
  - 包内：`windows_capture.pyd`、`av.libs\avcodec-*.dll` 与 `libx264-*.dll` 各一份；`cv2` 不存在；不再包含 Cython/IPython/Matplotlib/Pandas/SQLAlchemy。冻结目录 248.5 MB。

### 发布、安装与 CI（2026-12-31）

- 发布：`release.ps1 -Version 1.2.1 -NotesFile ...` 完成测试、构建、提交、打 tag、推送；GitHub Release v1.2.1 已发布并设为 Latest，5 个资产的大小与 SHA-256 与本地一致，v1.2.0 和 v1.1.1 的 Release 与资产保持原样。提交：`b08622a`（功能）和 `3044129`（Release v1.2.1），tag `v1.2.1`。
- 产物：安装器 70,895,142 字节、SHA-256 `C7BDEF63DEA468DF6F0F4024C99765D42716CE015F1D67C264CD4B73C597AB0C`；免安装 zip 103,997,118 字节 / 944 文件、`EC17325B983951E9461C9B3D73905BF8A0BEC998511D316D419D1DA683DFDD09`；源码 zip 4,111,561 字节、`EA3D8509F8418D7877C0AFF0E5A53C4CAA4BB98B1F6FD50D9DDCE4D897F17C6B`；两个演示视频哈希不变。
- 安装器实机验证：静默覆盖本机 v1.2.0，退出码 0；“应用和功能”显示 `Melora 1.2.1`；`viz_config.json`（`D8FD07…`）、`lyric_offsets.json`（`1A10B1…`）、`网易云API.txt`（`661AAD…`）哈希不变，744 个 `lrc_cache` 文件全部保留；安装的 `Melora.exe` 与构建产物一致（`97184BF7F549175AA5DA85DFB0446F00137F831507CDF3D9C45F5AF19E0373F3`）；安装版 README/CHANGELOG 为 v1.2.1。
- 安装版录屏审计（`_audit/installed_recording_check.py`，**20 项全部通过**）：1080p/30 fps、269 帧、8.967s、13,493,157 字节；AAC 48 kHz 立体声 8.9s、RMS 0.223、主频 440.0 Hz；提示窗 `WDA=0x11`，录屏帧中提示位置与模板差异 49.29–49.31，未入画；无临时文件；正常退出（0）；`--probe` 输出 `version=1.2.1`。
- 桌面快捷方式：`C:\Users\31376\Desktop\Melora.lnk` → `C:\Users\31376\AppData\Local\Programs\Melora\Melora.exe --gl`，图标取安装版 `assets\melora.ico`，说明 `Melora 1.2.1`；通过该快捷方式启动验证：进程路径为最新安装版、窗口正常响应、关闭干净。开始菜单快捷方式指向同一最新版。
- CI：发布提交 `3044129` 的 `tests` run `52963762768` 为 success；后续文档提交也会重新跑 CI。
- 发布脚本修复：`release.ps1` 最后追加哈希时，Windows PowerShell 5.1 把无 BOM 的 UTF-8 脚本按 ANSI 读，中文格式串吞掉了 `{1}` 占位符，报 “Input string was not in a correct format”；构建、提交、tag、推送均已成功，Release 由我按相同内容手动补齐。脚本现已改成 ASCII `-f` 格式串并保存为 UTF-8 with BOM，下一次发布直接可用。

### 还没做 / 已知限制

- 只录 Melora 所在屏幕的整块画面，不提供窗口/区域选择、摄像头、麦克风、画中画或 60 fps；屏幕上的其它窗口、鼠标指针、Melora 的 HUD/顶栏会入画（提示浮层和设置面板除外）。
- 多屏和混合 DPI 没有实机验证；本机只有一块 1920×1080、100% 缩放的屏幕。提示浮层排除依赖 Windows 10 2004+；更老的系统走“开始前短暂提示、录制中不显示”的降级路径，未实机验证。
- 系统声音不可用时仍会保存无声视频；正常浮层标“仅画面”，停止后 HUD 和设置页会说明。没有音频设备或声音设备被独占时会走这条路径。
- v1.2.0 的 Release、安装包和已下载文件保持原样；v1.2.1 是新的 Latest。

## v1.2.0 — 2026-12-31

**我的当前状态：v1.2.0 可用。我在 Windows 10 22H2（Build 19045）64 位上验证过；没有做代码签名；Windows 11 / 多屏混合 DPI 仍未实测。**

### 新图标与统一

- 换成「M 轨道」：深空渐变底 + 发光 M + 中心星点 + 粒子环（`assets/melora.ico`，另导出 `assets/melora.png` 512px）。这套图标来自我看到的实际画面和 Melora 的首字母，不再用原来的漩涡和手绘橙色 ♪。
- exe、安装器、快捷方式、窗口、托盘现在共用同一枚图标；托盘只在资源缺失时才回退到手绘图标。ICO 包含 16/20/24/32/40/48/64/128/256 九个尺寸，并设置 `AppUserModelID = hz4922204.Melora`，让任务栏固定和分组使用同一个图标。

### 轻量媒体快捷键

- 窗口聚焦时：`Space` 播放/暂停，小键盘 `4`/`6` 上一首/下一首。全局（任何窗口下）：`Ctrl+Alt+Space` 播放/暂停，`Ctrl+Alt+小键盘 4`/`6` 上一首/下一首。不添加常驻按钮或歌单界面；按住按键不会连发（窗口内忽略 auto-repeat，全局用按下/松开边沿）。
- 控制只针对当前播放器：优先调用它的 SMTC 传输控制（`try_toggle_play_pause_async` / `try_skip_next_async` / `try_skip_previous_async`）；有多个播放器时按“当前曲目 + 播放器 + 是否播放”匹配会话，匹配不到就不猜别的会话。
- 本机网易云 3.1.45.205680 实测播放时也没有 SMTC 会话：这种情况下回退到系统媒体键（`VK_MEDIA_PLAY_PAUSE` / `NEXT` / `PREV`），并且只在没有其它媒体会话正在播放时回退；实测 QQ 后台暂停（有会话、状态 5）时媒体键仍然到达正在播放的网易云，QQ 保持暂停。有其它播放器正在播放时不会冒险发送媒体键，避免误控。HUD 短暂显示“已暂停 / 已播放 / 已切换播放状态 / 上一首 / 下一首”，失败时显示“当前播放器没有响应媒体控制”。

### 关于 / 更新 / 诊断

- 设置面板新增「关于」：显示新图标、版本号（来自新的 `melora_version.py`）；启动约 6 秒后在后台检查一次 GitHub 最新 Release，只有发现新版才在 HUD 短暂提示，不弹窗、不阻塞；也可手动“检查更新 / 打开发布页”。更新检查只访问 GitHub 公开 API，不发送账号、令牌或播放内容；离线、超时、限流或返回异常只在手动检查时显示原因。
- 设置面板新增「诊断」：当前播放器、本地时钟、歌词行数/当前行/单曲偏移/全局延迟、音频设备、低功耗、歌词源、令牌是否已配置（只有布尔值）和歌词缓存文件数；可刷新、导出 JSON、打开数据目录。导出只写版本、状态、配置摘要与计数，不含令牌、歌词正文或封面字节。
- `--probe` 输出的 JSON 增加 `version`、`platform`、`config`、`tokens`、`ui`、`extra` 字段，并保留原来的 `time` / `smtc` / `local`；GUI 里的诊断导出用同一套结构（`diagnostics.collect_diagnostics`）。`player_local.snapshot()` 增加可选 `max_age`，GUI 用 2.5 秒，探针仍用 10 秒。

### 测试与工程

- 新增 `updates.py`、`diagnostics.py`、`melora_version.py` 及 `tests/test_updates.py`、`tests/test_diagnostics.py`、`tests/test_release_metadata.py`、`tests/test_media_control.py`；离线测试从 37 项增加到 **66 项**。
- 新增 `.github/workflows/tests.yml`：在 `windows-latest` 上跑离线测试、`layer_selfcheck.py`、`native/verify_native.py` 和字节编译。仓库第一次有 CI。
- 新增 `installer/release.ps1` 和 `installer/make_zip.py`：校验版本/工作区/标签、更新 `melora_version.py` 与 `installer/Melora.iss`、跑测试、构建安装包、生成免安装版和源码包、算 SHA-256、提交/打 tag/推送并创建 GitHub Release；`-BuildOnly` 只构建不上传。发布说明默认从 `CHANGELOG.md` 的 `## vX.Y.Z` 段落提取，也可用 `-NotesFile` 指定。
- `README`、`README.zh-CN.md`、`docs/API.md`、`installer/README.md` 同步更新；修复了 `main.py` 里未使用的 `QFontMetricsF` 导入。

### 验证（2026-12-31）

- `python -m unittest discover -s tests`：**66 项全部通过**；`layer_selfcheck.py` 6/6；`native/verify_native.py` 通过（最大顶点误差 `3.34e-5`、拖尾误差 `2.65e-6`）；pyflakes 无输出。
- 真实 Melora 窗口 + 真实设置面板（`_audit/live_v112_check.py`）27 项检查全部通过：窗口/托盘图标加载、ICO 九种尺寸、AppUserModelID、四个设置页签、关于页图标与版本、自动更新检查（发布前当前 1.1.1 已是最新）、手动检查、诊断面板与 JSON 导出、窗口内 `Space`/小键盘 `6`/`4` 映射、全局 `Ctrl+Alt+Space`/小键盘 `6`/`4` 映射。
- 媒体控制实测：网易云《Give Me More (Just Rawer)》经系统媒体键回退连续暂停/继续、下一首（`Give Me More` → `i want`）和上一首（回到 `Give Me More`）；QQ 音乐 22.22 有 SMTC 会话时直接走 `try_toggle_play_pause_async`，暂停后恢复为播放成功。没有新增任何常驻媒体按钮。
- 发布与构建（2026-12-31）：`release.ps1 -Version 1.2.0 -NotesFile ...` 更新版本号、跑测试、构建、提交/打 tag、推送并创建 Release。产物：安装器 52,222,060 字节、SHA-256 `335EC497E6AA80B50B71C7E28A83B149BAB12DDFDC3EBB21CE09787FBA69C0EA`；免安装 zip 75,862,203 字节 / 870 文件、`0B4A776947C2925D8171BBFF968D0952EB4E9178D3CAA5C483F8339B438E9A66`；源码 zip 4,072,076 字节、`4DA8DAE50C02722C53A14538BFDD0DADDF940A6BE9ECB4E660B7AA0D795557A3`；两个演示视频哈希与 v1.1.1 相同。GitHub Release v1.2.0 已发布、设为 Latest，5 个资产的大小和 SHA-256 与本地一致；v1.1.1 的 Release 和资产保持不变。提交：`4a28da8`（功能）和 `0f8d53c`（Release v1.2.0），tag `v1.2.0`。
- 安装器实机验证（2026-12-31）：静默覆盖本机 v1.1.1，退出码 0；“应用和功能”显示 `Melora 1.2.0`；`viz_config.json`、`lyric_offsets.json`、`网易云API.txt` 的 SHA-256 与升级前一致，744 个 `lrc_cache` 文件全部保留；安装的 `Melora.exe` 与构建产物哈希一致（`0D7EE29056B955556BEA2015B45881B3126049D0B73D0E0E3BE46A3748ACA84E`）。安装后的 `Melora.exe --gl` 启动出可见的 1280×720 窗口、正常渲染当前歌曲并干净退出，`melora_crash.log` 为 0 字节；安装版 `--probe` 输出 `version=1.2.0`，仍包含 `smtc` / `local` 等字段。
- CI：推送 `main`（`0f8d53c`）后，`.github/workflows/tests.yml` 的 run `52952925608` 在 `windows-latest` 上完成并成功。发布过程中发现 gh 的 OAuth token 需要 `workflow` scope 才能推送 `.github/workflows/tests.yml`，已通过 `gh auth refresh -h github.com -s workflow` 重新授权（当前 scopes：`gist`, `read:org`, `repo`, `workflow`）。
- 诊断导出实机文件见 `_audit/live_v112_diagnostics.json`；窗口/图标与检查记录见 `_audit/live_v112_check.json`。

### 仍未解决

- 网易云 3.1.45 没有 SMTC 会话，媒体控制走系统媒体键；如果同时有其它播放器正在播放，这个回退会被跳过并提示失败（后台暂停的会话不阻挡）。
- QQ 的窗口回退仍是秒级；QQ 的下一首/上一首在只有一首歌的测试列表里无法确认效果（SMTC 的 skip 调用返回成功）。
- 酷我 9.6.0.0 暂停时拖动仍要恢复播放才更新；网易云特征码只验证 3.1.45.205680；Windows 11 / 多屏混合 DPI 仍未实测；程序仍未签名。
- `docs/preview.png` 的占位封面仍是旧图标同款的漩涡。

### English summary

I released Melora v1.2.0 on GitHub (installer, portable zip, source zip and the two unchanged demo videos; v1.1.1 remains available). This release brings a new "M orbit" icon (dark aurora tile, glowing M, central star and particle ring) shared by the exe, installer, shortcuts, window and tray, with nine ICO sizes and an AppUserModelID; lightweight media hotkeys (window-focused Space / numpad 4–6, global Ctrl+Alt+Space / Ctrl+Alt+numpad 4–6) with no playlist or persistent buttons, using the current player's SMTC transport controls and a guarded system-media-key fallback for players without a session (NetEase 3.1.45 in my testing); a Settings → About tab with the version and a quiet automatic GitHub release check; a Settings → Diagnostics tab with a sanitised summary and JSON export; GitHub Actions offline tests; and a PowerShell release script. The offline suite is now 66 tests, all passing, and a live window check passed 27 items including real NetEase pause/resume/previous/next and both hotkey layers. The v1.2.0 installer was installed over v1.1.1 with settings, per-song offsets, tokens and all 744 cache files retained; the CI workflow passed on the release commit.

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
