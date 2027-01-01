# 第三方组件与许可声明 / Third-Party Notices

本仓库（`volume-studio`，包含 Edge/Chromium 扩展与 Windows 桌面版）的**自有代码**（弹窗与后台脚本、`extension/core/` 检测与增益策略、`extension/src/` 音频链路、桌面版 `app.py` / `vs_core.py` / `vs_audio.py` / `vs_i18n.py` / `vs_paths.py` / `vs_selftest.py`、`laughter-calibration.json` 校准参数、界面文案与图标）采用 **PolyForm Noncommercial License 1.0.0**（见根目录 `LICENSE`）。

本项目**随包分发**以下第三方组件与预训练模型，它们仍受各自许可证约束；上述非商业限制仅适用于本项目自有代码，不改变第三方组件的许可条款。

---

## 一、中文说明

### 1. Google YAMNet（音频事件分类模型）

| 项目 | 内容 |
|---|---|
| 组件 | YAMNet 预训练音频事件分类模型（AudioSet 521 类，可输出 1024 维嵌入特征）及类别映射表 |
| 随包文件 | 扩展：`extension/models/yamnet.tflite`；桌面版：`desktop/assets/yamnet.tflite`（打包于 `_internal/assets/yamnet.tflite`）、`desktop/assets/yamnet_class_map.csv`（打包于 `_internal/assets/yamnet_class_map.csv`） |
| 来源 | Google YAMNet，TensorFlow Hub：<https://tfhub.dev/google/yamnet/1>（训练数据集：Google AudioSet <https://research.google.com/audioset/>） |
| 版权 | Google LLC（The TensorFlow Authors） |
| 许可 | Apache License, Version 2.0 |
| 使用方式 | 以未修改的预训练权重原样打包，在本地执行笑声检测与特征提取；模型推理结果再由本项目自写的判定/压制策略处理 |

### 2. Google MediaPipe Tasks Audio（浏览器端推理运行库）

| 项目 | 内容 |
|---|---|
| 组件 | MediaPipe Tasks Audio 的 JavaScript 接口包与 WebAssembly 运行时 |
| 随包文件 | 扩展：`extension/vendor/mediapipe/audio_bundle.mjs`、`extension/vendor/mediapipe/wasm/audio_wasm_internal.js`、`extension/vendor/mediapipe/wasm/audio_wasm_internal.wasm` |
| 来源 | Google AI Edge MediaPipe：<https://github.com/google-ai-edge/mediapipe> |
| 版权 | Google LLC |
| 许可 | Apache License, Version 2.0 |
| 随附许可文件 | `extension/vendor/mediapipe/LICENSE`、`extension/vendor/mediapipe/NOTICE`（包含 MediaPipe 及其传递依赖的完整第三方声明） |

### 3. 桌面版 Python 运行依赖

| 组件 | 用途 | 版本 | 版权 / 维护者 | 许可 |
|---|---|---|---|---|
| `ai-edge-litert` | 加载 `yamnet.tflite` 执行推理（TensorFlow Lite / LiteRT 运行时） | 2.5.0 | Google LLC | Apache License 2.0 |
| `NumPy` | 数值数组与特征计算 | 2.5.5 | NumPy Developers | BSD-3-Clause |
| `soundcard` | WASAPI 回环采集系统播放声音 | 0.4.6 | Bastian Bechtold | BSD-3-Clause |
| `soundfile` | 读写 WAV / FLAC 等音频文件（随附 `libsndfile`，位于 `_internal/_soundfile_data/`，其许可原文为同目录 `COPYING`） | 0.14.0 | Bastian Bechtold；`libsndfile`：Erik de Castro Lopo 等 | BSD-3-Clause；`libsndfile` 为 LGPL-2.1 |
| `pycaw` | 读取 / 调整 Windows 音频端点主音量 | 20260927 | AndreMiras | MIT |
| `comtypes` | Windows COM 绑定（`pycaw` 依赖） | 1.5.1 | Thomas Heller、Comtypes Developers | MIT |
| `PyInstaller`（仅构建时使用） | 打包为 Windows 目录版（onedir）可执行文件 | 6.22.3 | PyInstaller Development Team | GPL-2.0-or-later，附带打包应用例外条款（仅作构建工具，打包产物不受 GPL 约束） |

- 上述运行库及其传递依赖（如 `cffi`、`pycparser`、`tqdm` 等）的许可原文随桌面发布包一并分发，位于 `_internal/<包名>.dist-info/licenses/`（部分为 `<包名>.dist-info/LICENSE`）。
- `yamnet.tflite` 与 `yamnet_class_map.csv` 的归属声明另见桌面发布包 `_internal/assets/NOTICE-yamnet.txt`。

### 4. 许可原文与声明文件位置

- Apache License 2.0 标准全文：仓库根目录 `THIRD_PARTY_LICENSES/Apache-2.0.txt`；扩展内 `extension/THIRD_PARTY_LICENSES/Apache-2.0.txt`；桌面版 `desktop/THIRD_PARTY_LICENSES/Apache-2.0.txt`（随包在根目录 `THIRD_PARTY_LICENSES/`）。
- YAMNet 模型归属声明：扩展 `extension/models/NOTICE.txt`；桌面版 `desktop/assets/NOTICE-yamnet.txt`（打包于 `_internal/assets/NOTICE-yamnet.txt`）。
- MediaPipe 许可与完整 NOTICE：`extension/vendor/mediapipe/LICENSE`、`extension/vendor/mediapipe/NOTICE`。
- 桌面版各 Python 依赖许可：`desktop/dist/volume-studio-desktop-v<版本>/_internal/*.dist-info/licenses/`（随 zip 分发）。

