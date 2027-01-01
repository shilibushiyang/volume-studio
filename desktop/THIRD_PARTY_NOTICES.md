# 第三方组件与许可声明（Windows 桌面版）

本桌面版程序的**自有代码**（`app.py`、`vs_core.py`、`vs_audio.py`、`vs_i18n.py`、`vs_paths.py`、`vs_selftest.py` 及界面文案、图标）采用 **PolyForm Noncommercial License 1.0.0**（见本目录及仓库根目录 `LICENSE`），免费开源、禁止倒卖或付费出售。

以下第三方组件与预训练模型随本程序打包分发，仍受其各自许可证约束；上述非商业限制仅适用于本项目自有代码，不改变第三方组件的许可条款。

## 1. 预训练模型

| 组件 | 位置 | 版权 | 许可 | 来源与声明 |
|---|---|---|---|---|
| Google YAMNet 音频事件分类模型及类别映射表（`yamnet.tflite`、`yamnet_class_map.csv`） | `assets/`（发布包 `_internal/assets/`） | Google LLC（The TensorFlow Authors） | Apache License 2.0 | 来源：<https://tfhub.dev/google/yamnet/1> ；归属声明：`assets/NOTICE-yamnet.txt`（发布包 `_internal/assets/NOTICE-yamnet.txt`） |

## 2. Python 运行依赖

| 组件 | 用途 | 版本 | 版权 / 维护者 | 许可 |
|---|---|---|---|---|
| `ai-edge-litert` | 加载 `yamnet.tflite` 执行推理 | 2.5.0 | Google LLC | Apache License 2.0 |
| `NumPy` | 数值数组与特征计算 | 2.5.5 | NumPy Developers | BSD-3-Clause |
| `soundcard` | WASAPI 回环采集系统声音 | 0.4.6 | Bastian Bechtold | BSD-3-Clause |
| `soundfile` | 读写 WAV / FLAC 等音频文件 | 0.14.0 | Bastian Bechtold | BSD-3-Clause |
| `libsndfile`（随 `soundfile` 打包于 `_internal/_soundfile_data/`） | 音频文件编解码 | — | Erik de Castro Lopo 等 | LGPL-2.1（许可原文为 `_soundfile_data/COPYING`） |
| `pycaw` | 调整 Windows 音频端点主音量 | 20260927 | AndreMiras | MIT |
| `comtypes` | Windows COM 绑定（`pycaw` 依赖） | 1.5.1 | Thomas Heller、Comtypes Developers | MIT |
| `PyInstaller`（仅构建时使用） | 打包 Windows 目录版可执行文件 | 6.22.3 | PyInstaller Development Team | GPL-2.0-or-later，附带打包应用例外条款（仅作构建工具，打包产物不受 GPL 约束） |

- 以上运行库及其传递依赖（如 `cffi`、`pycparser`、`tqdm` 等）的许可原文随发布包位于 `_internal/<包名>.dist-info/licenses/`（部分为 `<包名>.dist-info/LICENSE`）。
- Apache License 2.0 标准全文：`THIRD_PARTY_LICENSES/Apache-2.0.txt`。完整汇总见仓库根目录 `THIRD_PARTY_NOTICES.md`。

---

# Third-Party Notices (Windows Desktop Edition)

The **original code** of this desktop application (`app.py`, `vs_core.py`, `vs_audio.py`, `vs_i18n.py`, `vs_paths.py`, `vs_selftest.py`, UI strings and icons) is licensed under the **PolyForm Noncommercial License 1.0.0** (see `LICENSE`). It is free and open source; resale or paid distribution is prohibited.

The following third-party components and pretrained model are bundled with the application and remain under their own licenses. The noncommercial restriction above applies only to this project's original code.

## 1. Pretrained model

| Component | Location | Copyright | License | Source and notice |
|---|---|---|---|---|
| Google YAMNet audio event classifier and class map (`yamnet.tflite`, `yamnet_class_map.csv`) | `assets/` (packaged under `_internal/assets/`) | Google LLC (The TensorFlow Authors) | Apache License 2.0 | Source: <https://tfhub.dev/google/yamnet/1>; attribution: `assets/NOTICE-yamnet.txt` (packaged as `_internal/assets/NOTICE-yamnet.txt`) |

## 2. Python runtime dependencies

| Component | Purpose | Version | Copyright / Maintainer | License |
|---|---|---|---|---|
| `ai-edge-litert` | Runs `yamnet.tflite` inference | 2.5.0 | Google LLC | Apache License 2.0 |
| `NumPy` | Numerical arrays and feature computation | 2.5.5 | NumPy Developers | BSD-3-Clause |
| `soundcard` | WASAPI loopback capture of system audio | 0.4.6 | Bastian Bechtold | BSD-3-Clause |
| `soundfile` | Reads/writes WAV, FLAC, etc. | 0.14.0 | Bastian Bechtold | BSD-3-Clause |
| `libsndfile` (bundled with `soundfile` in `_internal/_soundfile_data/`) | Audio codec library | — | Erik de Castro Lopo et al. | LGPL-2.1 (license text: `_soundfile_data/COPYING`) |
| `pycaw` | Adjusts the Windows audio endpoint master volume | 20260927 | AndreMiras | MIT |
| `comtypes` | Windows COM bindings (used by `pycaw`) | 1.5.1 | Thomas Heller, Comtypes Developers | MIT |
| `PyInstaller` (build-time only) | Packages the Windows onedir executable | 6.22.3 | PyInstaller Development Team | GPL-2.0-or-later with the bundled-application exception (build tool only; packaged output is not GPL-licensed) |

- License texts for these libraries and their transitive dependencies (e.g. `cffi`, `pycparser`, `tqdm`) ship inside the release archive under `_internal/<package>.dist-info/licenses/` (some as `<package>.dist-info/LICENSE`).
- Standard Apache License 2.0 text: `THIRD_PARTY_LICENSES/Apache-2.0.txt`. See also the repository root `THIRD_PARTY_NOTICES.md`.
