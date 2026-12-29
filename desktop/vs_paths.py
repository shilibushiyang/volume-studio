"""Paths and app metadata for the desktop edition."""

from __future__ import annotations

import sys
from pathlib import Path

APP_NAME = "音量平衡和私人音效控制（桌面版）"
APP_VERSION = "0.2.7"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def app_dir() -> Path:
    """Folder containing the exe (or the desktop source folder in development)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_dir() -> Path:
    """Bundled model/asset folder (inside PyInstaller _MEIPASS when frozen)."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS")) / "assets"
    return Path(__file__).resolve().parent / "assets"


def examples_dir() -> Path:
    return app_dir() / "典例"


def settings_file() -> Path:
    return app_dir() / "设置.json"


EXAMPLES_README = """这个文件夹里的声音 = 要自动压制（屏蔽）的典例

用法：
1. 把想屏蔽的声音文件直接复制进来，可以随时增删改。
2. 也可以在程序界面的“Example learning / 典例学习”里点击录制按钮或“Learn from files… / 从文件学习…”。录制最长 6 秒，录制中再次按录制键可提前截断，结束后会询问是否保存；选择保存后会存入本文件夹并自动学习。
3. 支持 WAV / MP3 / FLAC / OGG（建议单个文件 0.5～15 秒；同类声音可放多个文件，识别更稳）。
4. 程序运行时会自动发现新增或修改的文件并立即学习，不需要重启，也不需要手动点训练。
5. 学习内容仅在当前电脑本机计算，不会上传。

说明：
- 这里不是“跳过名单”，而是把声音本身当作识别模板：播放时听到类似声音就会自动压低系统音量。
- 典例识别会叠加在“自动笑声检测”之上，两者可以同时在设置中开关。

------------------------------------------------------------
Sounds in this folder = examples to suppress automatically

How to use:
1. Copy audio files you want suppressed into this folder. Add, remove, or replace them at any time.
2. Or use the "Example learning" card in the app: click the Record button or "Learn from files…". Recording lasts up to 6 seconds; press the Record button again to stop early. After recording, the app asks whether to save; if you choose Save, the clip is saved here and learned automatically.
3. Supported formats: WAV / MP3 / FLAC / OGG (0.5–15 seconds per file recommended; multiple files of the same kind of sound improve reliability).
4. While the app is running, new or modified files are discovered and learned automatically — no restart or manual training needed.
5. Learning runs locally on this computer only; nothing is uploaded.

Notes:
- This is not a skip list; each file is used as a sound-recognition template. When a similar sound is heard during playback, system volume is lowered automatically.
- Example matching works on top of built-in laughter detection; both can be toggled independently in the app.
"""


def ensure_examples_dir() -> Path:
    folder = examples_dir()
    folder.mkdir(parents=True, exist_ok=True)
    readme = folder / "说明.txt"
    if not readme.exists():
        try:
            readme.write_text(EXAMPLES_README, encoding="utf-8-sig")
        except OSError:
            pass
    return folder