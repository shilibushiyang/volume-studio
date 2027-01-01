# 音量平衡和私人音效控制（桌面版） v0.2.7

本目录是桌面版程序（目录版 / onedir 打包，启动更快）的源码与构建脚本。显示名「音量平衡和私人音效控制（桌面版）」，与 Edge 扩展版「音量平衡和私人音效控制」区分；工程名 `volume-studio`，当前版本为 `v0.2.7`（已发布到 GitHub Release `desktop-v0.2.7`）。

界面支持 **中文 / English** 实时切换：右上角语言按钮切换后立即重绘整个界面，并保存到 `设置.json` 的 `language`（`zh` / `en`）；首次启动默认跟随 Windows 显示语言（中文系统用中文，其他系统用英文）。English README: [`README.en.md`](README.en.md)。

## 功能

- 实时监听 Windows 默认播放设备正在播放的系统声音（WASAPI 回环）：浏览器、播放器、直播等外放或耳机声音都适用。
- **系统音量平衡**：与 Edge 插件同参数的补偿增益 + 动态压缩（默认小声提升 +6 dB、音量上限 −16 dB、8:1 / 软拐点 4 dB / attack 5 ms / release 180 ms）。桌面版通过平滑调制系统主音量来近似该增益链路，不改动音频流，不变调、不变速；静音输入保持基准音量，停止监听恢复原音量。
- **系统静音**：状态卡片右上角喇叭图标一键静音 / 取消静音；实时显示原声音量、处理后音量、双电平条、当前增益、压缩量、检测状态。
- **叠加两种压制来源**：
  1. 内置笑声检测：YAMNet 音频事件模型 + 现有 `laughter-calibration.json` 的确认 / 保持 / 音乐延续逻辑，与 Edge 插件版同源；
  2. 典例学习：在界面里“录制当前声音（6 秒）”或“从文件学习…”加入声音，也可以把文件放进 exe 同目录 `典例/` 文件夹自动学习；文件增删改会自动重新学习，不需要重启或手动训练。
- 检测到目标声音时平滑压低系统主音量（−30～−90 dB 可选，默认 −70 dB，约等于静音），结束后自动恢复。
- 仅调整系统音量（增益 / 动态 / 响度），不变调、不变速、不改动任何音频文件；所有检测与特征计算都在本机，不上传。
- 界面底部声明：免费开源 · 禁止倒卖或付费出售 · v0.2.7。

## 界面分区（与 Edge 插件对应）

1. 顶部主按钮“开始监听系统声音 / 停止监听并恢复原声”、输出设备、系统主音量（基准）、模式标签。
2. “系统静音”卡片：原声音量 / 处理后音量（dB + 电平条）、当前增益、压缩量、检测状态、右上角喇叭一键静音、最近事件。
3. “系统音量平衡”卡片：启用开关、音量上限 −24…0 dB（步进 2，默认 −16）、小声提升 0…+12 dB（步进 1，默认 +6，共 13 个挡位）。
4. “自动笑声检测与压制”卡片：开关、压制强度 −30…−90 dB（步进 10，默认 −70）、内置笑声分数 / 标签。
5. “典例学习”卡片：录制当前声音（6 秒）、打开典例文件夹、从文件学习…、立即重新学习排成一行；自动监听文件夹开关、学习状态、典例匹配分数、典例灵敏度阈值 0.50～0.92（默认 0.72）。

## 桌面版音量平衡的说明

桌面程序无法给其他应用的音频流注入滤波器，因此音量平衡、压制、静音统一作用于默认播放设备的**主音量**：

- WASAPI 回环捕获发生在系统音量处理之前，检测器始终看到原声，因此可以把主音量压低来屏蔽目标声音；
- `BalanceProcessor` 用 10 ms 的捕获电平驱动，按与插件一致的公共参数计算补偿增益与压缩包络，再乘上压制因子 / 静音因子，得到“有效增益”并映射到 `base × gain`；
- 小声提升受系统主音量 100% 上限限制；静音时保持基准音量；停止监听或异常退出时恢复基准；
- 用户手动拖动系统音量时，程序会把新的实际音量按当前增益反推为新的基准音量。

## 典例学习

- 录制：点击“录制当前声音（6 秒）”后，后台线程通过默认播放设备的 WASAPI 回环录制最长 6 秒 48 kHz 双声道，先写入临时文件。录制中再次按同一按钮可提前截断，保留已录制部分（不足 0.5 秒会提示太短，不保存）。结束时（6 秒自动结束或提前截断）弹出提醒询问是否保存：选择“保存”则移动到 `典例/典例_YYYYMMDD_HHMMSS.wav` 并立即触发重新学习；选择“不保存”则丢弃。全程静音会丢弃并提示。
- 自动读取：开启“自动监听文件夹变化并继续学习”后，程序约每 1.2 秒检查一次 `典例/` 文件夹（文件名、大小、修改时间）；发现新增、删除或修改会在后台重新学习，通常 1～3 秒内生效，不需要重启或手动点训练。关闭该开关后，只有录制、从文件学习或点击“立即重新学习”时才会更新。
- 导入：选择 WAV / MP3 / FLAC / OGG（M4A / AAC 需 PATH 中有 ffmpeg）文件后，复制进 `典例/`；同名同内容跳过，同名不同内容自动追加 `(2)` 后缀。
- 学习：`典例/` 文件夹变化会触发后台重建；每个文件按 0.975 秒窗、0.3 秒步进取窗，过滤静音窗，最多 160 窗；YAMNet 1024 维嵌入。
- 匹配：最近 90 个非目标窗口（至少 15 个）的滚动均值 / 标准差做逐维标准化，再算余弦相似度。背景统计采用 4 窗（1.2 秒）延迟提交，候选事件帧不进入背景。
- 确认规则：默认阈值 0.72；800 ms 内至少 2 次命中，或连续 2 次强命中（阈值 + 0.12），或单次相似度 ≥ 0.90 直接确认；保持 1500 ms。
- 开始监听后需要约 5～7 秒正常声音建立背景统计，之后典例匹配生效。静音不计入背景采样。

