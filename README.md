# 音量平衡和私人音效控制（volume-studio）

**简体中文 | [English](README.en.md)**

> **免费开源 · 禁止倒卖或付费出售。** 本项目采用 [PolyForm Noncommercial 1.0.0](LICENSE) 许可；如果你是在付费渠道买到这份代码，说明你被骗了。

一款 Edge / Chromium Manifest V3 扩展：实时处理当前标签页的音频，让视频里的正常音量更平稳，并把典型笑声和夸张搞笑音效自动压到接近静音。**所有音频都在本机浏览器内存中处理，不录音、不保存、不上传。**

### English overview

**Volume Balance & Private SFX Control** is a Manifest V3 extension for Edge / Chromium. It processes tab audio locally in real time, keeps normal speech at a steadier volume, and automatically reduces typical laughter and exaggerated comedic sound effects to near-silence. It supports multi-tab processing, start/stop keyboard shortcuts, and automatically switches between Simplified Chinese and English UI based on the browser language. Nothing is recorded, stored, or uploaded.

Read the full English documentation in [`README.en.md`](README.en.md), or view the [English privacy policy](docs/privacy.en.html).

![界面截图](docs/screenshot-1280x800.png)

Edge 插件当前版本：**v0.2.7**；Windows 桌面版当前版本：**v0.2.7**（独立发布，见下方）。

## Windows 桌面版（与插件版分开）

桌面版显示名为「**音量平衡和私人音效控制（桌面版）**」，与 Edge 插件版「音量平衡和私人音效控制」区分。桌面版处理 Windows 系统声音（默认播放设备），支持系统音量平衡、一键静音、内置笑声检测和「典例学习」（录制 / 文件导入，可随时添加要屏蔽的声音），界面右上角可在中文 / English 之间实时切换。插件版与桌面版互不影响。

