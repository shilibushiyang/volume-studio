# Volume Balance & Private SFX Control (Desktop) v0.2.7

This folder contains the Windows desktop edition (source + onedir folder-bundle build for fast startup). Its display name is **Volume Balance & Private SFX Control (Desktop)**, distinct from the Edge extension **音量平衡和私人音效控制**; the project name is `volume-studio`, current version is `v0.2.7` (released on GitHub as `desktop-v0.2.7`).

The UI supports **live Chinese / English switching**: the button at the top-right redraws the whole UI immediately and saves `language` (`zh` / `en`) to `设置.json`. First launch follows the Windows display language (Chinese Windows → Chinese, others → English). Chinese README: [`README.md`](README.md).

## Features

- Listens in real time to whatever the Windows default playback device is playing (WASAPI loopback): browsers, players, live streams, speakers or headphones all work.
- **System volume balance**: same makeup-gain + compressor parameters as the Edge extension (default quiet boost +6 dB, volume ceiling −16 dB, 8:1 ratio / 4 dB soft knee / 5 ms attack / 180 ms release). The desktop edition approximates this gain chain by smoothly modulating the system master volume; no audio stream is changed, and pitch and speed are untouched. Silent input keeps the base volume; stopping restores the original volume.
- **System mute**: the speaker icon at the top-right of the status card mutes / unmutes with one click; live original/processed dB, dual level bars, current gain, reduction, and detection status.
- **Two suppression sources**:
  1. Built-in laughter detection: YAMNet audio-event model plus the existing `laughter-calibration.json` confirmation / hold / music-continuation logic, shared with the Edge extension;
  2. Example learning: record the current sound (6 seconds) or learn from files in the UI, or simply drop files into the `典例/` folder next to the exe. New, changed, or removed files are re-learned automatically — no restart or manual training.
- When a target sound is detected, system master volume is smoothly lowered (−30 to −90 dB, default −70 dB, near silence) and restored afterwards.
- Adjusts system volume only (gain / dynamics / loudness); no pitch or speed change, no audio files modified. All detection and feature extraction run locally; nothing is uploaded.
- Footer notice: Free & open source · Resale or paid distribution prohibited · v0.2.7.

## UI sections (matching the Edge extension)

1. Top main button "Start listening to system audio / Stop listening & restore original audio", output device, system master volume (base), mode pill, and the **中文 / English** language button at the top-right.
2. "System mute" card: original / processed level (dB + level bars), current gain, reduction, detection status, one-click speaker mute at the top-right, latest event.
3. "System volume balance" card: enable switch, volume ceiling −24…0 dB (step 2, default −16), quiet boost 0…+12 dB (step 1, default +6, 13 steps).
4. "Automatic laughter detection & suppression" card: switch, suppression strength −30…−90 dB (step 10, default −70), built-in laughter score / label.
5. "Example learning" card: Record current sound (6 s), Open examples folder, Learn from files…, Relearn now on one row; folder-watch switch, learning status, example match score, sensitivity threshold 0.50–0.92 (default 0.72).

## How desktop volume balance works

The desktop app cannot inject a filter into other applications' audio streams, so volume balance, suppression, and mute act on the default playback device's **master volume**:

- WASAPI loopback capture happens before the endpoint volume stage, so the detector always sees the original audio and can lower master volume to suppress target sounds;
- `BalanceProcessor` is driven by 10 ms captured levels, computes makeup gain and compressor envelope with the same shared parameters as the extension, multiplies by suppression / mute factors to get an "effective gain", and maps it to `base × gain`;
- Quiet boost is capped by the system master volume 100% limit; silent input keeps the base volume; stopping or an abnormal exit restores the base;
- If the user drags system volume manually, the app treats the new actual volume as a new base by inverting the current gain.

## Example learning

- Record: clicking "Record current sound (6 s)" records up to 6 seconds of 48 kHz stereo loopback into a temporary file in a background thread. Pressing the same button while recording truncates early and keeps the recorded part (under 0.5 s → "too short", not saved). When recording ends (6 s or early truncation), a dialog asks whether to save: Save moves it to `典例/典例_YYYYMMDD_HHMMSS.wav` and triggers learning; Discard discards it. All-silent recordings are discarded with a message.
- Auto-watch: with "Watch folder for changes and keep learning" enabled, the app checks `典例/` about every 1.2 seconds (name, size, modification time) and re-learns additions/deletions/edits in the background, typically effective within 1–3 seconds, with no restart or manual training. When disabled, only recording, file import, or "Relearn now" updates the bank.
- Import: choose WAV / MP3 / FLAC / OGG files (M4A / AAC requires `ffmpeg` on PATH) and they are copied into `典例/`; identical duplicates are skipped, same-name different-content files get a `(2)` suffix.
- Learning: each file is sliced into 0.975 s windows (0.3 s hop), silent windows filtered out, up to 160 windows; 1024-dim YAMNet embeddings.
- Matching: cosine similarity against per-dimension standardized statistics of the last 90 non-target windows (at least 15). Background stats use a 4-window (1.2 s) delayed commit; candidate event frames never enter the background.
- Confirmation: default threshold 0.72; 2 hits within 800 ms, or 2 consecutive strong hits (threshold + 0.12), or a single similarity ≥ 0.90 confirms directly; hold 1500 ms.
- After listening starts, about 5–7 seconds of normal audio are needed to establish background stats; example matching activates afterwards. Silence is not counted as background.

