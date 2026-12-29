"""Small bilingual (Simplified Chinese / English) string table for the desktop app."""

from __future__ import annotations

import ctypes

_LANG = "zh"


def detect_default_language() -> str:
    """Use Chinese on Chinese Windows UI, English elsewhere."""
    try:
        lang_id = int(ctypes.windll.kernel32.GetUserDefaultUILanguage()) & 0x3FF
        return "zh" if lang_id == 0x04 else "en"
    except Exception:
        return "zh"


def set_language(lang: str) -> None:
    global _LANG
    _LANG = "en" if str(lang).lower().startswith("en") else "zh"


def get_language() -> str:
    return _LANG


def t(key: str, **kwargs) -> str:
    table = STRINGS.get(_LANG) or STRINGS["zh"]
    template = table.get(key)
    if template is None:
        template = STRINGS["zh"].get(key, key)
    if not kwargs:
        return template
    try:
        return template.format(**kwargs)
    except Exception:
        return template


def source_text(builtin: bool = False, example: bool = False, example_file: str = "") -> str:
    parts: list[str] = []
    if builtin:
        parts.append(t("source.builtin"))
    if example:
        parts.append(t("source.example_named", file=example_file) if example_file else t("source.example"))
    return " + ".join(parts)


STRINGS: dict[str, dict[str, str]] = {
    "zh": {
        # Header / language
        "app.name": "音量平衡和私人音效控制（桌面版）",
        "header.subtitle": "实时音量平衡 · 典例学习 · 本机处理，不上传",
        "header.lang_toggle": "English",
        "lang.name.zh": "中文",
        "lang.name.en": "English",
        "log.language_switched": "界面语言：{language}",
        "log.ready": "就绪：点击“开始监听”启用音量平衡、内置笑声与典例压制",
        "log.engine_loading": "正在后台加载音频与检测引擎，界面可先行操作（加载完成即可开始监听）…",
        "log.engine_load_failed": "音频与检测引擎加载失败：{err}",

        # Main controls / status
        "pill.error": "出错",
        "pill.muted": "已静音",
        "pill.suppressing": "正在压制",
        "pill.balancing": "音量平衡中",
        "pill.listening": "监听中",
        "pill.stopped": "已停止",
        "btn.start": "开始监听系统声音",
        "btn.stop": "停止监听并恢复原声",
        "btn.stopping": "正在停止…",
        "device.none": "输出设备：未开始",
        "device.label": "输出设备：{name}",
        "master.none": "系统主音量：--",
        "master.plain": "系统主音量：{pct:.0f}%",
        "master.base": "系统主音量：{pct:.0f}%（基准 {base:.0f}%）",
        "headline.muted": "已静音：系统声音已暂停",
        "headline.suppressing": "正在压制：{source}",
        "headline.warmup": "监听中 · 正在采样背景，稍候典例生效",
        "headline.balancing": "监听中 · 音量平衡中",
        "headline.listening": "监听中 · 等待目标声音",
        "headline.interrupted": "监听已中断",
        "headline.idle": "未开始监听",

        # Mute / level card
        "card.mute.title": "系统静音",
        "mute.hint.oneclick": "一键静音",
        "mute.hint.after_start": "开始监听后可用",
        "mute.hint.muted": "已静音 · 点喇叭取消",
        "label.original": "原声音量",
        "label.processed": "处理后音量",
        "stat.idle": "未开始监听",
        "detect.idle": "检测状态：未开始处理",
        "gain.idle": "当前增益 1.00×",
        "gain.muted": "当前增益 0.00×（静音）",
        "gain.tiny": "当前增益 0.0000×",
        "gain.small": "当前增益 {gain:.4f}×",
        "gain.normal": "当前增益 {gain:.2f}×",
        "reduction.text": "压缩量 {db:.1f} dB",
        "event.prefix": "最近事件：{text}",
        "detect.status": "检测状态：{phase} · 最近分数 {score:.2f}{extra}",
        "phase.triggered": "已触发 · 压制保持中",
        "phase.listening": "监听中",

        # Balance card
        "section.balance.title": "系统音量平衡",
        "section.balance.sub": "系统主音量自动增益",
        "check.balance": "启用音量平衡（响的压一点、轻的补一点）",
        "label.ceiling": "音量上限（压缩点）",
        "label.boost": "小声提升",
        "cap.db0": "0 dB",
        "cap.boost_max": "+12 dB",
        "balance.tip": "静音时保持基准音量；小声提升受系统音量 100% 上限限制。停止监听会恢复原音量。",

        # Laughter card
        "section.laugh.title": "自动笑声检测与压制",
        "section.laugh.sub": "内置通用模型",
        "check.laugh": "检测到笑声时自动压低系统音量",
        "label.strength": "压制强度",
        "cap.strength_light": "轻 −30 dB",
        "cap.strength_heavy": "−90 接近静音",
        "builtin.off": "内置笑声：已关闭",
        "builtin.idle": "内置笑声：待机",
        "builtin.score": "内置笑声：{score:.2f}{extra}",
        "builtin.extra": "（{label}）",
        "match.extra": "（{file}）",

        # Examples card
        "section.examples.title": "典例学习",
        "section.examples.sub": "叠加在内置笑声检测之上",
        "examples.desc": "把想屏蔽的声音录下来或选择文件加入典例库；录制最长6秒，再按一次可提前截断，结束后会询问是否保存到「典例」文件夹。程序会自动监听该文件夹（WAV / MP3 / FLAC / OGG），听到相似声音会自动压低系统音量。",
        "examples.folder": "典例文件夹：{path}",
        "btn.record": "录制当前声音（6 秒）",
        "btn.open_examples": "打开典例文件夹",
        "btn.import": "从文件学习…",
        "btn.relearn": "立即重新学习",
        "check.auto_watch": "自动监听文件夹变化并继续学习（推荐）",
        "examples.none": "当前没有典例；点击录制或放入文件后会自动学习",
        "example_match.none": "典例匹配：暂未添加典例",
        "label.threshold": "典例灵敏度阈值",
        "cap.threshold_sensitive": "0.50 更灵敏（可能误压）",
        "cap.threshold_strict": "0.92 更保守",
        "footer.notice": "免费开源 · 禁止倒卖或付费出售 · v{version}",
        "footer.note": "仅调整系统音量（增益 / 动态 / 响度），不变调、不变速、不改动任何音频文件",
        "record.button_countdown": "再次按下截断并保存 · 剩 {remain:.1f}s",
        "record.status": "正在录制典例（最长 {seconds:.0f} 秒，约剩 {remain:.1f} 秒）… 再按一次录制键可提前截断并保存",
        "record.truncating_btn": "正在截断…",
        "record.prompt_btn": "等待确认…",
        "examples.status.truncating": "正在截断录制，保留已录制的部分…",
        "examples.status.prompt": "录制完成，等待确认是否保存…",
        "examples.status.building": "正在学习典例…",
        "examples.status.failed": "学习失败：{err}",
        "examples.status.errors_zero": "未能学习：{first}{more}",
        "examples.status.more_failed": "（另有 {n} 个文件失败）",
        "examples.status.learned": "已自动学习 {count} 个典例（{windows} 段特征）",
        "examples.status.partial": " · 部分文件未学习",
        "example_match.warmup": "典例匹配：正在采样正常声音作背景（{count}/{need}，约 {remain:.0f} 秒）",
        "example_match.score": "典例匹配：{score:.2f}{extra}",
        "example_match.learned_idle": "典例匹配：已学习 {count} 个典例（开始监听后生效）",
        "source.builtin": "内置笑声",
        "source.example": "典例",
        "source.example_named": "典例「{file}」",
        "source.target": "目标声音",

        # App actions / logs / dialogs
        "log.balance_on": "已开启音量平衡",
        "log.balance_off": "已关闭音量平衡",
        "log.mute_need_start": "请先开始监听，再使用一键静音",
        "log.muted": "已一键静音系统声音",
        "log.unmuted_balance": "已取消静音，恢复音量平衡",
        "log.unmuted_normal": "已取消静音，恢复原声",
        "log.open_examples_failed": "无法打开典例文件夹：{err}",
        "log.truncating": "正在截断录制，保留已录制的部分…",
        "log.record_start": "开始录制典例（最长 6 秒，再按一次可提前截断），请播放要学习的声音…",
        "log.record_canceled": "已取消典例录制",
        "log.record_failed": "典例录制未完成：{err}",
        "log.save_failed": "保存典例失败：{err}",
        "log.saved_example": "已保存典例：{name}（{seconds:.1f} 秒，{rms_db:.1f} dB），正在自动学习…",
        "log.discarded": "已丢弃本次录制（{seconds:.1f} 秒），未保存到典例文件夹",
        "log.import_dialog_failed": "无法打开文件选择框：{err}",
        "log.imported": "已加入 {count} 个典例文件，开始自动学习…",
        "log.import_skipped": "{count} 个文件已在典例库中，无需重复加入",
        "log.import_errors": "部分文件未加入：{err}",
        "log.start_failed": "启动失败，请查看提示",
        "dialog.save_title": "保存典例录制",
        "dialog.yes": "保存",
        "dialog.no": "不保存",
        "dialog.record_truncated": "已提前截断录制，实际时长 {seconds:.1f} 秒。\n\n是否保存到「典例」文件夹并加入自动学习？",
        "dialog.record_full": "录制完成，实际时长 {seconds:.1f} 秒。\n\n是否保存到「典例」文件夹并加入自动学习？",
        "dialog.save_failed_title": "保存失败",
        "dialog.save_failed_body": "无法保存到典例文件夹：\n{err}",
        "dialog.import_title": "选择要加入典例的声音",
        "filter.audio": "音频文件",
        "filter.all": "所有文件",
        "err.unknown": "未知错误",
        "err.temp_missing": "找不到临时录制文件",
        "err.record_save_failed": "保存失败：{err}",

        # Engine logs / errors
        "log.auto_learned": "已自动学习 {count} 个典例（{windows} 段特征）",
        "log.examples_empty": "典例文件夹为空，当前仅使用内置笑声检测",
        "log.example_failed": "典例未学习：{err}",
        "log.prev_exiting": "上一轮监听仍在退出，请稍后再试",
        "log.started": "开始监听系统声音（实时音量平衡 + 本机检测）",
        "log.threads_alive": "部分后台线程尚未退出",
        "log.stopped": "已停止监听并恢复原音量",
        "log.suppressing": "正在压制：{source}",
        "log.suppression_ended_balance": "已停止压制，恢复音量平衡",
        "log.suppression_ended_normal": "已恢复原音量",
        "err.com_init": "COM 初始化失败（0x{hr:08X}）",
        "err.no_playback_device": "没有找到默认播放设备，请先连接扬声器或耳机",
        "err.no_loopback": "默认播放设备不支持系统回环监听",
        "err.capture_failed": "无法监听系统声音：{error}",
        "err.start_failed": "无法启动系统声音监听：{exc}",
        "err.detect_failed": "检测线程出错：{exc}",
        "err.volume_control": "无法控制系统音量：{exc}",
        "rec.err.no_playback_device": "没有找到默认播放设备",
        "rec.err.no_loopback": "默认播放设备不支持系统回环录音",
        "rec.err.canceled": "已取消录制",
        "rec.err.capture_failed": "无法录制系统声音：{error}",
        "rec.err.too_short": "录制时间太短（不足 0.5 秒），本次未保存",
        "rec.err.no_audio": "没有录到声音",
        "rec.err.silent": "没有录到有效声音，请先播放要学习的声音再录制",

        # Core errors
        "core.err.ffmpeg_missing": "缺少 ffmpeg，无法解码该格式",
        "core.err.ffmpeg_decode": "ffmpeg 解码失败",
        "core.err.decode_failed": "无法解码音频：{error}",
        "core.err.model_feature_missing": "模型缺少音频特征层",
        "core.err.audio_too_short": "音频太短",
        "core.err.file_missing": "{name}：文件不存在",
        "core.err.unsupported_format": "{name}：不支持的格式",
        "core.err.file_failed": "{name}：{err}",
    },
    "en": {
        # Header / language
        "app.name": "Volume Balance & Private SFX Control (Desktop)",
        "header.subtitle": "Real-time volume balance · Example learning · Processed locally, never uploaded",
        "header.lang_toggle": "中文",
        "lang.name.zh": "中文",
        "lang.name.en": "English",
        "log.language_switched": "Interface language: {language}",
        "log.ready": "Ready: click Start listening to enable volume balance, built-in laughter detection, and example suppression",
        "log.engine_loading": "Loading audio and detection engine in the background — the UI is already usable…",
        "log.engine_load_failed": "Failed to load audio and detection engine: {err}",

        # Main controls / status
        "pill.error": "Error",
        "pill.muted": "Muted",
        "pill.suppressing": "Suppressing",
        "pill.balancing": "Balancing",
        "pill.listening": "Listening",
        "pill.stopped": "Stopped",
        "btn.start": "Start listening to system audio",
        "btn.stop": "Stop listening & restore original audio",
        "btn.stopping": "Stopping…",
        "device.none": "Output device: Not started",
        "device.label": "Output device: {name}",
        "master.none": "System master volume: --",
        "master.plain": "System master volume: {pct:.0f}%",
        "master.base": "System master volume: {pct:.0f}% (base {base:.0f}%)",
        "headline.muted": "Muted: System audio is paused",
        "headline.suppressing": "Suppressing: {source}",
        "headline.warmup": "Listening · Sampling background audio; examples will activate shortly",
        "headline.balancing": "Listening · Volume balancing",
        "headline.listening": "Listening · Waiting for target sounds",
        "headline.interrupted": "Listening interrupted",
        "headline.idle": "Not listening",

        # Mute / level card
        "card.mute.title": "System mute",
        "mute.hint.oneclick": "One-click mute",
        "mute.hint.after_start": "Available after listening starts",
        "mute.hint.muted": "Muted · click the speaker to unmute",
        "label.original": "Original level",
        "label.processed": "Processed level",
        "stat.idle": "Not listening",
        "detect.idle": "Detection: Not processing",
        "gain.idle": "Current gain 1.00×",
        "gain.muted": "Current gain 0.00× (muted)",
        "gain.tiny": "Current gain 0.0000×",
        "gain.small": "Current gain {gain:.4f}×",
        "gain.normal": "Current gain {gain:.2f}×",
        "reduction.text": "Reduction {db:.1f} dB",
        "event.prefix": "Latest event: {text}",
        "detect.status": "Detection: {phase} · Latest score {score:.2f}{extra}",
        "phase.triggered": "Triggered · Suppression held",
        "phase.listening": "Listening",

        # Balance card
        "section.balance.title": "System volume balance",
        "section.balance.sub": "Automatic gain on system master volume",
        "check.balance": "Enable volume balance (lower loud parts, lift quiet parts)",
        "label.ceiling": "Volume ceiling (compression point)",
        "label.boost": "Quiet boost",
        "cap.db0": "0 dB",
        "cap.boost_max": "+12 dB",
        "balance.tip": "Keeps the base volume on silence; quiet boost is capped by the system volume 100% limit. Stopping restores the original volume.",

        # Laughter card
        "section.laugh.title": "Automatic laughter detection & suppression",
        "section.laugh.sub": "Built-in general model",
        "check.laugh": "Automatically lower system volume when laughter is detected",
        "label.strength": "Suppression strength",
        "cap.strength_light": "Light −30 dB",
        "cap.strength_heavy": "−90 Near silence",
        "builtin.off": "Built-in laughter: Off",
        "builtin.idle": "Built-in laughter: Standby",
        "builtin.score": "Built-in laughter: {score:.2f}{extra}",
        "builtin.extra": " ({label})",
        "match.extra": " ({file})",

        # Examples card
        "section.examples.title": "Example learning",
        "section.examples.sub": "Added on top of built-in laughter detection",
        "examples.desc": "Record a sound or add files to the example library to suppress them. Recording lasts up to 6 s; press again to truncate early; after recording you'll be asked whether to save to the examples folder. The app watches that folder (WAV / MP3 / FLAC / OGG) and lowers system volume when similar sounds are heard.",
        "examples.folder": "Examples folder: {path}",
        "btn.record": "Record current sound (6 s)",
        "btn.open_examples": "Open examples folder",
        "btn.import": "Learn from files…",
        "btn.relearn": "Relearn now",
        "check.auto_watch": "Watch folder for changes and keep learning (recommended)",
        "examples.none": "No examples yet; record a sound or add files to start learning",
        "example_match.none": "Example match: No examples added",
        "label.threshold": "Example sensitivity threshold",
        "cap.threshold_sensitive": "0.50 More sensitive (may over-trigger)",
        "cap.threshold_strict": "0.92 More conservative",
        "footer.notice": "Free & open source · Resale or paid distribution prohibited · v{version}",
        "footer.note": "Adjusts system volume only (gain / dynamics / loudness); no pitch, speed, or audio files are changed",
        "record.button_countdown": "Press again to stop & save · {remain:.1f}s left",
        "record.status": "Recording example (up to {seconds:.0f} s, about {remain:.1f} s left)… Press again to stop early and save",
        "record.truncating_btn": "Stopping…",
        "record.prompt_btn": "Waiting for confirmation…",
        "examples.status.truncating": "Stopping early and keeping the recorded part…",
        "examples.status.prompt": "Recording finished; waiting for save confirmation…",
        "examples.status.building": "Learning examples…",
        "examples.status.failed": "Learning failed: {err}",
        "examples.status.errors_zero": "Could not learn: {first}{more}",
        "examples.status.more_failed": " ({n} other file(s) failed)",
        "examples.status.learned": "{count} examples learned ({windows} feature windows)",
        "examples.status.partial": " · Some files were not learned",
        "example_match.warmup": "Example match: Sampling normal audio as background ({count}/{need}, about {remain:.0f} s)",
        "example_match.score": "Example match: {score:.2f}{extra}",
        "example_match.learned_idle": "Example match: {count} examples learned (active after listening starts)",
        "source.builtin": "Built-in laughter",
        "source.example": "Example",
        "source.example_named": "Example \"{file}\"",
        "source.target": "target sound",

        # App actions / logs / dialogs
        "log.balance_on": "Volume balance enabled",
        "log.balance_off": "Volume balance disabled",
        "log.mute_need_start": "Start listening before using one-click mute",
        "log.muted": "System audio muted",
        "log.unmuted_balance": "Unmuted; volume balance restored",
        "log.unmuted_normal": "Unmuted; original volume restored",
        "log.open_examples_failed": "Could not open examples folder: {err}",
        "log.truncating": "Stopping recording early; keeping the recorded part…",
        "log.record_start": "Recording example (up to 6 s; press again to truncate early). Play the sound you want to learn…",
        "log.record_canceled": "Example recording canceled",
        "log.record_failed": "Example recording failed: {err}",
        "log.save_failed": "Failed to save example: {err}",
        "log.saved_example": "Saved example: {name} ({seconds:.1f} s, {rms_db:.1f} dB). Learning…",
        "log.discarded": "Discarded the recording ({seconds:.1f} s); not saved to the examples folder",
        "log.import_dialog_failed": "Could not open the file picker: {err}",
        "log.imported": "Added {count} example files. Learning…",
        "log.import_skipped": "{count} files are already in the example library; skipped",
        "log.import_errors": "Some files were not added: {err}",
        "log.start_failed": "Failed to start; see the message above",
        "dialog.save_title": "Save example recording",
        "dialog.yes": "Save",
        "dialog.no": "Discard",
        "dialog.record_truncated": "Recording stopped early. Actual length: {seconds:.1f}\u00a0s.\n\nSave it to the examples folder and learn it automatically?",
        "dialog.record_full": "Recording finished. Actual length: {seconds:.1f} s.\n\nSave it to the examples folder and learn it automatically?",
        "dialog.save_failed_title": "Save failed",
        "dialog.save_failed_body": "Could not save to the examples folder:\n{err}",
        "dialog.import_title": "Choose sounds to add as examples",
        "filter.audio": "Audio files",
        "filter.all": "All files",
        "err.unknown": "Unknown error",
        "err.temp_missing": "Temporary recording file not found",
        "err.record_save_failed": "Save failed: {err}",

        # Engine logs / errors
        "log.auto_learned": "Auto-learned {count} examples ({windows} feature windows)",
        "log.examples_empty": "Examples folder is empty; using built-in laughter detection only",
        "log.example_failed": "Example not learned: {err}",
        "log.prev_exiting": "The previous listening session is still stopping; try again shortly",
        "log.started": "Started listening to system audio (real-time volume balance + local detection)",
        "log.threads_alive": "Some background threads have not exited yet",
        "log.stopped": "Stopped listening and restored the original volume",
        "log.suppressing": "Suppressing: {source}",
        "log.suppression_ended_balance": "Suppression ended; volume balance restored",
        "log.suppression_ended_normal": "Original volume restored",
        "err.com_init": "COM initialization failed (0x{hr:08X})",
        "err.no_playback_device": "No default playback device found. Connect speakers or headphones first.",
        "err.no_loopback": "The default playback device does not support system loopback capture",
        "err.capture_failed": "Could not capture system audio: {error}",
        "err.start_failed": "Could not start system audio monitoring: {exc}",
        "err.detect_failed": "Detection thread error: {exc}",
        "err.volume_control": "Could not control system volume: {exc}",
        "rec.err.no_playback_device": "No default playback device found",
        "rec.err.no_loopback": "The default playback device does not support loopback recording",
        "rec.err.canceled": "Recording canceled",
        "rec.err.capture_failed": "Could not record system audio: {error}",
        "rec.err.too_short": "Recording too short (under 0.5 s); not saved",
        "rec.err.no_audio": "No audio was recorded",
        "rec.err.silent": "No usable audio was recorded. Play the sound first, then record.",

        # Core errors
        "core.err.ffmpeg_missing": "ffmpeg is missing; cannot decode this format",
        "core.err.ffmpeg_decode": "ffmpeg decoding failed",
        "core.err.decode_failed": "Could not decode audio: {error}",
        "core.err.model_feature_missing": "Model is missing the audio feature layer",
        "core.err.audio_too_short": "Audio is too short",
        "core.err.file_missing": "{name}: File not found",
        "core.err.unsupported_format": "{name}: Unsupported format",
        "core.err.file_failed": "{name}: {err}",
    },
}