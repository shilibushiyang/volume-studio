"""Core audio analysis for the volume-studio Windows desktop app.

No GUI / capture / COM dependencies here so the detection logic can be
tested offline and reused from the UI or self-test entry points.
"""

from __future__ import annotations

import csv
import filecmp
import json
import math
import shutil
import subprocess
import tempfile
import wave
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import soundfile as sf
from ai_edge_litert.interpreter import Interpreter

import vs_i18n

SR = 16000
WIN = 15600          # YAMNet input: 0.975 s @ 16 kHz
HOP = 4800           # 0.3 s analysis step
MIN_RMS = 0.0015
EMB_DIM = 1024

SUPPORTED_EXTS = {".wav", ".mp3", ".flac", ".ogg", ".oga", ".m4a", ".aac"}
SIMPLE_DECODE_EXTS = {".wav", ".mp3", ".flac", ".ogg", ".oga"}


def load_labels(path: Path) -> list[str]:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    indexed = sorted(((int(r["index"]), r["display_name"]) for r in rows), key=lambda x: x[0])
    return [name for _, name in indexed]


def load_calibration(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def resample_to_16k(mono: np.ndarray, sample_rate: int) -> np.ndarray:
    y = np.asarray(mono, dtype=np.float32)
    if sample_rate == SR or y.size == 0:
        return y
    if sample_rate == 48000:
        n = (len(y) // 3) * 3
        if n == 0:
            return y.astype(np.float32)
        return y[:n].reshape(-1, 3).mean(axis=1).astype(np.float32)
    n_out = max(1, int(round(len(y) * SR / float(sample_rate))))
    x_old = np.arange(len(y), dtype=np.float64)
    x_new = np.arange(n_out, dtype=np.float64) * (sample_rate / float(SR))
    return np.interp(x_new, x_old, y).astype(np.float32)


def _decode_with_ffmpeg(path: Path) -> np.ndarray:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError(vs_i18n.t("core.err.ffmpeg_missing"))
    proc = subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(SR), "pipe:1"],
        check=False,
        capture_output=True,
    )
    if proc.returncode != 0 or not proc.stdout:
        msg = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError(msg[-1] if msg else vs_i18n.t("core.err.ffmpeg_decode"))
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def read_audio_16k(path: Path) -> np.ndarray:
    """Decode an example audio file to mono float32 at 16 kHz."""
    try:
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
        mono = data.mean(axis=1).astype(np.float32)
        return resample_to_16k(mono, int(sr))
    except Exception as first_error:
        if path.suffix.lower() in SIMPLE_DECODE_EXTS or not shutil.which("ffmpeg"):
            raise RuntimeError(vs_i18n.t("core.err.decode_failed", error=first_error)) from first_error
        return _decode_with_ffmpeg(path)


def iter_windows(y: np.ndarray, win: int = WIN, hop: int = HOP) -> np.ndarray:
    """Return a 2D array of analysis windows, padding short clips."""
    y = np.asarray(y, dtype=np.float32)
    if len(y) < win:
        padded = np.zeros(win, dtype=np.float32)
        start = (win - len(y)) // 2
        padded[start:start + len(y)] = y
        return padded[None, :]
    starts = list(range(0, len(y) - win + 1, hop))
    last = len(y) - win
    if last > 0 and last % hop != 0:
        starts.append(last)
    return np.stack([y[s:s + win] for s in starts], axis=0)