## Download

- GitHub Release: [`desktop-v0.2.7`](https://github.com/shilibushiyang/volume-studio/releases/tag/desktop-v0.2.7)
- Release archive: `dist\volume-studio-desktop-v0.2.7.zip` (matches the `desktop-v0.2.7` Release asset). Extract the full archive and double-click `音量平衡和私人音效控制-桌面版.exe` (keep it next to `_internal`; do not copy the exe alone — use a desktop shortcut instead).
- The archive includes `使用说明.txt`, `使用说明_EN.txt`, `LICENSE`, `THIRD_PARTY_NOTICES.md`, `THIRD_PARTY_LICENSES\Apache-2.0.txt`, and `典例\说明.txt` (bilingual).

## Run from source

Requires Python 3.13 (64-bit) with Tkinter:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## Build folder-bundle exe (onedir, fast startup)

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean volume-studio-desktop.spec --distpath dist --workpath build
```

Output folder: `dist\volume-studio-desktop-v0.2.7\`, containing `音量平衡和私人音效控制-桌面版.exe` (~8 MB) and `_internal\` (dependencies and model assets). Onedir skips unpacking ~52 MB on every launch, renders the first window with stdlib only, and loads the model/audio engine on a background thread. The release zip (`volume-studio-desktop-v0.2.7.zip`) must include the whole folder layout (exe, `_internal\`, `典例\说明.txt`, `使用说明.txt`, `使用说明_EN.txt`, `LICENSE`, `THIRD_PARTY_NOTICES.md`, `THIRD_PARTY_LICENSES\Apache-2.0.txt`); `_internal\assets\NOTICE-yamnet.txt` is bundled automatically from the `assets\` directory. It must NOT include the user's `设置.json`. Keep `_internal` next to the exe (use shortcuts instead of moving the exe alone).

## Settings and CLI self-tests

- `设置.json` (next to the exe): `balance_enabled`, `ceiling_db`, `boost_db`, `builtin_enabled`, `strength_db`, `example_threshold`, `auto_watch`, `language` (`zh` / `en`).
- `--self-test`: offline checks (model assets, 521 outputs, 1024-dim embeddings, built-in gate, synthetic example learning, matcher, balance policy, example import / WAV writer, audio backend imports). Writes `desktop-selftest.json` (or `--self-test-out <path>`).
- `--engine-test`: live smoke test (WASAPI loopback ~3 s + master volume set/restore round trip), writes `desktop-engine-test.json`.

## Third-party components and licenses

The desktop edition bundles the Google YAMNet audio event classification model (`_internal\assets\yamnet.tflite`, `yamnet_class_map.csv`, Google LLC, Apache License 2.0, source <https://tfhub.dev/google/yamnet/1>; attribution in `_internal\assets\NOTICE-yamnet.txt`) and uses these open-source Python runtime libraries: `ai-edge-litert` (Apache License 2.0), `NumPy` / `soundcard` / `soundfile` (BSD-3-Clause; `soundfile` bundles `libsndfile`, LGPL-2.1, see `_internal\_soundfile_data\COPYING`), `pycaw` (MIT), `comtypes` (MIT), and others. License texts live under `_internal\<package>.dist-info\licenses\`. See the bundled `THIRD_PARTY_NOTICES.md`, `THIRD_PARTY_LICENSES\Apache-2.0.txt`, and the repository root `THIRD_PARTY_NOTICES.md` for the full list. PolyForm Noncommercial 1.0.0 applies only to this project's original code; third-party components remain under their own licenses.

## Known limitations

- Adjusts the **master volume** of the default playback device, not individual app sessions; all apps get quieter together. Sample-level true-peak limiting like the extension is not possible.
- Stopping, closing the window, or an abnormal exit restores the original volume; if the process is force-killed from Task Manager, system volume may stay lowered — raise it manually.
- Dragging system volume during suppression or balancing makes the app treat that position as the new base volume.
- No code-signing certificate is purchased, so Windows SmartScreen may warn "Unknown publisher".
- License: PolyForm Noncommercial 1.0.0 (see `LICENSE` at the repository root). Free and open source; resale or paid distribution is prohibited. For third-party components, see "Third-party components and licenses" above.