- 发布标签：`desktop-v0.2.7`（插件版标签为 `v0.2.7`）
- 下载：`volume-studio-desktop-v0.2.7.zip`（[Release](https://github.com/shilibushiyang/volume-studio/releases/tag/desktop-v0.2.7)；目录版需完整解压，双击 exe 并与同目录 `_internal` 放在一起）
- 源码与详细说明：[`desktop/README.md`](desktop/README.md) · [English](desktop/README.en.md)

## 功能

- **标签页静音**：一键静音当前标签页，再点一次恢复。
- **标签页音量平衡**：自动压低过响的声音、提升过轻的小声，让整体音量更平稳。
  - 音量上限（压缩点）：-24…0 dB，每 2 dB 一档，默认 -16 dB
  - 小声提升：0…+12 dB，每 1 dB 一档，默认 +6 dB
- **自动笑声检测与压制**：本地加载 YAMNet 音频事件分类模型，只压典型笑声与夸张音效，普通说话和音乐宽松放过；压制强度 -30…-90 dB，每 10 dB 一档，默认 -70 dB（两端标尺：轻 -30 dB / -90 接近静音）。
- **多标签页并行处理**：每个标签页可独立启用并同时处理，独立静音和停止；音量平衡、笑声压制等参数全局同步。
- **快捷键**：`Ctrl+Shift+6` 一键启用当前标签页（手动停止后也能重新启用），`Ctrl+Shift+7` 一键关闭当前标签页并恢复原声；macOS 对应 `Command+Shift+6` / `Command+Shift+7`，可在浏览器扩展快捷键页面修改。
- **实时状态**：原声音量、处理后音量、当前增益、压缩量、检测分数与模型状态。
- **中英文界面**：自动跟随浏览器界面语言；简体中文环境显示中文，其他语言环境显示英文（扩展名称、简介、快捷键说明和弹窗全部本地化）。
- 只做增益、动态、响度与时间轴音量自动化，**不变调、不变速**。

## 安装与使用

### 从 Releases 安装（推荐）

1. 打开仓库的 **Releases** 页面，下载最新的 `volume-balance-private-sfx-edge-v0.2.7.zip` 并解压。
2. 在 Edge 打开 `edge://extensions`（Chrome 为 `chrome://extensions`），开启“开发人员模式”。
3. 点击“加载解压缩的扩展”，选择解压后包含 `manifest.json` 的 `volume-balance-private-sfx-edge-v0.2.7` 文件夹。
4. 打开正在播放视频的普通网页（http/https），点击工具栏里的扩展图标，弹窗打开后自动接管当前标签页；也可以按 `Ctrl+Shift+6` 一键启用当前标签页，按 `Ctrl+Shift+7` 一键关闭当前标签页并恢复原声。

> 浏览器安全要求首次捕获必须由真实点击或快捷键触发，因此需要一次用户操作授权（无法完全零点击）。手动停止后当前页面保持原声，再点击“开始处理当前标签页”或按 `Ctrl+Shift+6` 可重新启用；整页刷新或新页面需要重新点击一次扩展图标。`edge://`、`chrome://` 等浏览器内部页面无法使用。

### 从源码加载

克隆本仓库后，在 `edge://extensions` 中选择“加载解压缩的扩展”，直接选择仓库里的 `extension/` 目录。

## 隐私与权限

- 音频只在本机内存中实时处理，**不发送到服务器、不写入磁盘**。
- 不收集个人身份信息，不包含广告、统计或追踪代码，不使用远程代码。
- 模型（YAMNet）与 MediaPipe WASM 运行时随扩展本地打包。

| 权限 | 用途 |
|---|---|
| `tabCapture` | 仅在用户点击扩展图标、点击“开始处理当前标签页”或按启用快捷键后捕获当前标签页音频 |
| `activeTab` | 确认当前标签页是否为可处理的普通 http/https 页面 |
| `offscreen` | 在后台文档中运行 Web Audio 处理与播放 |
| `storage` | 在本机保存用户开关与滑条设置；手动停止状态仅存于浏览器会话内存 |

完整说明见 [`docs/privacy.html`](docs/privacy.html)（[English](docs/privacy.en.html)）；启用 GitHub Pages 后可直接作为公开隐私政策链接：`https://shilibushiyang.github.io/volume-studio/privacy.html`（英文：`privacy.en.html`）。

## 项目结构

```text
extension/            # 可直接加载的 MV3 扩展源码
  manifest.json
  _locales/           # 中英文名称与命令本地化
  core/               # 纯 JS：settings.js / detector.js / gain-policy.js（无 chrome.* 依赖，可在 Node 复用）
  src/                # background / offscreen / worklet / popup
  models/             # yamnet.tflite、模型归属声明 NOTICE.txt 与笑声判定校准 JSON
  vendor/mediapipe/   # 本地 WASM 运行时与许可文件
  icons/              # 扩展图标 16/32/48/128
docs/                 # GitHub Pages 中英文首页、隐私政策、展示截图
desktop/              # Windows 桌面版源码、使用说明与构建脚本（独立发布标签 desktop-v0.2.7）
THIRD_PARTY_NOTICES.md    # 第三方组件、模型来源与许可声明（中英）
THIRD_PARTY_LICENSES/     # Apache License 2.0 全文（第三方组件许可原文）
README.md             # 中文 README（含英文简介）
README.en.md          # English README
LICENSE
```

## 检测说明与边界

- 使用 YAMNet 类别分数中的“笑声组 + 拟声动物组”最大分，阈值 0.04、保持 1500 ms；每 100 ms 推理一次并即时下发到 AudioWorklet。
- 为避免普通说话被压：当 `Speech` / `Music` 强主导（topScore ≥ 0.6 且目标分 < 0.1）时忽略；需要 800 ms 内至少 2 次命中或连续 2 次强命中（≥ 0.19）才触发。
- 只有峰值 ≥ 0.30 的强典型笑声事件后，才可能在无人声纯音乐（Music ≥ 0.8 且 Speech ≤ 0.05）中延续压制，最多 15 秒。
- 局限：羊叫/鸭叫等动物视频仍可能触发；强笑声后的纯音乐段可能被短暂延续压制；不同视频的检测效果会有差异。可随时关闭“自动笑声检测与压制”、点击“停止处理并恢复原声”或使用一键静音。
- 更多内部架构和校准细节见 [`extension/README.md`](extension/README.md)。

## 许可证与商用限制

本项目采用 **PolyForm Noncommercial License 1.0.0**：

- 允许个人学习、研究、实验及其他非商业用途；
- **禁止**未经书面许可将本软件、修改版或衍生作品用于商业目的，包括打包上架、转售、向他人收费或作为付费服务的一部分；
- 如需商业授权，请通过本仓库的 Issues 联系维护者。

第三方组件（Google YAMNet 模型、Google MediaPipe 运行时等）仍受其各自许可证（Apache License 2.0）约束，完整清单、版权归属与来源见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)、`extension/vendor/mediapipe/LICENSE` 与 `NOTICE`；YAMNet 模型原始页面：<https://tfhub.dev/google/yamnet/1>。上述非商业限制仅适用于本项目自有代码，不改变第三方组件的许可。