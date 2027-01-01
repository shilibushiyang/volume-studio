# 第三方组件与许可声明（Edge / Chromium 扩展）

本扩展的**自有代码**（`src/popup.*`、`src/background.js`、`src/offscreen.js`、`src/worklet.js`、`core/*.js`、`_locales/`、`icons/`、`models/laughter-calibration.json`）采用 **PolyForm Noncommercial License 1.0.0**（见本目录 `LICENSE`），免费开源、禁止倒卖或付费出售。

以下第三方组件随扩展本地打包，仍受其各自许可证约束；上述非商业限制仅适用于本项目自有代码。

| 组件 | 位置 | 版权 | 许可 | 来源与许可文件 |
|---|---|---|---|---|
| Google YAMNet 预训练音频事件分类模型（`yamnet.tflite`） | `models/yamnet.tflite` | Google LLC（The TensorFlow Authors） | Apache License 2.0 | 来源：<https://tfhub.dev/google/yamnet/1> ；归属声明：`models/NOTICE.txt` |
| Google MediaPipe Tasks Audio 运行库（`audio_bundle.mjs` 与 `wasm/`） | `vendor/mediapipe/` | Google LLC | Apache License 2.0 | 来源：<https://github.com/google-ai-edge/mediapipe> ；许可与完整声明：`vendor/mediapipe/LICENSE`、`vendor/mediapipe/NOTICE` |

Apache License 2.0 标准全文另见 `THIRD_PARTY_LICENSES/Apache-2.0.txt`。模型仅以未修改的预训练权重原样打包用于本地笑声检测，判定阈值、说话/音乐保护与压制规则均为本项目自写实现。

---

# Third-Party Notices (Edge / Chromium Extension)

The **original code** of this extension (`src/popup.*`, `src/background.js`, `src/offscreen.js`, `src/worklet.js`, `core/*.js`, `_locales/`, `icons/`, `models/laughter-calibration.json`) is licensed under the **PolyForm Noncommercial License 1.0.0** (see `LICENSE`). It is free and open source; resale or paid distribution is prohibited.

The following third-party components are bundled locally and remain under their own licenses. The noncommercial restriction above applies only to this project's original code.

| Component | Location | Copyright | License | Source and license files |
|---|---|---|---|---|
| Google YAMNet pretrained audio event classifier (`yamnet.tflite`) | `models/yamnet.tflite` | Google LLC (The TensorFlow Authors) | Apache License 2.0 | Source: <https://tfhub.dev/google/yamnet/1>; attribution: `models/NOTICE.txt` |
| Google MediaPipe Tasks Audio runtime (`audio_bundle.mjs` and `wasm/`) | `vendor/mediapipe/` | Google LLC | Apache License 2.0 | Source: <https://github.com/google-ai-edge/mediapipe>; license and full notices: `vendor/mediapipe/LICENSE`, `vendor/mediapipe/NOTICE` |

The standard Apache License 2.0 text is also provided at `THIRD_PARTY_LICENSES/Apache-2.0.txt`. The model is bundled unmodified for local laughter detection; thresholds, speech/music guards, and suppression rules are original code of this project.
