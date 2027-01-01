# 音量平衡和私人音效控制 — Edge/Chromium 插件 v0.2.7

> **免费开源 · 禁止倒卖或付费出售。** 本项目采用 PolyForm Noncommercial 1.0.0 许可（见 [LICENSE](LICENSE)）；如果你是在付费渠道买到的，说明你被骗了。

网页视频实时音频处理插件：普通声音保持平稳，夸张“私人笑声”自动压到接近静音。音频只在本机处理，不上传。

界面与名称/简介自动跟随浏览器 UI 语言：简体中文环境显示中文，其他语言环境显示英文（内置中文与英文两套界面）。

**English overview:** Volume Balance & Private SFX Control is a local real-time audio extension for Edge / Chromium. It keeps normal speech at a steadier volume and automatically reduces typical laughter and exaggerated comedic sound effects to near-silence. All audio is processed in browser memory and never uploaded. The extension name, description, shortcuts, and popup follow the browser UI language: Simplified Chinese for Chinese browsers, English everywhere else. Supports independent multi-tab processing and keyboard shortcuts `Ctrl+Shift+6` (start the current tab) and `Ctrl+Shift+7` (stop the current tab and restore original audio). See the repository [English README](../README.en.md) for full documentation.

## 安装

1. 打开 `edge://extensions`（Chrome 为 `chrome://extensions`），开启“开发人员模式”。
2. 点“加载解压缩的扩展”，选择本目录（`extension/`）。
3. 打开任意正在播放视频的网页，点击工具栏扩展图标即可自动接管当前标签页；需要停止时点弹窗最上方的“停止处理并恢复原声”。

## 使用方式

- 点击扩展图标打开弹窗即自动启用（浏览器安全要求这一次真实点击授权，无法完全零点击），无需再点“开始处理当前标签页”。
- 快捷键 `Ctrl+Shift+6`（macOS 为 `Command+Shift+6`）：一键启用当前标签页处理，不打开弹窗；即使之前手动停止过当前标签页，再按一次也会重新启用。
- 快捷键 `Ctrl+Shift+7`（macOS 为 `Command+Shift+7`）：一键关闭当前标签页处理并恢复原声，其他已启用标签页继续处理；可在 `edge://extensions/shortcuts` 修改两个快捷键。
- 支持多标签并行：每个标签页分别点击一次图标（或按一次 `Ctrl+Shift+6`）启用，各标签页独立运行、独立静音和停止；音量上限、小声提升、笑声压制强度等参数全局同步。
- 手动点“停止处理并恢复原声”或按 `Ctrl+Shift+7` 只停止当前标签页，其他已启用标签页继续处理；当前页面保持原声，再次打开弹窗不会自动恢复，点“开始处理当前标签页”或按 `Ctrl+Shift+6` 可重新启用。整页刷新、新页面或关闭标签后，重新点一次扩展图标即可自动启用。
- 同一标签页内切视频、B 站连播会保持处理。
- 开关与参数保存在 `chrome.storage.local`，换页面不需要重配。
- 弹窗从上到下：
  1. 主按钮：自动启用后显示“停止处理并恢复原声”（手动停止或需要重新启用时显示“开始处理当前标签页”）；
  2. “标签页静音”卡片：原声音量 / 处理后音量、当前增益、压缩量、检测状态；右上角静音图标 = 一键静音当前标签页；
  3. “标签页音量平衡”：音量上限（压缩点，默认 -16 dB，范围 -24…0 dB，每 2 dB 一档，两端标尺 -24 / 0 dB）、小声提升（默认 +6 dB，范围 0…+12 dB，每 1 dB 一档，两端标尺 0 / +12 dB）；
  4. “自动笑声检测与压制”“压制强度”：滑条从左到右为轻（-30 dB）→ 接近静音（-90 dB），每 10 dB 一档（-30/-40/-50/-60/-70/-80/-90），默认 -70 dB，两端标尺为“轻 -30 dB”和“-90 接近静音”。弹窗不再有“启用音频处理”总开关：只要开始处理就始终生效。

## 结构（核心与浏览器解耦，便于以后做桌面软件）

