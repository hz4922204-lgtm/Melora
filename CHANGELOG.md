# 更新记录

## v1.0.0 — 2026-12-22

**状态：可用。Windows 10 22H2（Build 19045）64 位已验证；未配置代码签名；Windows 11 尚未单独实测。**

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

### 验证范围

- QQ 音乐 22.22：SMTC 标题、歌手、状态、位置、时长。
- 酷狗 20.1.71：SMTC 标题/封面 + UIA 进度时间轴。
- 酷我 9.6.0.0_W1：窗口标题 + PlayerCore 位置；暂停/恢复、播放中拖动进度条、本地文件均验证。
- 打包版探针：播放中拖动后 `seek_seq` 递增，暂停后 `playing=false` 且位置停止。
- Spotify 1.3.14.3042、Amazon Music 9.4.0.2386、Apple Music 1.1795.14597.0：已安装，实际播放需要登录对应账号，尚未做播放验证。

### 已知限制

- 酷我 9.6.0.0 在暂停状态拖动进度条时，PlayerCore 中的新位置要到恢复播放才写入；歌词会在恢复时同步到新位置。
- 酷狗主窗口最小化后 UIA 不提供进度滑块；最小化期间拖动进度条，恢复窗口后重新校准。
- 独立版构建未签名，新系统首次运行可能出现 SmartScreen 提示。

### English summary

Melora v1.0.0 is a Windows desktop music visualizer with GPU particle rendering, synced lyrics, cover-derived colour and read-only local fallbacks for KuGou and Kuwo. This build adds pause/resume and seek detection for the lyric clock, explicit seek re-anchoring, extra cover providers and one-key lyric/cover refetch. Verified on Windows 10 22H2 with QQ Music 22.22, Kugou 20.1.71 and Kuwo 9.6.0.0_W1. Spotify, Amazon Music and Apple Music are login-gated and were not playback-verified here.