class YamnetModel:
    """YAMNet TFLite wrapper returning AudioSet scores and 1024-d features."""

    def __init__(self, model_bytes: bytes):
        self._interp = Interpreter(
            model_content=model_bytes,
            experimental_preserve_all_tensors=True,
        )
        self._interp.allocate_tensors()
        self._input_idx = self._interp.get_input_details()[0]["index"]
        self._output_idx = None
        self._embed_idx = None
        for detail in self._interp.get_tensor_details():
            name = str(detail.get("name", ""))
            shape = list(detail.get("shape", []))
            if name.endswith("layer32/final_output") and detail.get("dtype") == np.float32:
                self._output_idx = int(detail["index"])
            if "layer28/reduce_mean" in name and len(shape) == 4 and int(shape[-1]) == EMB_DIM:
                self._embed_idx = int(detail["index"])
        if self._output_idx is None:
            outs = self._interp.get_output_details()
            self._output_idx = int(outs[-1]["index"])
        self._lock = __import__("threading").Lock()

    @property
    def ready(self) -> bool:
        return self._output_idx is not None and self._embed_idx is not None

    def infer(self, window: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        if not self.ready:
            raise RuntimeError(vs_i18n.t("core.err.model_feature_missing"))
        w = np.ascontiguousarray(window, dtype=np.float32)
        if w.shape[0] != WIN:
            raise ValueError(f"window must be {WIN} samples, got {w.shape[0]}")
        with self._lock:
            self._interp.set_tensor(self._input_idx, w)
            self._interp.invoke()
            scores = np.array(self._interp.get_tensor(self._output_idx)[0], dtype=np.float32, copy=True)
            emb = self._interp.get_tensor(self._embed_idx).reshape(-1)
        if np.issubdtype(emb.dtype, np.integer):
            detail = self._interp.get_tensor_details()[self._embed_idx]
            quant = detail.get("quantization") or (0.0, 0)
            zero_point = int(quant[1] or 0)
            # Keep integer feature units (shifted to be non-negative). The
            # matcher z-scores every dimension against rolling background
            # statistics, so a global scale factor is irrelevant, and the
            # +1e-3 std regularisation stays calibrated to these units.
            if zero_point < 0:
                emb = emb.astype(np.float32) - float(zero_point)
            elif zero_point > 0:
                emb = emb.astype(np.float32) - float(zero_point)
            else:
                emb = emb.astype(np.int16).astype(np.float32) + 128.0
        else:
            emb = emb.astype(np.float32)
        return scores, emb


def score_from_row(row: np.ndarray, labels: list[str], label_to_idx: dict[str, int], calibration: dict):
    top_idx = int(np.argmax(row))
    top_score = float(row[top_idx])
    top_class = labels[top_idx] if 0 <= top_idx < len(labels) else ""
    best = 0.0
    best_class = ""
    for group in calibration.get("groups", []) or []:
        for name in group.get("names", []) or []:
            idx = label_to_idx.get(name)
            if idx is None:
                continue
            value = float(row[idx])
            if value > best:
                best = value
                best_class = name
    ext = calibration.get("musicExtension", {}) or {}
    aux_scores = {}
    for cls_name in {ext.get("musicClass", "Music"), ext.get("speechClass", "Speech")}:
        idx = label_to_idx.get(cls_name)
        aux_scores[cls_name] = float(row[idx]) if idx is not None else 0.0
    return best, best_class, top_score, top_class, aux_scores


class LaughterGate:
    """Python port of extension/core/detector.js LaughterGate."""

    def __init__(self, calibration: dict):
        self.calibration = calibration or {}
        self.threshold = float(self.calibration.get("threshold", 0.10))
        self.hold_ms = float(self.calibration.get("holdMs", 1200))

        guard = self.calibration.get("speechGuard", {}) or {}
        self.guard_enabled = guard.get("enabled") is True
        self.guard_classes = set(guard.get("classes") or ["Speech", "Music"])
        self.guard_dominant_min = float(guard.get("dominantMin", 0.60))
        self.guard_target_max = float(guard.get("targetMax", 0.10))

        conf = self.calibration.get("confirmation", {}) or {}
        self.conf_window_ms = float(conf.get("windowMs", 800))
        self.conf_min_hits = max(1, int(conf.get("minHits", 2)))
        self.conf_strong_threshold = float(conf.get("strongThreshold", 0.19))
        self.conf_strong_hits = max(1, int(conf.get("strongHits", 2)))
        self.conf_strong_gap_ms = float(conf.get("strongGapMs", 250))

        ext = self.calibration.get("musicExtension", {}) or {}
        self.music_ext_enabled = ext.get("enabled") is True
        self.music_class = str(ext.get("musicClass", "Music"))
        self.speech_class = str(ext.get("speechClass", "Speech"))
        self.music_min = float(ext.get("musicMin", 0.8))
        self.speech_max = float(ext.get("speechMax", 0.05))
        self.music_ext_max_ms = float(ext.get("maxMs", 15000))
        self.music_ext_grace_ms = float(ext.get("graceMs", 250))
        self.music_ext_min_peak = float(ext.get("minEventPeak", 0.30))

        self.reset()

    def reset(self) -> None:
        now_neg = -1e18
        self.hold_until = now_neg
        self.last_trigger_at = now_neg
        self.active = False
        self.hit_times: list[float] = []
        self.strong_run = 0
        self.last_strong_hit_at = now_neg
        self.event_peak = 0.0

    def _guarded(self, score: float, aux: dict | None) -> bool:
        if not self.guard_enabled or not aux:
            return False
        top_class = str(aux.get("topClass", ""))
        top_score = float(aux.get("topScore", 0.0))
        return (
            top_class in self.guard_classes
            and top_score >= self.guard_dominant_min
            and score < self.guard_target_max
        )

    def update(self, score: float, now_ms: float, aux: dict | None = None) -> dict:
        s = max(0.0, float(score or 0.0))
        now = float(now_ms or 0.0)
        guarded = self._guarded(s, aux)
        hit = (not guarded) and s >= self.threshold

        cutoff = now - self.conf_window_ms
        if self.hit_times:
            self.hit_times = [t for t in self.hit_times if now - t <= self.conf_window_ms]
        if hit:
            self.hit_times.append(now)

        strong = hit and s >= self.conf_strong_threshold
        if strong:
            if now - self.last_strong_hit_at <= self.conf_strong_gap_ms:
                self.strong_run += 1
            else:
                self.strong_run = 1
            self.last_strong_hit_at = now
        else:
            self.strong_run = 0

        confirmed = (
            len(self.hit_times) >= self.conf_min_hits
            or self.strong_run >= self.conf_strong_hits
        )
        was_active = now < self.hold_until
        extended = False
        if confirmed:
            self.hold_until = max(self.hold_until, now + self.hold_ms)
            self.last_trigger_at = now
            self.event_peak = max(self.event_peak, s)
        elif hit and was_active:
            self.hold_until = max(self.hold_until, now + self.hold_ms)
            self.last_trigger_at = now
            self.event_peak = max(self.event_peak, s)
        elif aux and self.music_ext_enabled and now < self.hold_until + self.music_ext_grace_ms:
            if self.event_peak >= self.music_ext_min_peak:
                scores = aux.get("scores") or {}
                music = float(scores.get(self.music_class, 0.0))
                speech = float(scores.get(self.speech_class, 0.0))
                within_cap = (now - self.last_trigger_at) <= self.music_ext_max_ms
                if within_cap and music >= self.music_min and speech <= self.speech_max:
                    self.hold_until = max(self.hold_until, now + self.hold_ms)
                    extended = True

        if not extended and now >= self.hold_until + self.music_ext_grace_ms:
            self.event_peak = 0.0
            self.strong_run = 0

        self.active = now < self.hold_until
        return {
            "active": self.active,
            "score": s,
            "guarded": guarded,
            "extended": extended,
            "holdRemainingMs": max(0.0, self.hold_until - now),
        }


@dataclass
class ExampleFileInfo:
    name: str
    windows: int
    duration_s: float


@dataclass
class ExampleBank:
    refs: np.ndarray | None = None
    file_index: np.ndarray | None = None
    files: list[ExampleFileInfo] = field(default_factory=list)
    signature: tuple = ()
    errors: list[str] = field(default_factory=list)

    @property
    def total_windows(self) -> int:
        return 0 if self.refs is None else int(self.refs.shape[0])

    @property
    def count(self) -> int:
        return len(self.files)


def folder_signature(folder: Path) -> tuple:
    items = []
    try:
        for p in sorted(Path(folder).iterdir(), key=lambda x: x.name.lower()):
            if not p.is_file():
                continue
            if p.suffix.lower() not in SUPPORTED_EXTS:
                continue
            try:
                st = p.stat()
                items.append((p.name, st.st_mtime_ns, st.st_size))
            except OSError:
                continue
    except OSError:
        pass
    return tuple(items)


def build_example_bank(folder: Path, model_bytes: bytes, max_windows_per_file: int = 160) -> ExampleBank:
    """Analyse every supported audio file in the folder into reference embeddings."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    files = []
    try:
        for p in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
            if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS and not p.name.startswith("."):
                files.append(p)
    except OSError:
        files = []
    signature = folder_signature(folder)
    if not files:
        return ExampleBank(signature=signature)

    model = YamnetModel(model_bytes)
    refs_all = []
    file_index = []
    infos: list[ExampleFileInfo] = []
    errors: list[str] = []
    for path in files:
        try:
            y = read_audio_16k(path)
            if y.size < 1600:
                raise RuntimeError(vs_i18n.t("core.err.audio_too_short"))
            duration_s = len(y) / float(SR)
            windows = iter_windows(y)
            rms = np.sqrt(np.mean(windows * windows, axis=1))
            max_rms = float(rms.max()) if rms.size else 0.0
            keep = rms >= max(MIN_RMS, 0.05 * max_rms)
            if not keep.any():
                keep = np.ones(len(windows), dtype=bool)
            windows = windows[keep]
            if len(windows) > max_windows_per_file:
                pick = np.linspace(0, len(windows) - 1, max_windows_per_file).round().astype(int)
                windows = windows[pick]
            embs = []
            for w in windows:
                _, emb = model.infer(w)
                embs.append(emb)
            refs = np.stack(embs, axis=0).astype(np.float32)
            refs_all.append(refs)
            file_index.extend([len(infos)] * len(refs))
            infos.append(ExampleFileInfo(name=path.name, windows=len(refs), duration_s=round(duration_s, 2)))
        except Exception as exc:
            errors.append(vs_i18n.t("core.err.file_failed", name=path.name, err=exc))

    if not refs_all:
        return ExampleBank(signature=signature, errors=errors)
    return ExampleBank(
        refs=np.concatenate(refs_all, axis=0),
        file_index=np.asarray(file_index, dtype=np.int32),
        files=infos,
        signature=signature,
        errors=errors,
    )


class BackgroundStats:
    """Rolling statistics of normal (non-triggered) audio embeddings."""

    def __init__(self, maxlen: int = 90, min_count: int = 15):
        self._buf: deque[np.ndarray] = deque(maxlen=maxlen)
        self.min_count = min_count
        self._mu: np.ndarray | None = None
        self._sd: np.ndarray | None = None
        self._dirty = True

    def clear(self) -> None:
        self._buf.clear()
        self._mu = None
        self._sd = None
        self._dirty = True

    def add(self, emb: np.ndarray) -> None:
        self._buf.append(emb.astype(np.float32, copy=True))
        self._dirty = True

    @property
    def ready(self) -> bool:
        return len(self._buf) >= self.min_count

    @property
    def count(self) -> int:
        return len(self._buf)

    def stats(self) -> tuple[np.ndarray, np.ndarray] | None:
        if not self._buf:
            return None
        if self._dirty or self._mu is None or self._sd is None:
            arr = np.stack(self._buf, axis=0)
            self._mu = arr.mean(axis=0).astype(np.float32)
            self._sd = (arr.std(axis=0) + 1e-3).astype(np.float32)
            self._dirty = False
        return self._mu, self._sd


class ExampleMatcher:
    """Few-shot matcher: compares live YAMNet features with user examples.

    Features are standardised by the rolling background mean/std, so normal
    speech/music of the currently playing audio becomes the reference
    distribution and only sound patterns close to the examples trigger.
    """

    def __init__(self, hold_ms: float = 1500, window_ms: float = 800,
                 min_hits: int = 2, strong_delta: float = 0.12, strong_gap_ms: float = 800):
        self.hold_ms = float(hold_ms)
        self.window_ms = float(window_ms)
        self.min_hits = max(1, int(min_hits))
        self.strong_delta = float(strong_delta)
        self.strong_gap_ms = float(strong_gap_ms)
        self.reset()

    def reset(self) -> None:
        self.hold_until = -1e18
        self.hit_times: list[float] = []
        self.strong_run = 0
        self.last_strong_hit_at = -1e18
        self.active = False
        self.last_score = 0.0
        self.last_file = ""

    def update(self, emb: np.ndarray | None, now_ms: float, bank: ExampleBank | None,
               bg: BackgroundStats, threshold: float) -> dict:
        now = float(now_ms)
        score = 0.0
        best_file = ""
        hit = False
        ready = bank is not None and bank.refs is not None and bg.ready and emb is not None
        if ready:
            mu, sd = bg.stats()
            z = (np.asarray(emb, dtype=np.float32) - mu) / sd
            z_norm = float(np.linalg.norm(z))
            if z_norm > 1e-8 and bank.refs is not None and bank.file_index is not None:
                refz = (bank.refs - mu) / sd
                ref_norms = np.linalg.norm(refz, axis=1)
                denom = ref_norms * z_norm
                valid = denom > 1e-8
                if valid.any():
                    sims = np.full(len(refz), -1.0, dtype=np.float32)
                    sims[valid] = (refz[valid] @ z) / denom[valid]
                    best_i = int(np.argmax(sims))
                    score = float(sims[best_i])
                    fi = int(bank.file_index[best_i])
                    if 0 <= fi < len(bank.files):
                        best_file = bank.files[fi].name
                    hit = score >= float(threshold)
        if hit:
            cutoff = now - self.window_ms
            self.hit_times = [t for t in self.hit_times if t >= cutoff]
            self.hit_times.append(now)
        else:
            self.hit_times = [t for t in self.hit_times if now - t <= self.window_ms]

        strong_threshold = min(0.97, float(threshold) + self.strong_delta)
        strong = hit and score >= strong_threshold
        if strong:
            if now - self.last_strong_hit_at <= self.strong_gap_ms:
                self.strong_run += 1
            else:
                self.strong_run = 1
            self.last_strong_hit_at = now
        else:
            self.strong_run = 0

        confirmed = len(self.hit_times) >= self.min_hits or self.strong_run >= self.min_hits
        # A single extremely close match is reliable enough on its own.
        if hit and score >= max(0.90, float(threshold)):
            confirmed = True
        was_active = now < self.hold_until
        if confirmed or (hit and was_active):
            self.hold_until = max(self.hold_until, now + self.hold_ms)
        self.active = now < self.hold_until
        self.last_score = score
        self.last_file = best_file
        return {
            "active": self.active,
            "score": score,
            "file": best_file,
            "hit": hit,
            "ready": ready,
            "holdRemainingMs": max(0.0, self.hold_until - now),
        }


# ---------------------------------------------------------------------------
# Volume balance (mirrors the extension's makeup -> compressor chain)
# ---------------------------------------------------------------------------

BALANCE_DEFAULT_CEILING_DB = -16.0
BALANCE_DEFAULT_BOOST_DB = 6.0


class BalanceProcessor:
    """Loudness-balance gain policy matching the Edge extension's DSP.

    Extension chain: makeup gain (+boostDb) -> DynamicsCompressor(threshold =
    ceilingDb, knee = 4 dB, ratio = 8, attack = 5 ms, release = 180 ms).
    The desktop app applies the resulting gain through the Windows endpoint
    master volume, so this processor tracks a smooth gain-reduction envelope
    and the resulting net balance gain.
    """

    KNEE_DB = 4.0
    RATIO = 8.0
    ATTACK_S = 0.005
    RELEASE_S = 0.18
    GATE_DB = -55.0   # below this the desktop keeps the base volume (no boost)

    def __init__(self, enabled: bool = True, ceiling_db: float = BALANCE_DEFAULT_CEILING_DB,
                 boost_db: float = BALANCE_DEFAULT_BOOST_DB):
        self.enabled = bool(enabled)
        self.ceiling_db = float(ceiling_db)
        self.boost_db = float(boost_db)
        self.reduction_db = 0.0
        self.last_level_db = -120.0
        self.configure(enabled, ceiling_db, boost_db)

    def configure(self, enabled: bool | None = None, ceiling_db: float | None = None,
                  boost_db: float | None = None) -> None:
        if enabled is not None:
            self.enabled = bool(enabled)
        if ceiling_db is not None:
            self.ceiling_db = max(-24.0, min(0.0, float(ceiling_db)))
        if boost_db is not None:
            self.boost_db = max(0.0, min(12.0, float(boost_db)))
        if not self.enabled:
            self.reduction_db = 0.0

    def reset(self) -> None:
        self.reduction_db = 0.0
        self.last_level_db = -120.0

    def info(self) -> dict:
        """Current balance gain without advancing the envelope."""
        if not self.enabled:
            return {"gain_db": 0.0, "gain_linear": 1.0, "reduction_db": 0.0,
                    "input_db": self.last_level_db}
        if self.last_level_db < self.GATE_DB:
            return {"gain_db": 0.0, "gain_linear": 1.0,
                    "reduction_db": self.reduction_db, "input_db": self.last_level_db}
        gain_db = self.boost_db - self.reduction_db
        return {
            "gain_db": gain_db,
            "gain_linear": 10.0 ** (gain_db / 20.0),
            "reduction_db": max(0.0, self.reduction_db),
            "input_db": self.last_level_db,
        }

    def _target_reduction(self, level_db: float) -> float:
        x = level_db + self.boost_db          # makeup gain comes before compressor
        over = x - self.ceiling_db
        half_knee = self.KNEE_DB / 2.0
        slope = 1.0 - 1.0 / self.RATIO
        if over <= -half_knee:
            return 0.0
        if over >= half_knee:
            return over * slope
        return slope * ((over + half_knee) ** 2) / (2.0 * self.KNEE_DB)

    def step(self, level_db: float, dt_s: float = 0.01, enabled: bool | None = None) -> dict:
        """Advance the gain envelope by one audio block and return its state."""
        on = self.enabled if enabled is None else bool(enabled)
        level = float(level_db)
        self.last_level_db = level
        if not on:
            self.reduction_db = 0.0
            return {"gain_db": 0.0, "gain_linear": 1.0, "reduction_db": 0.0, "input_db": level}

        if level < self.GATE_DB:
            # Keep the user's base volume when there is no meaningful audio.
            coef = 1.0 - math.exp(-max(0.0, float(dt_s)) / self.RELEASE_S)
            self.reduction_db += (0.0 - self.reduction_db) * coef
            return {"gain_db": 0.0, "gain_linear": 1.0,
                    "reduction_db": self.reduction_db, "input_db": level}

        target = self._target_reduction(level)
        tau = self.ATTACK_S if target > self.reduction_db else self.RELEASE_S
        coef = 1.0 - math.exp(-max(0.0, float(dt_s)) / tau)
        self.reduction_db += (target - self.reduction_db) * coef
        gain_db = self.boost_db - self.reduction_db
        return {
            "gain_db": gain_db,
            "gain_linear": 10.0 ** (gain_db / 20.0),
            "reduction_db": max(0.0, self.reduction_db),
            "input_db": level,
        }


# ---------------------------------------------------------------------------
# Typical-sound learning helpers (WAV writer + importing files into 典例/)
# ---------------------------------------------------------------------------

def write_wav_pcm16(path: Path, audio: np.ndarray, sample_rate: int) -> None:
    """Write float audio in [-1, 1] as 16-bit PCM WAV (mono or multi-channel)."""
    arr = np.asarray(audio, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr[:, None]
    pcm = (np.clip(arr, -1.0, 1.0) * 32767.0).round().astype("<i2")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(target), "wb") as handle:
        handle.setnchannels(int(arr.shape[1]))
        handle.setsampwidth(2)
        handle.setframerate(int(sample_rate))
        handle.writeframes(pcm.tobytes())


def import_learning_files(folder: Path, paths: list[Path]) -> dict:
    """Copy user-selected audio files into the 典例 folder with unique names."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    skipped: list[str] = []
    errors: list[str] = []
    for raw in paths:
        src = Path(raw)
        try:
            if not src.is_file():
                errors.append(vs_i18n.t("core.err.file_missing", name=src.name))
                continue
            if src.suffix.lower() not in SUPPORTED_EXTS:
                errors.append(vs_i18n.t("core.err.unsupported_format", name=src.name))
                continue
            dest = folder / src.name
            if dest.exists():
                try:
                    if dest.stat().st_size == src.stat().st_size and filecmp.cmp(dest, src, shallow=False):
                        skipped.append(src.name)
                        continue
                except OSError:
                    pass
                stem, suffix = dest.stem, dest.suffix
                n = 2
                while dest.exists():
                    dest = folder / f"{stem} ({n}){suffix}"
                    n += 1
            shutil.copy2(src, dest)
            copied.append(dest.name)
        except Exception as exc:
            errors.append(vs_i18n.t("core.err.file_failed", name=src.name, err=exc))
    return {"copied": copied, "skipped": skipped, "errors": errors}