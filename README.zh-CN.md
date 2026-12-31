# Melora

<img src="assets/melora.png" width="88" align="right" alt="Melora 图标">

这是我在 Windows 上做的桌面音乐可视化工具。它捕获系统正在播放的声音，读取 Windows 媒体会话中的歌曲信息，把音频变成 GPU 粒子环，并显示同步歌词和专辑封面配色。

[English](README.md)

![Melora 演示](docs/demo.gif)

[演示视频（1080p）](https://github.com/hz4922204-lgtm/Melora/releases/download/v1.2.0/Melora-demo-1080p.mp4) · [竖屏 9:16](https://github.com/hz4922204-lgtm/Melora/releases/download/v1.2.0/Melora-demo-vertical-1080x1920.mp4)。视频使用原创合成演示音轨《星尘引力》和原创封面。

## 当前版本状态

**v1.2.0 · 2026-12-31 · 可用**

- 平台：面向 Windows 10 / 11 64 位；我在 Windows 10 22H2（Build 19045）上实测。
- 下载：[GitHub Releases](https://github.com/hz4922204-lgtm/Melora/releases/latest)。
- 这一版我换了新图标（深空底 + 发光 M + 星点 + 粒子环，统一 exe、安装器、快捷方式、窗口和托盘），加了轻量媒体快捷键（窗口内空格/小键盘 4/6；全局 Ctrl+Alt+空格/小键盘 4/6，不加常驻按钮或歌单），加了设置 → 关于（版本 + 后台检查更新）和设置 → 诊断（状态面板 + 导出），并补了 GitHub Actions 测试和发布脚本。v1.1.1 的歌词时钟、全局延迟补偿和各播放器本地兜底全部保留；画面公式、着色器、粒子数量和 HUD 布局没有改。
- 支持播放器：网易云音乐、QQ 音乐、酷狗音乐、酷我音乐、Spotify、Apple Music、Amazon Music，以及其他提供 SMTC 的播放器。
- 我实际测过：网易云音乐 3.1.45.205680（SMTC 时间轴不可用，使用只读引擎时钟；在真实 Melora 窗口上用真实鼠标验证了播放中拖动、暂停、暂停中拖动和恢复；媒体快捷键经系统媒体键完成暂停/继续/上一首/下一首）、QQ 音乐 22.22（SMTC 播放/暂停与媒体控制；最小化和隐藏到托盘后的窗口时间标签也能读）、酷狗音乐 20.1.71.28046（UIA 进度条播放/暂停；最小化和隐藏到托盘后仍可读）、酷我音乐 9.6.0.0_W1（PlayerCore 只读位置）。设置 → 关于/诊断、更新检查、诊断导出和两类快捷键也在真实窗口里验证过；离线测试 66 项。
- Spotify、Amazon Music、Apple Music：我已安装并接入，实际播放需要登录对应账号；我目前没有拿到登录后的播放实测数据。
- 已知限制（v1.2.0 安装包）：网易云的只读时钟依赖 3.1.45.205680 这一版的写入特征，客户端升级后可能失效并自动回退；QQ 的窗口时间标签回退是秒级精度（SMTC 时间轴可用时仍优先，窗口最小化或隐藏时也能读）；酷狗主窗口最小化或隐藏到托盘后 UIA 滑块仍可读，窗口被销毁或 UIA 暂时不可用时回退到最后位置加单调时钟；酷我 9.6.0.0 在暂停时拖动进度条，PlayerCore 的新位置要等恢复播放才更新；自动检查更新需要访问 GitHub API，离线或限流时静默失败；媒体快捷键只控制当前播放器，没有歌单浏览；我还没有做代码签名。显示修复我在 Windows 10 1920×1080 上实测过；Windows 11 单屏 150% 的验证是合并前的记录，我没有在 Windows 11 上单独复测，多屏混合 DPI 也没有实测。

完整变更见 [CHANGELOG.md](CHANGELOG.md)。

## v1.2.0 更新（2026-12-31）

这一版我把下面这些改动一起发布；下载和 SHA-256 见 [v1.2.0 Release](https://github.com/hz4922204-lgtm/Melora/releases/tag/v1.2.0)：

- 新图标：深空渐变底 + 发光 M + 中心星点 + 粒子环；统一用于 exe、安装器、快捷方式、窗口和托盘（原来托盘是手绘的橙色 ♪），补齐 16/20/24/32/40/48/64/128/256 尺寸，并设置 AppUserModelID，让任务栏固定和分组使用同一图标。
- 轻量媒体快捷键：窗口聚焦时 `Space` 播放/暂停、小键盘 `4`/`6` 上一首/下一首；全局用 `Ctrl+Alt+Space`、`Ctrl+Alt+小键盘 4/6`。不添加常驻按钮或歌单界面。控制优先走当前播放器的 SMTC 传输控制；本机网易云 3.1.45 没有 SMTC 会话时回退到系统媒体键；只有在没有其它媒体会话正在播放时才回退，避免误控别的播放器（后台暂停的 QQ 会话不会挡住回退）。
- 设置 → 关于：显示图标和版本；启动约 6 秒后在后台检查一次 GitHub 最新 Release，只有发现新版时才在 HUD 短暂提示，不会弹窗；也可以手动“检查更新”或“打开发布页”。
- 设置 → 诊断：显示当前播放器、本地时钟、歌词和音频状态；可以导出不含令牌、歌词正文和封面内容的 JSON，或打开数据目录。`--probe` 的 JSON 也增加了版本、平台、配置摘要等字段，并保留原来的 `smtc` / `local`。
- 工程：新增 `.github/workflows/tests.yml`（Windows 上跑离线测试、分层自检和原生构帧对照）和 `installer/release.ps1`（更新版本号 → 测试 → 构建安装包与压缩包 → 计算 SHA-256 → 提交、打 tag、推送 → 创建 Release；支持 `-BuildOnly` 只构建不上传）。
- 验证：离线测试从 37 项增加到 **66 项**，全部通过；真实窗口里验证了窗口内/全局快捷键、网易云的真实暂停/继续/切歌、自动与手动更新检查、诊断面板与导出。
- 发布与安装验证（2026-12-31）：v1.2.0 已发布到 GitHub Release，5 个资产的大小和 SHA-256 与本地一致；安装器静默覆盖本机 v1.1.1 成功，“应用和功能”显示 `Melora 1.2.0`，配置、每首歌偏移和令牌哈希不变，744 个歌词缓存文件保留；安装版能启动、渲染当前歌曲并干净退出，`--probe` 输出 `version=1.2.0`；CI 在发布提交上通过。

## 功能

- OpenGL 粒子渲染。星河画面是 Melora 唯一的可视化。
- WASAPI loopback 捕获系统输出，不依赖麦克风。
- Windows SMTC 读取标题、歌手、播放位置、时长和专辑图；SMTC 不可用时用播放器窗口标题兜底。
- 音频驱动通道：鼓点、低频、人声、高频瞬态、钢琴/拨弦、声场宽度、频谱质心。
- 歌词 HUD 逐行高亮；有 YRC、KRC 或 TTML 时间轴时按逐字时间推进。
- 按完整标题、歌手、版本标记和时长严格匹配歌词与封面，结果缓存在本地。
- 歌词来源：网易云、酷狗、酷我、QQ 音乐、LRCLIB、Spotify、Apple Music、Amazon Music。
- 对媒体会话不完整的播放器做本地兜底：酷狗 UI Automation 只读进度条（窗口最小化或隐藏到托盘后仍可读）；酷我 PlayerCore 只读位置（版本限定）；网易云 `cloudmusic.dll` 只读引擎时钟（特征扫描，不写入进程、不注入）；QQ 在 SMTC 时间轴缺失时读取窗口时间标签（窗口最小化或隐藏时也可读）。本地采样会识别暂停/恢复和进度条跳转，并让歌词时钟在跳转后立即重新对齐；正在播放的本地时钟优先于其它播放器后台暂停的 SMTC 会话。
- 设置面板：通道增益、预设、输出设备、低功耗模式、全局输出延迟补偿、歌词源开关、在线来源检测和令牌导入。
- 设置 → 关于与诊断：版本号、手动/自动更新检查、当前状态面板和诊断 JSON 导出。
- 轻量媒体快捷键：空格/小键盘切歌，不提供歌单或常驻媒体按钮。

## 运行环境

- Windows 10 或 Windows 11，64 位。
- 我的测试环境：Windows 10 22H2（Build 19045）、Python 3.12.8。显示修复另有一份合并前的 Windows 11 单屏 150% 验证记录，我没有在 Windows 11 上单独复测；程序保留 SMTC、WASAPI loopback、Qt 和窗口标题回退。
- 需要可用的 OpenGL 驱动；OpenGL 启动失败时显示错误提示。
- 依赖见 `requirements.txt`。测试版本：PyQt6 6.11.0、numpy 2.5.3、Pillow 12.3.0、psutil 7.2.2、SoundCard 0.4.6、pywin32 312、winsdk 1.0.0b10、pywinauto 0.6.9。

## 安装与启动

### Windows 安装包 / 免安装版（不需要 Python）

普通用户建议使用独立版本：

- **安装包**：从 [GitHub Releases](https://github.com/hz4922204-lgtm/Melora/releases/latest) 下载 `Melora-Setup.exe` 并双击。按当前用户安装到 `%LOCALAPPDATA%\Programs\Melora`，自动创建桌面和开始菜单快捷方式，注册 Windows“应用”里的卸载项，并启动 Melora。无需管理员权限，也无需安装 Python。
- **免安装版**：下载独立版 zip，解压后直接运行 `Melora.exe`，不依赖系统里的 Python 或 pip。

独立版使用 PyInstaller 构建，已经打包 CPython、PyQt6、numpy、winsdk、SoundCard 等依赖。当前没有代码签名，新系统首次运行可能出现 SmartScreen“未知发布者”提示。

安装器使用 Inno Setup 6.7.4。安装会关闭正在运行的 Melora；升级会保留 `lrc_cache/`、`viz_config.json`、`lyric_offsets.json` 和令牌文件。卸载时可以选择同时删除这些本地数据。

### 从源码运行

```powershell
py -m pip install -r requirements.txt
python main.py --gl
```

也可以直接双击 **`启动.bat`**。

如果出现 `ModuleNotFoundError: No module named 'PyQt6'`，说明脚本调用到的 `python` 没装依赖。可以直接使用上面的独立版；如果继续用源码，建议用 Python 3.12 安装：`py -3.12 -m pip install -r requirements.txt`。

`启动.bat` 直接启动 OpenGL 星河画面（`python main.py --gl`）。

安装器会创建桌面和开始菜单快捷方式。从源码启动只运行程序，不创建也不修改快捷方式。

## 语言

Melora 根据系统界面语言自动选择：中文系统显示中文，其他系统显示英文。也可以覆盖设置：

```powershell
python main.py --gl --lang en
$env:MELORA_LANG = "zh"; python main.py --gl
```

设置面板和 HUD 跟随检测到的语言；歌词内容仍由所选来源返回原文。

## 操作

| 操作 | 作用 |
| --- | --- |
| 顶栏 `SET`、`Ctrl+Alt+G`、托盘“设置” | 打开调音台与歌词源设置 |
| 顶栏 `FULL` / `WIN` | 进入全屏 / 返回窗口 |
| 顶栏 `LOCK`、`Ctrl+Alt+L` | 锁定或解除鼠标穿透 |
| `Ctrl+Alt+Y`，窗口聚焦时按 `Y` | 获取并切换候选歌词版本 |
| `+` / `-` | 当前歌曲的歌词偏移 ±0.25 秒 |
| `0` | 当前歌曲的歌词偏移归零（不清全局延迟补偿） |
| `L` | 把当前句的起点对齐到此刻（会算上全局延迟补偿） |
| `R` | 清除当前歌曲失败缓存，同时重新获取歌词**和封面** |
| `Esc` | 退出全屏/解除锁定；窗口模式下关闭程序 |
| `Ctrl+Alt+Q` | 退出 |
| 托盘菜单 | 显示、解除锁定、设置、重新获取歌词/封面、退出全屏、退出 |
| `Space`（窗口聚焦时） | 播放 / 暂停 |
| 小键盘 `4` / `6`（窗口聚焦时） | 上一首 / 下一首 |
| `Ctrl+Alt+Space`（任何窗口） | 播放 / 暂停 |
| `Ctrl+Alt+小键盘 4` / `6`（任何窗口） | 上一首 / 下一首 |

锁定后全局热键仍然有效。顶栏和 HUD 在鼠标移动时出现，闲置后自动隐藏。

如果歌词稳定地早于或晚于实际听到的声音，可打开 设置 → 调音 → 歌词同步，调整“全局输出延迟补偿”：正值让歌词延后，负值让歌词提前，范围 ±1000 ms，0 为关闭。它只移动歌词时钟，不改变音频输出，并对所有歌曲生效。`L` 现在会把当前句的起点设到按下时的位置，反复按不会继续向前漂移。

媒体快捷键只控制当前播放器：优先调用播放器的 SMTC 传输控制；本机网易云 3.1.45 没有 SMTC 会话时使用系统媒体键，并且只在没有其它媒体会话正在播放时这样做，避免误控别的播放器（实测 QQ 后台暂停时媒体键仍到达正在播放的网易云）。小键盘 NumLock 关闭时，小键盘 4/6 会按方向键处理。按 `Space` 和全局组合键时，HUD 会短暂显示“已暂停 / 已播放 / 已切换播放状态 / 上一首 / 下一首”；不支持媒体控制的播放器会提示失败，不会强行模拟鼠标点击。

## 歌词来源

“歌词源”页签列出所有内置来源。打开该页签时会自动检测，也可点“检测已启用来源”手动重测。

| 来源 | 时间轴 | 说明 |
| --- | --- | --- |
| 网易云音乐 | YRC；或按网易云歌曲 ID 查询 AMLL TTML | `MUSIC_U` 令牌可选 |
| 酷狗音乐 | KRC 逐字 | 本地解密 KRC |
| 酷我音乐 | LRC 逐行 | 搜索与歌词接口 |
| QQ 音乐 | LRC；或按 QQ 歌曲 ID 查询 AMLL TTML | |
| LRCLIB | LRC 逐行 | 国际曲库 |
| Spotify | color-lyrics；或按 Spotify ID 查询 AMLL TTML | 自动尝试访客令牌；不可用时回退 LRCLIB |
| Apple Music | iTunes 目录匹配 + AMLL TTML | 自动选择中文/日文/英文区域；失败回退 LRCLIB |
| Amazon Music | LRCLIB 逐行 | 通过播放器元数据识别；Amazon 没有可直接使用的公开歌词 API，因此使用国际歌词回退 |

匹配会校验完整标题、歌手、版本标记和时长；有逐字时间轴时优先逐字数据。普通 LRC 只有行时间，只能按行插值。

第三方接口会随服务端、地区和网络状况变化；来源检测显示的是实际连接结果。

### 封面与播放器信息

当前歌曲的标题、歌手、进度和时长优先从 Windows 媒体会话（SMTC）读取；不提供 SMTC 的播放器使用窗口标题兜底。QQ 音乐 22.22 在播放时提供有效的 SMTC 位置和时长；如果某个构建的时间轴为 0 或缺失，Melora 还会读取 QQ 主窗口中的 `mm:ss` 时间标签，窗口最小化或隐藏到托盘后仍可读取。酷狗 20.1.71.28046 的 SMTC 时间轴不可用，Melora 因此读取主窗口的进度 Slider（UI Automation），窗口最小化或隐藏到托盘后仍可读取。酷我 9.6.0.0 没有 SMTC 会话，使用窗口标题和 PlayerCore 位置（版本限定、只读）。本机网易云 3.1.45.205680 不提供可用的 SMTC 时间轴，Melora 因此使用 `cloudmusic.dll` 中唯一的写入特征定位引擎播放时间，只读读取；最小 SMTC 会话缺少时间轴时也会使用它。读取这些信息不需要各播放器的专用 SDK。SMTC 的播放状态会立即反映暂停/继续；酷狗、酷我、QQ 和网易云的本地兜底会从位置变化里识别暂停、恢复和拖动跳转，并通过采样序号触发歌词时钟立即重对齐；歌词晚到时也会按当前最新位置重新对齐。其它播放器后台暂停的 SMTC 会话不会遮住正在播放的本地时钟。酷我在暂停状态下拖动进度条时，PlayerCore 的旧位置要等恢复播放才更新，此时会在恢复后同步。

封面单独处理：优先使用播放器通过 SMTC 提供的专辑图；没有时并行查询网易云、QQ 音乐、酷狗、酷我、iTunes 目录和 Deezer。酷狗取搜索结果的 `union_cover`，酷我用 `artistpicserver` 接口，全部在后台下载。切歌时会先立即显示生成的占位封面，真实封面到达后替换。

本地读取细节、可选的 CDP 命令、接口地址和令牌格式见 [docs/API.md](docs/API.md)。

我在这台机器上做过端到端验证：网易云音乐 3.1.45（SMTC 标题/歌手/状态/位置/时长，这条链路我之前验证过）、QQ 音乐 22.22、酷狗 20.1.71、酷我 9.6.0.0_W1；酷我暂停/恢复、播放中拖动进度条和本地文件都验证过。Spotify 1.3.14 与 Amazon Music 9.4 我已经安装，但目前没有登录后的播放实测数据；Apple Music 1.1795.14597.0 已安装并接受许可协议，同样需要登录 Apple ID 后才有播放数据。Amazon Music 没有公开歌词 API，所以我用播放器元数据加 LRCLIB 回退。

### 可选令牌

不配置令牌也可以使用公开歌词搜索。

- 网易云：`MUSIC_U`。在设置窗口导入/粘贴，放到 `main.py` 同目录的 `网易云API.txt`，或者设置 `MELORA_NETEASE_TOKEN`（仍兼容旧的 `SILKCONTOUR_NETEASE_TOKEN`）。
- Spotify：访问令牌。在设置窗口导入/粘贴，放到 `main.py` 同目录的 `spotify_token.txt`，或者设置 `SPOTIFY_ACCESS_TOKEN`。

## 本地数据

程序会在这些位置保存本地文件：

- `lrc_cache/`：歌词与封面缓存。
- `viz_config.json`：通道增益、音频设备、低功耗模式、全局输出延迟补偿和歌词源选择。
- `lyric_offsets.json`：每首歌的歌词偏移。
- 诊断 JSON：在 设置 → 诊断 里导出到你选择的路径，默认文件名 `melora_diagnostics_时间.json`；只含版本、状态、配置摘要和缓存数量，不含令牌、歌词正文或封面。

删除 `viz_config.json` 可以重置设置。程序不包含遥测；只在获取歌词、封面、目录数据和检查更新时联网。更新检查只访问 GitHub 公开 API，不发送账号、令牌或播放内容。

## 已知限制

- 仅支持 Windows；音频捕获和媒体信息依赖 Windows 接口。
- Spotify、Apple Music、Amazon Music 使用公开接口或第三方公开数据，并非这些平台的官方歌词客户端；部分歌曲只能回退 LRCLIB。
- 所有已启用来源都未命中时，HUD 会提示未找到歌词；按 `R` 重试，按 `Y` 查看候选版本。
- 没有逐字时间轴的数据只能逐行推进。
- 第三方接口可能变化或受地区限制，无法保证任何网络环境下每首歌都有歌词。
- 自动检查更新需要访问 GitHub API；离线或接口限流时会静默失败，手动检查会显示原因。
- 媒体快捷键只切换当前曲目，没有歌单浏览；播放器不支持 SMTC 控制、且系统里有其它媒体会话正在播放时，不会用系统媒体键冒险兜底，会提示没有响应。
- `docs/preview.png` 里的占位封面仍是旧图标同款的漩涡（这轮没有动画面素材）。

## 目录

```
main.py              窗口、SMTC/播放时钟、歌词 HUD、入口
gl_viz.py            OpenGL 粒子渲染
audio.py             WASAPI loopback 与频谱分析
netease.py           歌词/封面查询与匹配缓存
smtc_state.py        SMTC 会话与专辑图读取
melora_version.py    应用版本号（与 installer/Melora.iss 同步）
updates.py           GitHub Release 更新检查（只读公开 API）
diagnostics.py       诊断快照、脱敏、摘要与导出
palette.py           封面配色
widgets.py           顶栏
tuner.py             设置面板
i18n.py              中英文界面选择
layer_selfcheck.py   离线自检
tests/               显示、歌词时钟、播放器同步、更新检查与诊断回归测试
启动.bat              从源码启动 OpenGL 星河画面
launch.vbs           快捷方式使用的无控制台启动脚本
installer/            Inno Setup 安装器、构建脚本和 release.ps1
.github/workflows/   Windows 离线测试 CI
assets/melora.ico     程序/快捷方式/窗口/托盘图标（16–256 多尺寸）
assets/melora.png     512px 图标（关于页与文档）
```

## 许可

MIT。见 [LICENSE](LICENSE)。

这是我个人项目，与网易云音乐、QQ 音乐、酷狗音乐、酷我音乐、Spotify、Apple Music、Amazon Music 均无官方关联。