- `_locales/`：中英文名称、快捷键说明与弹窗界面文案本地化；默认英文兜底，简体中文环境使用 `zh_CN`。
- `core/settings.js`、`core/detector.js`、`core/gain-policy.js`：纯 JS，无 `chrome.*`，可直接 Node 测试或复用到桌面端。
- `src/background.js`：MV3 service worker，负责申请 streamId 和启动 offscreen。
- `src/offscreen.js`：浏览器适配层，抓取标签页音频、Web Audio 链路、加载本地 YAMNet 分类器。
- `src/worklet.js`：AudioWorklet，执行增益包络与 16 kHz PCM 输出。
- `src/popup.*`：界面。
- `models/yamnet.tflite`：随扩展打包的 YAMNet 模型（约 3.94 MB；归属声明见 `models/NOTICE.txt`，来源 <https://tfhub.dev/google/yamnet/1>）。
- `models/laughter-calibration.json`：由 22 个压制参考 WAV 离线校准出的类别分组、阈值（0.04）、保持时间（1500 ms）、说话/音乐保护、触发确认与纯音乐延续规则。运行时只读该 JSON，不读取任何样本目录。

## 检测说明

- 使用 YAMNet 521 类分数中“笑声组 + 拟声动物组（Goat/Bleat/Duck/Quack/Goose/Honk/Frog/Croak/Pig/Oink/Squeal）”的最大分。
- 保持 1500 ms、攻击约 8 ms、释放约 180 ms；每 100 ms 推理一次，检测结果立即下发到 AudioWorklet（不再等下一个 tick）。
- 宽松放过普通说话（v0.2.4 收紧）：
  - 说话/音乐保护：当 `Speech` 或 `Music` 是最有把握的类别且置信度 ≥ 0.6、而目标组分数 < 0.1 时，不把这点弱分当触发（正常解说通常 `Speech` 0.8–1.0，会被直接放过）。
  - 触发确认：不再凭单帧 0.04 触发，需要 800 ms 内至少 2 次有效命中，或连续 2 次强命中（≥ 0.19）；进入保持期后，后续有效命中仍可刷新保持。
- 纯音乐延续（`musicExtension`）：只有本次事件峰值达到 0.30 的强典型笑声才启用。仍处于保持期时，如果当前是“Music ≥ 0.8 且 Speech ≤ 0.05”的无人声纯音乐段，继续延长保持；一旦普通人声恢复立即释放，最长从最后一次有效触发起延续 15 秒。这样笑声串烧/搞笑音乐段（如 23 号块）不会在笑声结束后突然恢复，24 号块开头也能被前一段延续覆盖。
- 离线评估（测试视频 100 ms 步进，真实 `core/detector.js` 在 Node 中复核）：22 个典型块整体帧召回约 0.967，22 个块全部能触发，23/24 号块覆盖率 1.0；22 个典型块之外 0 次新增触发，保护区内的 0.195 / 0.10 仅为紧邻典型块结束后的正常 1.5 秒保持尾音。
- 倍速评估（0.75× / 1.0× / 1.10× / 1.25×）：帧召回约 0.80–0.88，22 个典型块中覆盖率不足一半的为 1–2 个（为收紧前的历史基线）。
- 局限：通用动物视频（羊叫/鸭叫等）仍可能触发压制；强典型笑声之后若紧接着 15 秒内都是无人声纯音乐，也会被延续压制；可临时关闭“自动笑声检测与压制”或使用一键屏蔽。

## 浏览器边界

- 整页刷新、关闭标签、音轨 `ended` 后，再点一次扩展图标即可重新自动启用（捕获接口仍需要这次用户手势）。
- 跨刷新/系统音频持续接管需要后续 Native Messaging 或桌面伴生程序。

## 许可证

本项目源码采用 PolyForm Noncommercial License 1.0.0：允许个人学习、研究等非商业用途，禁止未经书面许可的商业转售、收费分发或打包上架。完整条款见本目录 `LICENSE`（与仓库根目录一致）；商业授权请通过 GitHub 仓库 Issues 联系维护者。第三方组件遵循各自许可：预训练模型 `models/yamnet.tflite` 来自 Google YAMNet（Google LLC，Apache License 2.0，来源 <https://tfhub.dev/google/yamnet/1>，见 `models/NOTICE.txt`）；MediaPipe 运行库见 `vendor/mediapipe/LICENSE` 与 `NOTICE`（许可原文副本见 `vendor/mediapipe/LICENSE`，附 `THIRD_PARTY_LICENSES/Apache-2.0.txt`）。汇总说明见本目录 `THIRD_PARTY_NOTICES.md`。上述非商业限制仅适用于本项目自有代码，不改变第三方组件的许可。