---

## 二、English

The **original code** of this repository (`volume-studio`: Edge/Chromium extension and Windows desktop edition) is licensed under the **PolyForm Noncommercial License 1.0.0** (see `LICENSE`). It includes the popup/background/offscreen/worklet scripts, `extension/core/` detection and gain policy, the desktop application code, the `laughter-calibration.json` parameters, UI strings, and icons.

The following third-party components and pretrained models are **bundled** with the project and remain under their own licenses. The noncommercial restriction above applies only to this project's original code and does not alter third-party license terms.

### 1. Google YAMNet (audio event classification model)

| Item | Details |
|---|---|
| Component | YAMNet pretrained audio event classifier (AudioSet, 521 classes, 1024-dim embeddings) and class map |
| Bundled files | Extension: `extension/models/yamnet.tflite`; Desktop: `desktop/assets/yamnet.tflite` and `desktop/assets/yamnet_class_map.csv` (packaged under `_internal/assets/`) |
| Source | Google YAMNet on TensorFlow Hub: <https://tfhub.dev/google/yamnet/1> (trained on Google AudioSet: <https://research.google.com/audioset/>) |
| Copyright | Google LLC (The TensorFlow Authors) |
| License | Apache License, Version 2.0 |
| Usage | Bundled unmodified as pretrained weights for local laughter detection and feature extraction; all decision/suppression logic afterwards is original code of this project |

### 2. Google MediaPipe Tasks Audio (in-browser inference runtime)

| Item | Details |
|---|---|
| Component | MediaPipe Tasks Audio JavaScript bundle and WebAssembly runtime |
| Bundled files | Extension: `extension/vendor/mediapipe/audio_bundle.mjs`, `extension/vendor/mediapipe/wasm/audio_wasm_internal.js`, `extension/vendor/mediapipe/wasm/audio_wasm_internal.wasm` |
| Source | Google AI Edge MediaPipe: <https://github.com/google-ai-edge/mediapipe> |
| Copyright | Google LLC |
| License | Apache License, Version 2.0 |
| Included license files | `extension/vendor/mediapipe/LICENSE`, `extension/vendor/mediapipe/NOTICE` (full notices for MediaPipe and its transitive dependencies) |

### 3. Desktop Python runtime dependencies

| Component | Purpose | Version | Copyright / Maintainer | License |
|---|---|---|---|---|
| `ai-edge-litert` | Runs `yamnet.tflite` inference (TensorFlow Lite / LiteRT runtime) | 2.5.0 | Google LLC | Apache License 2.0 |
| `NumPy` | Numerical arrays and feature computation | 2.5.5 | NumPy Developers | BSD-3-Clause |
| `soundcard` | WASAPI loopback capture of system audio | 0.4.6 | Bastian Bechtold | BSD-3-Clause |
| `soundfile` | Reads/writes WAV, FLAC, etc. (bundles `libsndfile` in `_internal/_soundfile_data/`, whose license text is `COPYING` there) | 0.14.0 | Bastian Bechtold; `libsndfile`: Erik de Castro Lopo et al. | BSD-3-Clause; `libsndfile` is LGPL-2.1 |
| `pycaw` | Reads / adjusts the Windows audio endpoint master volume | 20260927 | AndreMiras | MIT |
| `comtypes` | Windows COM bindings (used by `pycaw`) | 1.5.1 | Thomas Heller, Comtypes Developers | MIT |
| `PyInstaller` (build-time only) | Packages the Windows onedir executable | 6.22.3 | PyInstaller Development Team | GPL-2.0-or-later with the bundled-application exception (build tool only; packaged output is not GPL-licensed) |

- License texts for these libraries and their transitive dependencies (e.g. `cffi`, `pycparser`, `tqdm`) ship inside the desktop archive under `_internal/<package>.dist-info/licenses/` (some as `<package>.dist-info/LICENSE`).
- A separate attribution notice for `yamnet.tflite` and `yamnet_class_map.csv` is at `_internal/assets/NOTICE-yamnet.txt` in the desktop archive.

### 4. Where the full license texts and notices live

- Standard Apache License 2.0 text: `THIRD_PARTY_LICENSES/Apache-2.0.txt` at the repository root; `extension/THIRD_PARTY_LICENSES/Apache-2.0.txt` inside the extension; `desktop/THIRD_PARTY_LICENSES/Apache-2.0.txt` in the desktop source and at the archive root (`THIRD_PARTY_LICENSES/Apache-2.0.txt`).
- YAMNet attribution: `extension/models/NOTICE.txt`; desktop `desktop/assets/NOTICE-yamnet.txt` (packaged as `_internal/assets/NOTICE-yamnet.txt`).
- MediaPipe license and complete NOTICE: `extension/vendor/mediapipe/LICENSE` and `extension/vendor/mediapipe/NOTICE`.
- Desktop Python dependency licenses: `desktop/dist/volume-studio-desktop-v<version>/_internal/*.dist-info/licenses/` (included in the release zip).
