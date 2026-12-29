"""Real-time system audio monitoring, volume balance and ducking for desktop.

Pipeline:
  WASAPI loopback capture -> 16 kHz mono -> YAMNet (built-in laughter gate +
  typical-sound example matcher) -> Windows endpoint master volume actuator.

The desktop edition cannot inject an audio filter into other applications, so
both volume balance and suppression act on the default playback device's
master volume:
  * volume balance continuously follows the captured loudness with the same
    makeup (+boost) -> compressor parameters as the Edge extension and maps
    that gain onto the endpoint volume around the user's base volume;
  * laughter / typical-sound events multiply the gain down to near-silence;
  * manual mute forces the gain to zero.
WASAPI loopback captures the signal before the endpoint volume stage, so the
detector always sees the original audio while speakers become quieter.
"""

from __future__ import annotations

import ctypes
import math
import os
import queue
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable

import numpy as np

import vs_core
import vs_i18n
import vs_paths

CAPTURE_SR = 48000
CAPTURE_BLOCK = 4800        # 100 ms
EXAMPLE_CONFIDENCE_DEFAULT = 0.72
LEVEL_BLOCK_S = 0.010       # 10 ms RMS blocks fed to the balance processor


class EngineState:
    """Thread-safe-ish snapshot state polled by the Tk UI."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.running = False
        self.device_name = ""
        self.error = ""
        # Current 100 ms loopback level (original/system sound, before volume)
        self.level_rms = 0.0
        self.level_db = -120.0
        self.builtin_score = 0.0
        self.builtin_label = ""
        self.builtin_active = False
        self.example_score = 0.0
        self.example_file = ""
        self.example_active = False
        self.example_state = "none"   # none | warmup | ready | building
        self.example_count = 0
        self.example_windows = 0
        self.bg_count = 0
        self.bg_need = 15
        self.active = False
        self.active_source = ""
        self.attenuation_db = 0.0
        # Playback / balance state
        self.balance_enabled = True
        self.ceiling_db = vs_core.BALANCE_DEFAULT_CEILING_DB
        self.boost_db = vs_core.BALANCE_DEFAULT_BOOST_DB
        self.manual_mute = False
        self.mode = "off"            # off | mute | duck | balance | normal
        self.balance_gain_linear = 1.0
        self.balance_reduction_db = 0.0
        self.duck_gain = 1.0
        self.applied_gain = 1.0      # effective endpoint volume / base volume
        self.master_volume = None    # current effective endpoint scalar (0..1)
        self.base_volume = None      # user's base endpoint scalar (0..1)
        # Typical-sound learning
        self.learning_state = "idle"  # idle | recording
        self.learning_progress = 0.0
        self.learning_seconds = 6.0
        self.learning_name = ""
        self.last_event = ""
        self.last_event_key = ""
        self.last_event_kwargs: dict = {}
        self.last_event_stamp = ""

    def snapshot(self) -> dict:
        with self._lock:
            if self.last_event_key:
                last_text = vs_i18n.t(self.last_event_key, **self.last_event_kwargs)
            else:
                last_text = self.last_event
            last_event = f"{self.last_event_stamp}  {last_text}" if last_text else ""
            return {
                "running": self.running,
                "device_name": self.device_name,
                "error": self.error,
                "level_rms": self.level_rms,
                "level_db": self.level_db,
                "builtin_score": self.builtin_score,
                "builtin_label": self.builtin_label,
                "builtin_active": self.builtin_active,
                "example_score": self.example_score,
                "example_file": self.example_file,
                "example_active": self.example_active,
                "example_state": self.example_state,
                "example_count": self.example_count,
                "example_windows": self.example_windows,
                "bg_count": self.bg_count,
                "bg_need": self.bg_need,
                "active": self.active,
                "active_source": self.active_source,
                "attenuation_db": self.attenuation_db,
                "balance_enabled": self.balance_enabled,
                "ceiling_db": self.ceiling_db,
                "boost_db": self.boost_db,
                "manual_mute": self.manual_mute,
                "mode": self.mode,
                "balance_gain_linear": self.balance_gain_linear,
                "balance_reduction_db": self.balance_reduction_db,
                "duck_gain": self.duck_gain,
                "applied_gain": self.applied_gain,
                "master_volume": self.master_volume,
                "base_volume": self.base_volume,
                "learning_state": self.learning_state,
                "learning_progress": self.learning_progress,
                "learning_seconds": self.learning_seconds,
                "learning_name": self.learning_name,
                "last_event": last_event,
            }

    def update(self, **kwargs) -> None:
        with self._lock:
            for key, value in kwargs.items():
                if hasattr(self, key):
                    setattr(self, key, value)


class MonitorEngine:
    """Owns capture, detection and master-volume control threads for a session."""

    def __init__(self, state: EngineState):
        self.state = state
        self.labels = vs_core.load_labels(vs_paths.resource_dir() / "yamnet_class_map.csv")
        self.label_to_idx = {name: i for i, name in enumerate(self.labels)}
        self.calibration = vs_core.load_calibration(vs_paths.resource_dir() / "laughter-calibration.json")
        self.model_bytes = (vs_paths.resource_dir() / "yamnet.tflite").read_bytes()

        self._config_lock = threading.Lock()
        self._builtin_enabled = True
        self._attenuation_db = 70.0
        self._example_threshold = EXAMPLE_CONFIDENCE_DEFAULT
        self._balance_enabled = True
        self._ceiling_db = vs_core.BALANCE_DEFAULT_CEILING_DB
        self._boost_db = vs_core.BALANCE_DEFAULT_BOOST_DB
        self._manual_mute = False

        self._bank_lock = threading.Lock()
        self._bank = vs_core.ExampleBank()

        self._desired_lock = threading.Lock()
        self._desired_active = False
        self._desired_db = 0.0

        self._log_lock = threading.Lock()
        self.logs: deque[tuple[str, str, dict]] = deque(maxlen=80)

        self._stop_event = threading.Event()
        self._audio_q: queue.Queue = queue.Queue(maxsize=120)
        self._level_q: queue.Queue = queue.Queue(maxsize=90)
        self._threads: list[threading.Thread] = []
        self._session_id = 0
        self._last_logged_source = ""

    # ---- config ---------------------------------------------------------
    def set_config(self, builtin_enabled: bool | None = None,
                   attenuation_db: float | None = None,
                   example_threshold: float | None = None,
                   balance_enabled: bool | None = None,
                   ceiling_db: float | None = None,
                   boost_db: float | None = None,
                   manual_mute: bool | None = None) -> None:
        with self._config_lock:
            if builtin_enabled is not None:
                self._builtin_enabled = bool(builtin_enabled)
            if attenuation_db is not None:
                self._attenuation_db = max(30.0, min(90.0, float(attenuation_db)))
            if example_threshold is not None:
                self._example_threshold = max(0.50, min(0.95, float(example_threshold)))
            if balance_enabled is not None:
                self._balance_enabled = bool(balance_enabled)
            if ceiling_db is not None:
                self._ceiling_db = max(-24.0, min(0.0, float(ceiling_db)))
            if boost_db is not None:
                self._boost_db = max(0.0, min(12.0, float(boost_db)))
            if manual_mute is not None:
                self._manual_mute = bool(manual_mute)
            snap = (self._balance_enabled, self._ceiling_db, self._boost_db, self._manual_mute)
        self.state.update(
            balance_enabled=snap[0], ceiling_db=snap[1], boost_db=snap[2],
            manual_mute=snap[3] if self.state.running else False,
        )

    def get_config(self) -> tuple[bool, float, float]:
        with self._config_lock:
            return self._builtin_enabled, self._attenuation_db, self._example_threshold

    def get_playback_config(self) -> dict:
        with self._config_lock:
            return {
                "balance_enabled": self._balance_enabled,
                "ceiling_db": self._ceiling_db,
                "boost_db": self._boost_db,
                "manual_mute": self._manual_mute,
            }

    def set_example_bank(self, bank: vs_core.ExampleBank) -> None:
        with self._bank_lock:
            self._bank = bank
        self.state.update(
            example_count=bank.count,
            example_windows=bank.total_windows,
            example_state=("warmup" if (self.state.running and bank.total_windows)
                           else ("ready" if bank.total_windows else "none")),
        )
        if bank.count:
            self.log_key("log.auto_learned", count=bank.count, windows=bank.total_windows)
        else:
            self.log_key("log.examples_empty")
        for err in bank.errors[:4]:
            self.log_key("log.example_failed", err=err)

    def get_example_bank(self) -> vs_core.ExampleBank:
        with self._bank_lock:
            return self._bank

    # ---- logging --------------------------------------------------------
    def log_key(self, key: str, **kwargs) -> None:
        """Record a semantic event so it can be re-rendered in either language."""
        stamp = time.strftime("%H:%M:%S")
        payload = dict(kwargs)
        with self._log_lock:
            self.logs.append((stamp, key, payload))
        with self.state._lock:
            self.state.last_event = ""
            self.state.last_event_key = key
            self.state.last_event_kwargs = payload
            self.state.last_event_stamp = stamp

    def log(self, message: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        with self._log_lock:
            self.logs.append((stamp, "", {"message": message}))
        with self.state._lock:
            self.state.last_event = message
            self.state.last_event_key = ""
            self.state.last_event_kwargs = {}
            self.state.last_event_stamp = stamp

    def _clear_last_event(self) -> None:
        with self.state._lock:
            self.state.last_event = ""
            self.state.last_event_key = ""
            self.state.last_event_kwargs = {}
            self.state.last_event_stamp = ""

    def log_tail(self, n: int = 8) -> list[tuple[str, str]]:
        with self._log_lock:
            entries = list(self.logs)[-n:]
        out: list[tuple[str, str]] = []
        for stamp, key, kwargs in entries:
            message = vs_i18n.t(key, **kwargs) if key else str(kwargs.get("message", ""))
            out.append((stamp, message))
        return out

    # ---- desired suppression shared with duck/balance thread ------------
    def _set_desired(self, active: bool, db: float) -> None:
        with self._desired_lock:
            self._desired_active = bool(active)
            self._desired_db = float(db)

    def _get_desired(self) -> tuple[bool, float]:
        with self._desired_lock:
            return self._desired_active, self._desired_db

    def _push_level_db(self, level_db: float) -> None:
        try:
            self._level_q.put_nowait(float(level_db))
        except queue.Full:
            try:
                self._level_q.get_nowait()
            except queue.Empty:
                pass
            try:
                self._level_q.put_nowait(float(level_db))
            except queue.Full:
                pass

    def _drain_levels(self) -> list[float]:
        values: list[float] = []
        for _ in range(90):
            try:
                values.append(float(self._level_q.get_nowait()))
            except queue.Empty:
                break
        return values

    # ---- lifecycle ------------------------------------------------------
    def _join_old_threads(self) -> None:
        for t in list(self._threads):
            if t is threading.current_thread():
                continue
            if t.is_alive():
                t.join(timeout=1.5)
        self._threads = [t for t in self._threads if t.is_alive()]

    def start(self) -> bool:
        self._join_old_threads()
        if any(t.is_alive() for t in self._threads):
            self.log_key("log.prev_exiting")
            return False

        self._stop_event.clear()
        for q in (self._audio_q, self._level_q):
            while True:
                try:
                    q.get_nowait()
                except queue.Empty:
                    break
        self._session_id += 1
        bank = self.get_example_bank()
        with self._config_lock:
            self._manual_mute = False
            bal_enabled = self._balance_enabled
            ceiling_db = self._ceiling_db
            boost_db = self._boost_db
            attenuation_db = self._attenuation_db
        self.state.update(
            error="",
            level_rms=0.0,
            level_db=-120.0,
            builtin_score=0.0,
            builtin_label="",
            builtin_active=False,
            example_score=0.0,
            example_file="",
            example_active=False,
            example_state=("warmup" if bank.total_windows else "none"),
            bg_count=0,
            active=False,
            active_source="",
            attenuation_db=0.0,
            manual_mute=False,
            balance_enabled=bal_enabled,
            ceiling_db=ceiling_db,
            boost_db=boost_db,
            balance_gain_linear=1.0,
            balance_reduction_db=0.0,
            duck_gain=1.0,
            applied_gain=1.0,
            mode=("balance" if bal_enabled else "normal"),
        )
        self._clear_last_event()
        self._last_logged_source = ""
        self._set_desired(False, 0.0)

        duck = DuckThread(self, f"duck-{self._session_id}")
        detect = DetectThread(self, f"detect-{self._session_id}")
        capture = CaptureThread(self, f"capture-{self._session_id}")
        self._threads = [duck, detect, capture]
        self.state.update(running=True)
        self.log_key("log.started")
        duck.start()
        detect.start()
        capture.start()
        return True

    def stop(self) -> None:
        self._set_desired(False, 0.0)
        self._stop_event.set()
        # DuckThread restores the original base master volume before exiting.
        current = threading.current_thread()
        for t in list(self._threads):
            if t is current:
                continue
            if t.is_alive():
                t.join(timeout=2.5 if t.name.startswith("duck") else 1.5)
        with self._config_lock:
            self._manual_mute = False
            bal_enabled = self._balance_enabled
        self.state.update(
            running=False,
            active=False,
            active_source="",
            attenuation_db=0.0,
            manual_mute=False,
            mode="off",
            balance_gain_linear=1.0,
            balance_reduction_db=0.0,
            duck_gain=1.0,
            applied_gain=1.0,
            level_rms=0.0,
            level_db=-120.0,
            balance_enabled=bal_enabled,
        )
        if self._threads and any(t.is_alive() for t in self._threads):
            self.log_key("log.threads_alive")
        else:
            self.log_key("log.stopped")
        self._threads = [t for t in self._threads if t.is_alive()]

    def fail(self, message: str) -> None:
        """Called by a worker thread when a fatal error occurs."""
        if self._stop_event.is_set() and not message:
            return
        with self._config_lock:
            self._manual_mute = False
        self.state.update(error=message, running=False, active=False,
                          active_source="", attenuation_db=0.0,
                          builtin_active=False, example_active=False,
                          manual_mute=False, mode="off", applied_gain=1.0,
                          duck_gain=1.0, balance_reduction_db=0.0)
        self._set_desired(False, 0.0)
        self._stop_event.set()
        self.log(message)


# ---------------------------------------------------------------------------
# COM helper for soundcard threads
# ---------------------------------------------------------------------------

def _prepare_soundcard_thread() -> bool:
    """Initialise COM (MTA) if soundcard was already imported in another thread.

    soundcard runs CoInitializeEx only at module import time. A later thread
    that reuses the cached module must initialise COM for itself or media
    foundation calls fail with CO_E_NOTINITIALIZED (0x800401f0). Returns True
    when the caller must call CoUninitialize() in its finally block.
    """
    if "soundcard" not in sys.modules:
        return False
    ole = ctypes.windll.ole32
    ole.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    ole.CoInitializeEx.restype = ctypes.c_long
    hr = int(ole.CoInitializeEx(None, 0)) & 0xFFFFFFFF
    if hr in (0, 1):      # S_OK or S_FALSE (already initialised for this thread)
        return True
    raise RuntimeError(vs_i18n.t("err.com_init", hr=hr))


# ---------------------------------------------------------------------------
# Capture thread: WASAPI loopback on the default playback device
# ---------------------------------------------------------------------------

class CaptureThread(threading.Thread):
    def __init__(self, engine: MonitorEngine, name: str):
        super().__init__(name=name, daemon=True)
        self.engine = engine

    def run(self) -> None:
        engine = self.engine
        stop = engine._stop_event
        need_uninit = False
        try:
            need_uninit = _prepare_soundcard_thread()
            import soundcard as sc
            speaker = sc.default_speaker()
            if speaker is None:
                engine.fail(vs_i18n.t("err.no_playback_device"))
                return
            mic = sc.get_microphone(id=str(speaker.id), include_loopback=True)
            if mic is None:
                engine.fail(vs_i18n.t("err.no_loopback"))
                return
            engine.state.update(device_name=speaker.name)

            last_error: Exception | None = None
            for cap_sr in (CAPTURE_SR, 44100):
                if stop.is_set():
                    return
                try:
                    sub_n = max(1, int(round(cap_sr * LEVEL_BLOCK_S)))
                    with mic.recorder(samplerate=cap_sr, channels=2, blocksize=CAPTURE_BLOCK) as rec:
                        while not stop.is_set():
                            data = rec.record(numframes=CAPTURE_BLOCK)
                            if data is None or len(data) == 0:
                                continue
                            arr = np.asarray(data, dtype=np.float32)
                            if arr.ndim == 2:
                                mono = arr.mean(axis=1)
                            else:
                                mono = arr.reshape(-1)
                            if mono.size == 0:
                                continue
                            # Fast level meter + 10 ms blocks for volume balance.
                            block_rms = float(np.sqrt(np.mean(mono * mono)))
                            block_db = 20.0 * math.log10(max(block_rms, 1e-6))
                            engine.state.update(level_rms=block_rms, level_db=block_db)
                            for start in range(0, mono.size - sub_n + 1, sub_n):
                                seg = mono[start:start + sub_n]
                                seg_rms = float(np.sqrt(np.mean(seg * seg)))
                                engine._push_level_db(20.0 * math.log10(max(seg_rms, 1e-6)))

                            pcm = vs_core.resample_to_16k(mono, cap_sr)
                            if pcm.size == 0:
                                continue
                            try:
                                engine._audio_q.put(pcm, timeout=0.2)
                            except queue.Full:
                                pass
                    return
                except Exception as exc:  # try the next sample rate once
                    last_error = exc
                    if stop.is_set():
                        return
                    time.sleep(0.05)
                    continue
            if last_error is not None and not stop.is_set():
                engine.fail(vs_i18n.t("err.capture_failed", error=last_error))
        except Exception as exc:
            if not stop.is_set():
                engine.fail(vs_i18n.t("err.start_failed", exc=exc))
        finally:
            if need_uninit:
                try:
                    ctypes.windll.ole32.CoUninitialize()
                except Exception:
                    pass


# ---------------------------------------------------------------------------
# Detection thread: YAMNet built-in gate + typical-sound example matching
# ---------------------------------------------------------------------------

class DetectThread(threading.Thread):
    def __init__(self, engine: MonitorEngine, name: str):
        super().__init__(name=name, daemon=True)
        self.engine = engine

    def _process(self, model: vs_core.YamnetModel, gate: vs_core.LaughterGate,
                 matcher: vs_core.ExampleMatcher, bg: vs_core.BackgroundStats,
                 pending_bg: deque, window: np.ndarray, now_ms: float) -> None:
        engine = self.engine
        cfg_builtin, strength_db, ex_threshold = engine.get_config()
        bank = engine.get_example_bank()

        rms = float(np.sqrt(np.mean(window * window)))

        builtin_active = False
        builtin_score = 0.0
        builtin_label = ""
        example_res = {"active": False, "score": 0.0, "file": "", "hit": False, "ready": False}

        if rms < vs_core.MIN_RMS:
            if cfg_builtin:
                aux_zero = {"scores": {"Music": 0.0, "Speech": 0.0}, "topScore": 0.0, "topClass": ""}
                g = gate.update(0.0, now_ms, aux_zero)
                builtin_active = bool(g["active"])
            else:
                gate.reset()
            if bank.total_windows:
                example_res = matcher.update(None, now_ms, bank, bg, ex_threshold)
        else:
            scores, emb = model.infer(window)
            if cfg_builtin:
                b_score, b_label, top_score, top_class, aux_scores = vs_core.score_from_row(
                    scores, engine.labels, engine.label_to_idx, engine.calibration
                )
                g = gate.update(b_score, now_ms, {
                    "scores": aux_scores,
                    "topScore": top_score,
                    "topClass": top_class,
                })
                builtin_active = bool(g["active"])
                builtin_score = float(b_score)
                builtin_label = b_label
            else:
                gate.reset()

            if bank.total_windows:
                example_res = matcher.update(emb, now_ms, bank, bg, ex_threshold)
                if builtin_active or example_res["active"] or example_res["hit"]:
                    # Do not let a candidate event pollute the normal-audio
                    # background model (including the frames just before the
                    # first hit, which were only buffered, never committed).
                    pending_bg.clear()
                else:
                    pending_bg.append(emb)
                    if len(pending_bg) > 4:   # 1.2 s delayed commit
                        bg.add(pending_bg.popleft())
            else:
                matcher.reset()
                pending_bg.clear()
                # keep a small background statistic warm in case examples are added later
                if not builtin_active and bg.count < bg.min_count:
                    bg.add(emb)

        any_examples = bank.total_windows > 0
        if any_examples:
            ex_state = "ready" if bg.ready else "warmup"
        else:
            ex_state = "none"

        example_active = bool(example_res["active"])
        active = builtin_active or example_active
        example_file = str(example_res["file"] or "") if example_active else ""
        source = vs_i18n.source_text(builtin=builtin_active, example=example_active,
                                     example_file=example_file)
        sig_parts = []
        if builtin_active:
            sig_parts.append("builtin")
        if example_active:
            sig_parts.append("example:" + example_file)
        source_signature = "|".join(sig_parts)

        if active:
            if source_signature != engine._last_logged_source:
                engine._last_logged_source = source_signature
                engine.log_key("log.suppressing", source=source)
            attenuation = strength_db
        else:
            if engine._last_logged_source:
                engine._last_logged_source = ""
                bal_enabled = engine.get_playback_config()["balance_enabled"]
                engine.log_key("log.suppression_ended_balance" if bal_enabled
                               else "log.suppression_ended_normal")
            attenuation = 0.0

        engine.state.update(
            builtin_score=builtin_score,
            builtin_label=builtin_label,
            builtin_active=builtin_active,
            example_score=float(example_res["score"]),
            example_file=str(example_res["file"]),
            example_active=example_active,
            example_state=ex_state,
            bg_count=bg.count,
            bg_need=bg.min_count,
            active=active,
            active_source=source,
            attenuation_db=attenuation,
        )
        engine._set_desired(active, strength_db if active else 0.0)

    def run(self) -> None:
        engine = self.engine
        stop = engine._stop_event
        try:
            model = vs_core.YamnetModel(engine.model_bytes)
            gate = vs_core.LaughterGate(engine.calibration)
            matcher = vs_core.ExampleMatcher(hold_ms=1500, window_ms=800, min_hits=2)
            bg = vs_core.BackgroundStats(maxlen=90, min_count=15)
            pending_bg: deque = deque()

            ring = np.zeros(vs_core.WIN, dtype=np.float32)
            filled = 0
            hop_acc = 0

            while not stop.is_set():
                try:
                    chunk = engine._audio_q.get(timeout=0.15)
                except queue.Empty:
                    continue
                if chunk is None or chunk.size == 0:
                    continue
                if chunk.size >= vs_core.WIN:
                    ring[:] = chunk[-vs_core.WIN:]
                    filled = vs_core.WIN
                else:
                    ring[:-chunk.size] = ring[chunk.size:]
                    ring[-chunk.size:] = chunk
                    filled = min(vs_core.WIN, filled + int(chunk.size))
                hop_acc += int(chunk.size)
                while hop_acc >= vs_core.HOP and filled >= vs_core.WIN and not stop.is_set():
                    hop_acc -= vs_core.HOP
                    window = ring.copy()
                    now_ms = time.monotonic() * 1000.0
                    self._process(model, gate, matcher, bg, pending_bg, window, now_ms)
        except Exception as exc:
            if not stop.is_set():
                engine.fail(vs_i18n.t("err.detect_failed", exc=exc))
        finally:
            engine._set_desired(False, 0.0)


# ---------------------------------------------------------------------------
# Control thread: volume balance + ducking + manual mute on endpoint volume
# ---------------------------------------------------------------------------

class DuckThread(threading.Thread):
    def __init__(self, engine: MonitorEngine, name: str):
        super().__init__(name=name, daemon=True)
        self.engine = engine

    def run(self) -> None:
        engine = self.engine
        stop = engine._stop_event
        vol = None
        base = 0.0
        owning = False
        last_set: float | None = None
        last_write_t = 0.0
        applied = 1.0
        proc = vs_core.BalanceProcessor()
        try:
            import comtypes  # noqa: F401
            try:
                comtypes.CoInitialize()
            except Exception:
                pass
            from pycaw.pycaw import AudioUtilities
            vol = AudioUtilities.GetSpeakers().EndpointVolume
            current = float(vol.GetMasterVolumeLevelScalar())
            base = current
            engine.state.update(master_volume=current, base_volume=base)

            while not stop.is_set():
                cfg = engine.get_playback_config()
                active, duck_db = engine._get_desired()
                duck_factor = (10.0 ** (-max(30.0, min(90.0, float(duck_db))) / 20.0)
                               if active else 1.0)
                bal_enabled = bool(cfg["balance_enabled"])
                manual_mute = bool(cfg["manual_mute"])
                proc.configure(enabled=bal_enabled, ceiling_db=cfg["ceiling_db"],
                               boost_db=cfg["boost_db"])

                # Advance the loudness-balance envelope with 10 ms level blocks.
                for lv in engine._drain_levels():
                    proc.step(lv, LEVEL_BLOCK_S, enabled=bal_enabled)
                bal = proc.info()
                bal_gain = float(bal["gain_linear"]) if bal_enabled else 1.0
                desired_mult = 0.0 if manual_mute else (bal_gain * duck_factor)

                if manual_mute:
                    mode = "mute"
                elif active:
                    mode = "duck"
                elif bal_enabled:
                    mode = "balance"
                else:
                    mode = "normal"

                current = float(vol.GetMasterVolumeLevelScalar())
                if not owning:
                    base = current
                    owning = True
                    last_set = current
                    applied = 1.0
                    engine.state.update(base_volume=base)
                elif (last_set is not None and desired_mult >= 0.2
                      and (time.monotonic() - last_write_t) > 0.15):
                    # Treat as an external user volume change only when we did not just
                    # write the endpoint ourselves and the difference exceeds relative
                    # dB-step quantization noise (absolute 0.015 misfires on low volumes).
                    tol = max(0.015, last_set * 0.25)
                    if abs(current - last_set) > tol:
                        if applied > 0.25:
                            base = max(0.0, min(1.0, current / applied))
                        else:
                            base = max(0.0, min(1.0, current))
                        engine.state.update(base_volume=base)

                target = max(0.0, min(1.0, base * desired_mult))
                if abs(current - target) <= max(target * 0.015, 1e-7):
                    new_level = target
                else:
                    blend = 0.65 if manual_mute else 0.38
                    new_level = target + (current - target) * (1.0 - blend)
                if abs(new_level - current) > 1e-7:
                    vol.SetMasterVolumeLevelScalar(max(0.0, min(1.0, new_level)), None)
                    last_write_t = time.monotonic()
                    current = float(vol.GetMasterVolumeLevelScalar())
                last_set = current
                applied = (current / base) if base > 1e-5 else 0.0
                if target <= 1e-7 and current <= 1e-5:
                    applied = 0.0
                engine.state.update(
                    master_volume=current,
                    base_volume=base,
                    balance_gain_linear=bal_gain,
                    balance_reduction_db=float(bal["reduction_db"]) if bal_enabled else 0.0,
                    applied_gain=applied,
                    duck_gain=(0.0 if manual_mute else duck_factor),
                    mode=mode,
                    manual_mute=manual_mute,
                )
                stop.wait(0.03)
        except Exception as exc:
            if not stop.is_set():
                engine.fail(vs_i18n.t("err.volume_control", exc=exc))
        finally:
            if owning and vol is not None:
                try:
                    vol.SetMasterVolumeLevelScalar(max(0.0, min(1.0, base)), None)
                    time.sleep(0.05)
                    engine.state.update(
                        master_volume=float(vol.GetMasterVolumeLevelScalar()),
                        base_volume=base,
                        applied_gain=1.0,
                        duck_gain=1.0,
                        balance_gain_linear=1.0,
                        balance_reduction_db=0.0,
                        mode="off",
                        manual_mute=False,
                    )
                except Exception:
                    pass
            try:
                import comtypes
                comtypes.CoUninitialize()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Typical-sound recording (up to 6-second loopback excerpt -> 典例/*.wav)
# ---------------------------------------------------------------------------

def record_system_excerpt(seconds: float, out_path: Path,
                          progress_cb: Callable[[float], None] | None = None,
                          cancel_event: threading.Event | None = None,
                          finish_event: threading.Event | None = None) -> dict:
    """Record the default playback device's loopback audio into a PCM16 WAV.

    Recording stops automatically after ``seconds``. Setting ``finish_event``
    ends it early and keeps the already-captured part (truncated save);
    setting ``cancel_event`` aborts and discards the recording.
    """
    seconds = max(0.5, min(30.0, float(seconds)))
    target_path = Path(out_path)
    part_path = target_path.with_name(target_path.name + ".part")
    need_uninit = False
    try:
        need_uninit = _prepare_soundcard_thread()
        import soundcard as sc
        speaker = sc.default_speaker()
        if speaker is None:
            return {"ok": False, "error": vs_i18n.t("rec.err.no_playback_device")}
        mic = sc.get_microphone(id=str(speaker.id), include_loopback=True)
        if mic is None:
            return {"ok": False, "error": vs_i18n.t("rec.err.no_loopback")}
        device = str(speaker.name)

        last_error: Exception | None = None
        frames: list[np.ndarray] = []
        sr_used = CAPTURE_SR
        target_frames = 0
        total = 0
        for cap_sr in (CAPTURE_SR, 44100):
            if cancel_event is not None and cancel_event.is_set():
                return {"ok": False, "error": vs_i18n.t("rec.err.canceled"), "canceled": True}
            frames = []
            total = 0
            target_frames = int(round(cap_sr * seconds))
            try:
                with mic.recorder(samplerate=cap_sr, channels=2, blocksize=CAPTURE_BLOCK) as rec:
                    while total < target_frames:
                        if cancel_event is not None and cancel_event.is_set():
                            return {"ok": False, "error": vs_i18n.t("rec.err.canceled"), "canceled": True}
                        if finish_event is not None and finish_event.is_set():
                            break
                        want = min(CAPTURE_BLOCK, target_frames - total)
                        data = rec.record(numframes=want)
                        if data is None or len(data) == 0:
                            continue
                        arr = np.asarray(data, dtype=np.float32)
                        if arr.ndim == 1:
                            arr = arr[:, None]
                        if arr.shape[0] > want:
                            arr = arr[:want]
                        frames.append(arr.copy())
                        total += arr.shape[0]
                        if progress_cb is not None:
                            progress_cb(min(1.0, total / float(target_frames)))
                sr_used = cap_sr
                break
            except Exception as exc:
                last_error = exc
                if cancel_event is not None and cancel_event.is_set():
                    return {"ok": False, "error": vs_i18n.t("rec.err.canceled"), "canceled": True}
                time.sleep(0.05)
                continue
        else:
            return {"ok": False, "error": vs_i18n.t("rec.err.capture_failed", error=last_error)}

        finish_requested = bool(finish_event is not None and finish_event.is_set())
        if not frames:
            if finish_requested:
                return {"ok": False, "error": vs_i18n.t("rec.err.too_short"), "truncated": True}
            return {"ok": False, "error": vs_i18n.t("rec.err.no_audio")}
        audio = np.concatenate(frames, axis=0)[:target_frames]
        duration = audio.shape[0] / float(sr_used)
        truncated = duration < float(seconds) - 0.05
        if duration < 0.5:
            return {"ok": False, "error": vs_i18n.t("rec.err.too_short"),
                    "truncated": True, "seconds": round(duration, 2)}
        rms = float(np.sqrt(np.mean(audio * audio)))
        rms_db = 20.0 * math.log10(max(rms, 1e-6))
        if rms < vs_core.MIN_RMS * 0.7:
            return {"ok": False, "error": vs_i18n.t("rec.err.silent")}

        vs_core.write_wav_pcm16(part_path, audio, sr_used)
        os.replace(part_path, target_path)
        return {
            "ok": True,
            "path": str(target_path),
            "seconds": round(duration, 2),
            "requested_seconds": round(float(seconds), 2),
            "truncated": bool(truncated),
            "sample_rate": int(sr_used),
            "rms_db": round(rms_db, 1),
            "device": device,
            "channels": int(audio.shape[1]),
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        try:
            if part_path.exists():
                part_path.unlink()
        except OSError:
            pass
        if need_uninit:
            try:
                ctypes.windll.ole32.CoUninitialize()
            except Exception:
                pass