# 更新记录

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
