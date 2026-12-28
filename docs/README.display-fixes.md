# Melora · 全屏与专辑封面修复

[简体中文说明](../README.zh-CN.md) · [English](#english) · [更新记录](../CHANGELOG.md)

我把这两项修改放进了 v1.1.0。下面保留修改内容和复测步骤；首次从源码运行请按项目 README 安装依赖，然后双击 `启动.bat`。

## 修复内容

| 场景 | 原来 | 现在 |
| --- | --- | --- |
| 点击 `FULL` | 窗口只铺满 Windows 工作区，底部可能露出任务栏 | 进入当前显示器的原生全屏 |
| 全屏下锁定、解锁穿透 | 窗口标志变化后会回到工作区大小 | 保持全屏，点击顶栏 `WIN` 返回原窗口 |
| 1080 × 1920 竖屏 | 静止时封面右侧约有 81 个像素超出画面 | 封面收至右上角，保留粒子和歌词的显示空间 |
| 横屏 | 部分比例下，封面轻微放大或倾斜时可能越界 | 限制最大宽度，1280 × 720 对照帧逐像素一致 |

## 从源码复测

1. 在 Windows 上播放一首有封面的歌曲。启动 Melora，移动鼠标显示顶栏。
2. 记住窗口位置和大小，点击 `FULL`。确认画面铺满显示器。用 `Ctrl+Alt+L` 锁定再解锁，确认任务栏没有重新出现。
3. 在未锁定的全屏窗口中按 `Esc`，检查窗口是否回到原来的位置和大小。再次进入全屏后也可点 `WIN` 返回。
4. 对照竖屏、正方形和宽屏布局。播放时观察封面四角，检查轻微摆动与放大时的边界。

在已装好依赖的项目根目录运行以下离线检查。它们不依赖播放器或在线歌词服务。

```powershell
py -3.12 -m unittest discover -s tests -v
py -3.12 layer_selfcheck.py
py -3.12 native/verify_native.py
```

## 验证范围

- 合并前的 Windows 11 单屏、2560 × 1600、缩放 150% 验证记录覆盖了全屏、穿透开关和退出后的窗口还原；版式对照使用 1080 × 1920、1080 × 1080、1280 × 720 三组 OpenGL 画面。
- 我在 Windows 10 22H2、1920 × 1080 单屏上补测：全屏窗口覆盖整个屏幕（含任务栏），锁定/解锁穿透后仍为全屏，退出后恢复原来的位置和大小。
- 三项显示回归测试、六项音频分层自检及原生构帧一致性检查通过；v1.1.0 的完整测试共 23 项。尚未在混合缩放的多屏环境中复测这两项修改。
- 显示修复只改动 `main.py` 和 `gl_viz.py`，测试见 `tests/test_display.py`；同版本的音频采集、歌词时钟、播放器匹配和用户配置改动见 [更新记录](../CHANGELOG.md)。

## English

These fixes are included in Melora v1.1.0. See the [main README](../README.md) for setup.

1. Play a track with artwork and open Melora. Select `FULL` and verify that the window covers the taskbar.
2. Press `Ctrl+Alt+L` twice. Fullscreen should survive both changes. Press `Esc` while unlocked or select `WIN` to restore the original window.
3. In portrait and square windows the cover sits at the upper right. Compare a widescreen view and check the edges while the cover moves.

The three commands above run the display tests, audio checks and native renderer comparison. The live check used a single 2560 × 1600 Windows 11 display at 150% scaling. Windows 10 and mixed-DPI multi-monitor setups still need verification for this change.