## 下载

- GitHub Release：[`desktop-v0.2.7`](https://github.com/shilibushiyang/volume-studio/releases/tag/desktop-v0.2.7)
- 发布压缩包：`dist\volume-studio-desktop-v0.2.7.zip`（与上方 `desktop-v0.2.7` Release 附件一致）。下载并完整解压后，双击里面的 `音量平衡和私人音效控制-桌面版.exe`（需与同目录 `_internal` 放在一起，不要单独拷走 exe，可在桌面建快捷方式）。
- 压缩包内已附带 `使用说明.txt`、`使用说明_EN.txt`、`LICENSE`、`THIRD_PARTY_NOTICES.md`、`THIRD_PARTY_LICENSES\Apache-2.0.txt` 和 `典例\说明.txt`（中英双语）。

## 从源码运行

需要带 Tkinter 的 Python 3.13（64 位）：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## 构建目录版 exe（onedir，快速启动）

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean volume-studio-desktop.spec --distpath dist --workpath build
```

输出目录：`dist\volume-studio-desktop-v0.2.7\`，内含 `音量平衡和私人音效控制-桌面版.exe`（约 8 MB）与 `_internal\`（依赖库与模型资源）。目录版免去每次启动解压约 52 MB 的开销，首窗用标准库先行渲染，模型与音频引擎在后台线程加载。发布用的 zip（`volume-studio-desktop-v0.2.7.zip`）需包含整个目录结构（exe、`_internal\`、`典例\说明.txt`、`使用说明.txt`、`使用说明_EN.txt`、`LICENSE`、`THIRD_PARTY_NOTICES.md`、`THIRD_PARTY_LICENSES\Apache-2.0.txt`），其中 `_internal\assets\NOTICE-yamnet.txt` 由 `assets\` 目录自动打包，且**不要**打包用户的 `设置.json`；用户自行移动时请保持 exe 与 `_internal` 在同一目录（可用快捷方式）。

## 设置与命令行自检

- `设置.json`（exe 同目录）：`balance_enabled`、`ceiling_db`、`boost_db`、`builtin_enabled`、`strength_db`、`example_threshold`、`auto_watch`、`language`（`zh` / `en`）。
- `--self-test`：离线自检（模型资源、521 类输出、1024 维特征、内置门控、合成典例学习、匹配器、音量平衡策略、典例导入 / WAV 写出、音频后端导入），结果写入 `desktop-selftest.json`（可用 `--self-test-out <路径>` 指定）。
- `--engine-test`：实时冒烟测试（WASAPI 回环约 3 秒 + 主音量设置与恢复往返），结果写入 `desktop-engine-test.json`。

## 第三方组件与许可

桌面版内置 Google YAMNet 音频事件分类模型（`_internal\assets\yamnet.tflite`、`yamnet_class_map.csv`，Google LLC，Apache License 2.0，来源 <https://tfhub.dev/google/yamnet/1>，归属声明见 `_internal\assets\NOTICE-yamnet.txt`），并随包使用以下开源 Python 运行库：`ai-edge-litert`（Apache License 2.0）、`NumPy` / `soundcard` / `soundfile`（BSD-3-Clause；`soundfile` 附带 `libsndfile`，LGPL-2.1，见 `_internal\_soundfile_data\COPYING`）、`pycaw`（MIT）、`comtypes`（MIT）等。各库许可原文位于 `_internal\<包名>.dist-info\licenses\`。完整清单与说明见随包的 `THIRD_PARTY_NOTICES.md`、`THIRD_PARTY_LICENSES\Apache-2.0.txt` 及仓库根目录 `THIRD_PARTY_NOTICES.md`。PolyForm Noncommercial 1.0.0 仅适用于本项目自有代码，第三方组件仍受其各自许可约束。

## 已知限制

- 调整的是系统默认播放设备的**主音量**，不是单个应用会话；多个应用同时发声时会一起变安静；无法实现插件版那种样本级真峰值限制。
- 停止监听、关闭窗口或程序异常时会恢复原音量；若进程被任务管理器强制结束，系统音量可能停在压低状态，需要手动调回。
- 压制或平衡期间手动拖动系统音量，程序会把它当作新的基准音量。
- 未购买代码签名证书，Windows SmartScreen 可能提示“未知发布者”。
- 许可：PolyForm Noncommercial 1.0.0（见仓库根目录 `LICENSE`），免费开源，禁止倒卖或付费出售；第三方组件许可见上一节「第三方组件与许可」。