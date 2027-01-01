# Volume Balance & Private SFX Control (volume-studio)

**English | [简体中文](README.md)**

> **Free and open source — resale or paid distribution is prohibited.** Licensed under [PolyForm Noncommercial 1.0.0](LICENSE). If you paid for this code, you were scammed.

A Manifest V3 extension for Edge / Chromium that processes the active tab's audio locally in real time. It keeps normal speech at a steadier volume and automatically reduces typical laughter and exaggerated comedic sound effects to near-silence. **All audio is processed in browser memory on your device; nothing is recorded, stored, or uploaded.**

![English popup screenshot](docs/popup-v0.2.6-en.png)

Edge extension current version: **v0.2.7**; Windows desktop edition current version: **v0.2.7** (separate release, see below).

## Windows desktop edition (separate from the extension)

The desktop edition is displayed as **Volume Balance & Private SFX Control (Desktop)** to distinguish it from the Edge extension. It processes Windows system audio (default playback device) with system volume balance, one-click mute, built-in laughter detection, and example-based sound learning (record up to 6 seconds or import files, and add sounds to suppress at any time). The UI can switch live between Chinese and English from the top-right button. The extension and desktop edition are independent.

- Release tag: `desktop-v0.2.7` (the extension tag is `v0.2.7`)
- Download: `volume-studio-desktop-v0.2.7.zip` ([Release](https://github.com/shilibushiyang/volume-studio/releases/tag/desktop-v0.2.7); folder-based build: extract the full archive and keep the exe next to `_internal`)
- Source and details: [`desktop/README.md`](desktop/README.md) · [English](desktop/README.en.md)

## Features

- **Tab mute**: mute the current tab with one click and restore the original audio with another click.
- **Tab volume balance**: lowers loud peaks and gently lifts quiet passages for steadier overall volume.
  - Volume ceiling (compressor): -24 to 0 dB, in 2 dB steps, default -16 dB
  - Quiet boost: 0 to +12 dB, in 1 dB steps, default +6 dB
- **Automatic laughter detection & suppression**: runs a local YAMNet audio event classifier in the extension and targets typical laughter and exaggerated SFX while mostly leaving normal speech and music alone. Adjustable suppression strength: -30 to -90 dB, in 10 dB steps, default -70 dB.
- **Multi-tab processing**: each tab runs independently with its own mute and stop state; volume balance and suppression settings stay in sync across tabs.
- **Keyboard shortcuts**: `Ctrl+Shift+6` starts processing on the active tab (even after a manual stop), and `Ctrl+Shift+7` stops the active tab and restores original audio. macOS uses `Command+Shift+6` / `Command+Shift+7`. Both can be changed on the browser's extension shortcuts page.
- **Live status**: original level, processed level, current gain, reduction amount, detector score, and model state.
- **Language**: UI, extension name, description, and shortcut descriptions follow the browser UI language. Simplified Chinese browsers get Chinese; other browsers get English.

Only gain, dynamics, loudness, and timeline volume automation are applied; **pitch and playback speed are never changed**.

## Install and use

### From Releases (recommended)

1. Open the repository's **Releases** page, download the latest `volume-balance-private-sfx-edge-v0.2.7.zip`, and extract it.
2. Open `edge://extensions` in Edge (or `chrome://extensions` in Chrome) and enable Developer mode.
3. Click **Load unpacked** and select the extracted `volume-balance-private-sfx-edge-v0.2.7` folder containing `manifest.json`.
4. Open a regular web page (http/https) playing video or audio, then click the extension icon in the toolbar. The popup starts processing automatically. You can also press `Ctrl+Shift+6` to start the active tab directly and `Ctrl+Shift+7` to stop it.

> Browser security requires a real user action (click or keyboard shortcut) before tab audio can be captured. A manual stop leaves the tab on original audio; click **Start processing this tab** or press `Ctrl+Shift+6` to resume. A full page reload or a new page requires another click on the extension icon. Browser-internal pages such as `edge://` and `chrome://` are not supported.

### From source

Clone this repository, open `edge://extensions`, choose **Load unpacked**, and select the `extension/` folder. You can also open the bilingual project page at <https://shilibushiyang.github.io/volume-studio/>.

## Privacy and permissions

- Audio is processed only in memory on your device; **it is not sent to a server or written to disk**.
- No personal data is collected; there are no ads, analytics, trackers, or remote code.
- The YAMNet model and MediaPipe WASM runtime are bundled with the extension.

| Permission | Purpose |
|---|---|
| `tabCapture` | Captures the current tab's audio only after you click the extension icon, click the Start button, or use the Start shortcut |
| `activeTab` | Checks whether the current tab is a supported http/https page |
| `offscreen` | Runs Web Audio processing and playback in a background document |
| `storage` | Saves local settings; per-tab manual-stop state stays in session memory |

See [`docs/privacy.en.html`](docs/privacy.en.html) for the full English privacy policy (also available in [简体中文](docs/privacy.html)).

## Project layout

```text
extension/            # Loadable MV3 extension source
  manifest.json
  _locales/           # English (default) and Simplified Chinese strings
  core/               # Pure JS: settings.js / detector.js / gain-policy.js (no chrome.* dependencies)
  src/                # background / offscreen / worklet / popup
  models/             # yamnet.tflite, model attribution NOTICE.txt, and laughter calibration JSON
  vendor/mediapipe/   # Local WASM runtime and license files
  icons/              # Extension icons 16/32/48/128
docs/                 # Bilingual GitHub Pages site, privacy policies, screenshots
desktop/              # Windows desktop edition source, manual, and build script (separate tag desktop-v0.2.7)
THIRD_PARTY_NOTICES.md    # Third-party components, model sources, and license notices (bilingual)
THIRD_PARTY_LICENSES/     # Full Apache License 2.0 text (third-party license copy)
README.md             # Chinese README (with English overview)
README.en.md          # English README
LICENSE
```

## Detection notes and boundaries

- Uses the maximum YAMNet score among the laughter group and onomatopoeic animal group; threshold 0.04, hold 1500 ms, inference every 100 ms with immediate updates to the AudioWorklet.
- To avoid suppressing ordinary speech: weak target scores are ignored when Speech or Music is strongly dominant (topScore ≥ 0.6 and target score < 0.1); triggering requires at least 2 hits within 800 ms or 2 consecutive strong hits (≥ 0.19).
- Music extension for up to 15 seconds is only enabled after a strong typical laughter event (peak ≥ 0.30) and only while audio is instrumental (Music ≥ 0.8 and Speech ≤ 0.05).
- Limitations: animal videos (goat/duck bleats, etc.) may still trigger suppression; instrumental music immediately after strong laughter may stay suppressed briefly; detection varies across videos. You can disable automatic laughter suppression, stop processing, or mute the tab at any time.

## License and commercial restrictions

This project uses the **PolyForm Noncommercial License 1.0.0**:

- Personal study, research, experiments, and other noncommercial use are allowed.
- **Commercial use is prohibited** without written permission, including repackaging, reselling, charging others, or including it in a paid service.
- For commercial licensing, contact the maintainer through this repository's Issues.

Third-party components (Google YAMNet model, Google MediaPipe runtime, etc.) remain under their respective licenses (Apache License 2.0); see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md), `extension/vendor/mediapipe/LICENSE`, and `NOTICE` for the full list, copyright attribution, and sources. YAMNet model page: <https://tfhub.dev/google/yamnet/1>. The noncommercial restriction above applies only to this project's original code and does not alter third-party licenses.