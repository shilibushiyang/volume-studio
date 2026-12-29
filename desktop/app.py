"""Tkinter UI for the volume-studio Windows desktop edition."""

from __future__ import annotations

import ctypes
import json
import math
import os
import queue
import shutil
import tempfile
import threading
import time
import warnings
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox

import vs_i18n
import vs_paths

warnings.filterwarnings("ignore")

FONT = "Microsoft YaHei UI"
BG = "#F3F6F7"
CARD = "#FFFFFF"
BORDER = "#DDE5E7"
TEXT = "#16262B"
MUTED = "#64757C"
TEAL = "#0E8C84"
TEAL_DARK = "#0B6E68"
TEAL_SOFT = "#E6F4F2"
RED = "#C0392B"
RED_SOFT = "#FDECEC"
ORANGE = "#D35400"
AMBER = "#B7791F"
TRACK = "#DCE6E8"

LEARN_SECONDS = 6.0

DEFAULT_SETTINGS = {
    "balance_enabled": True,
    "ceiling_db": -16,
    "boost_db": 6,
    "builtin_enabled": True,
    "strength_db": 70,
    "example_threshold": 0.72,
    "auto_watch": True,
    "language": "",
}


def snap_step(value, lo: float, hi: float, step: float, fallback: float) -> float:
    try:
        n = float(value)
        if not math.isfinite(n):
            n = float(fallback)
    except (TypeError, ValueError):
        n = float(fallback)
    n = max(float(lo), min(float(hi), n))
    return min(float(hi), max(float(lo), round((n - lo) / step) * step + lo))


def enable_dpi_awareness() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


class ExampleWatcher:
    """Watches the 典例 folder and rebuilds the example bank off the UI thread."""

    def __init__(self, app: "VolumeStudioApp"):
        self.app = app
        self.engine = app.engine
        self.folder = paths_examples_folder()
        self.building = False
        self.pending = False
        self.last_errors: list[str] = []
        self.last_sig: tuple = ()
        self.ui_queue: queue.Queue = queue.Queue()

    def start(self) -> None:
        import vs_core
        self.folder = vs_paths.ensure_examples_dir()
        self.last_sig = vs_core.folder_signature(self.folder)
        if self.last_sig:
            self.trigger()
        else:
            self.engine.state.update(example_state="none", example_count=0, example_windows=0)

    def tick(self) -> None:
        import vs_core
        if not self.app.auto_var.get() or self.building:
            return
        sig = vs_core.folder_signature(self.folder)
        if sig != self.last_sig:
            self.trigger()

    def trigger(self, force: bool = False) -> None:
        import vs_core
        if self.building:
            self.pending = True
            return
        self.folder = vs_paths.ensure_examples_dir()
        sig = vs_core.folder_signature(self.folder)
        self.building = True
        self.pending = False
        self.engine.state.update(example_state="building")

        def work() -> None:
            try:
                bank = vs_core.build_example_bank(self.folder, self.engine.model_bytes)
            except Exception as exc:  # pragma: no cover - defensive
                bank = vs_core.ExampleBank(signature=sig, errors=[str(exc)])
            self.ui_queue.put((sig, bank))

        threading.Thread(target=work, name="examples-build", daemon=True).start()

    def poll(self) -> bool:
        import vs_core
        changed = False
        while True:
            try:
                sig, bank = self.ui_queue.get_nowait()
            except queue.Empty:
                break
            changed = True
            self.building = False
            now_sig = vs_core.folder_signature(self.folder)
            if now_sig != sig:
                self.pending = True
            else:
                self.last_sig = sig
                self.last_errors = list(bank.errors)
                self.engine.set_example_bank(bank)
        if self.pending and not self.building:
            self.pending = False
            self.trigger()
        return changed


class _StubState:
    """Lightweight placeholder state shown while the real audio engine loads."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.running = False
        self.device_name = ""
        self.error = ""
        self.level_rms = 0.0
        self.level_db = -120.0
        self.builtin_score = 0.0
        self.builtin_label = ""
        self.builtin_active = False
        self.example_score = 0.0
        self.example_file = ""
        self.example_active = False
        self.example_state = "none"
        self.example_count = 0
        self.example_windows = 0
        self.bg_count = 0
        self.bg_need = 15
        self.active = False
        self.active_source = ""
        self.attenuation_db = 0.0
        self.balance_enabled = True
        self.ceiling_db = -16.0
        self.boost_db = 6.0
        self.manual_mute = False
        self.mode = "off"
        self.balance_gain_linear = 1.0
        self.balance_reduction_db = 0.0
        self.duck_gain = 1.0
        self.applied_gain = 1.0
        self.master_volume = None
        self.base_volume = None
        self.learning_state = "idle"
        self.learning_progress = 0.0
        self.learning_seconds = LEARN_SECONDS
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
            keys = [k for k in self.__dict__.keys() if not k.startswith("_") and k not in ("last_event_key", "last_event_kwargs", "last_event_stamp")]
            data = {k: getattr(self, k) for k in keys}
            data["last_event"] = last_event
            return data

    def update(self, **kwargs) -> None:
        with self._lock:
            for k, v in kwargs.items():
                if k != "_lock" and hasattr(self, k):
                    setattr(self, k, v)


class _DeferredEngine:
    """No-op stand-in for MonitorEngine until the background bootstrap finishes."""

    def __init__(self) -> None:
        self.state = _StubState()
        self.model_bytes = b""
        self._config: dict = {}

    def set_config(self, **kw) -> None:
        self._config.update(kw)
        if "balance_enabled" in kw:
            self.state.update(balance_enabled=bool(kw["balance_enabled"]))

    def log_key(self, key: str, **kw) -> None:
        self.state.update(
            last_event_key=key,
            last_event_kwargs=kw,
            last_event_stamp=time.strftime("%H:%M:%S"),
        )

    def start(self) -> bool:
        return False

    def stop(self) -> None:
        return None

    def set_example_bank(self, bank) -> None:
        return None


def _bind_hover(btn: tk.Button, normal_bg: str, hover_bg: str) -> tk.Button:
    def on_enter(_event=None):
        if str(btn.cget("state")) != "disabled":
            btn.configure(bg=hover_bg)

    def on_leave(_event=None):
        btn.configure(bg=normal_bg)

    btn.bind("<Enter>", on_enter, add="+")
    btn.bind("<Leave>", on_leave, add="+")
    return btn


def paths_examples_folder() -> Path:
    return vs_paths.ensure_examples_dir()


def fmt_db(value: float) -> str:
    if not math.isfinite(value) or value <= -110.0:
        return "−∞ dB"
    return f"{value:.1f} dB"


class FlatSlider(tk.Canvas):
    """Rounded flat slider with a teal filled track and a round thumb."""

    PAD = 12
    THUMB_R = 8

    def __init__(self, parent, variable, from_: float, to: float, step: float, command):
        super().__init__(parent, height=26, bg=CARD, highlightthickness=0, bd=0,
                         cursor="hand2", takefocus=1)
        self.variable = variable
        self.from_ = float(from_)
        self.to = float(to)
        self.step = float(step)
        self.command = command
        self.value = self._clamp_snap(float(variable.get()))
        try:
            self.variable.set(self.value)
        except Exception:
            pass
        self._dragging = False
        self._track = None
        self._fill = None
        self._thumb = None
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Left>", lambda _e: self._nudge(-1))
        self.bind("<Right>", lambda _e: self._nudge(1))

    def _clamp_snap(self, raw: float) -> float:
        raw = max(self.from_, min(self.to, raw))
        steps = round((raw - self.from_) / self.step) if self.step > 0 else 0
        val = self.from_ + steps * self.step
        val = max(self.from_, min(self.to, val))
        return round(val, 4)

    def _ratio(self) -> float:
        if self.to == self.from_:
            return 0.0
        return max(0.0, min(1.0, (self.value - self.from_) / (self.to - self.from_)))

    def _track_span(self) -> tuple[float, float]:
        w = float(self.winfo_width())
        x0 = float(self.PAD + 4.5)
        x1 = float(max(x0 + 1.0, w - self.PAD - 4.5))
        return x0, x1

    def _draw(self) -> None:
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 4 or h <= 4:
            return
        x0, x1 = self._track_span()
        cy = h / 2.0
        ratio = self._ratio()
        tx = x0 + (x1 - x0) * ratio
        r = float(self.THUMB_R)
        if self._track is None or self._fill is None or self._thumb is None:
            self.delete("all")
            self._track = self.create_line(x0, cy, x1, cy, width=9, capstyle="round", fill=TRACK)
            self._fill = self.create_line(x0, cy, max(x0 + 0.1, tx), cy, width=9, capstyle="round", fill=TEAL)
            self._thumb = self.create_oval(tx - r, cy - r, tx + r, cy + r,
                                           fill="white", outline=TEAL_DARK, width=2.5)
        else:
            self.coords(self._track, x0, cy, x1, cy)
            self.coords(self._fill, x0, cy, max(x0 + 0.1, tx), cy)
            self.coords(self._thumb, tx - r, cy - r, tx + r, cy + r)
        self.itemconfigure(self._fill, state=("normal" if tx > x0 + 0.5 else "hidden"))

    def set_value(self, value: float) -> None:
        self.value = self._clamp_snap(float(value))
        try:
            self.variable.set(self.value)
        except Exception:
            pass
        self._draw()

    def _apply(self, raw: float) -> None:
        value = self._clamp_snap(raw)
        changed = abs(value - self.value) > 1e-9
        self.value = value
        try:
            self.variable.set(self.value)
        except Exception:
            pass
        self._draw()
        if changed and self.command is not None:
            self.command(self.value)

    def _apply_x(self, x: float) -> None:
        x0, x1 = self._track_span()
        ratio = max(0.0, min(1.0, (float(x) - x0) / (x1 - x0)))
        self._apply(self.from_ + ratio * (self.to - self.from_))

    def _on_press(self, event) -> None:
        self._dragging = True
        try:
            self.focus_set()
        except Exception:
            pass
        self._apply_x(event.x)

    def _on_drag(self, event) -> None:
        if self._dragging:
            self._apply_x(event.x)

    def _on_release(self, _event) -> None:
        self._dragging = False

    def _nudge(self, direction: int) -> None:
        self._apply(self.value + direction * self.step)


class VolumeStudioApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.settings = self._load_settings()
        self.lang = self.settings.get("language") or vs_i18n.detect_default_language()
        vs_i18n.set_language(self.lang)
        self._save_job = None
        self._poll_job = None
        self._watch_job = None
        self._busy = False
        self._was_running = False
        self._closing = False
        self._wrap_labels: list[tuple[tk.Label, int]] = []
        self._bar_state: tuple[float, float, str] | None = None
        self._mute_drawn: tuple[bool, bool] | None = None

        self._learning_busy = False
        self._learning_cancel: threading.Event | None = None
        self._learning_finish: threading.Event | None = None
        self._learning_temp: Path | None = None
        self._learning_name = ""
        self._learning_error = ""
        self._learning_name = ""
        self._engine_ready = False
        self._start_when_ready = False
        self._engine_results: queue.Queue = queue.Queue()
        self.learn_results: queue.Queue = queue.Queue()

        # Show the window immediately using pure stdlib; load numpy / YAMNet / audio
        # backends on a background thread so first paint is not blocked by imports.
        self.engine = _DeferredEngine()
        self.state = self.engine.state
        self.watcher: ExampleWatcher | None = None

        self.balance_var = tk.BooleanVar(value=self.settings["balance_enabled"])
        self.ceiling_var = tk.DoubleVar(value=float(self.settings["ceiling_db"]))
        self.boost_var = tk.DoubleVar(value=float(self.settings["boost_db"]))
        self.builtin_var = tk.BooleanVar(value=self.settings["builtin_enabled"])
        self.strength_var = tk.DoubleVar(value=float(self.settings["strength_db"]))
        self.threshold_var = tk.DoubleVar(value=float(self.settings["example_threshold"]))
        self.auto_var = tk.BooleanVar(value=self.settings["auto_watch"])

        self._configure_window()
        self._build_ui()
        self._sync_widgets_from_settings()
        self.root.after(30, self._fit_window_height)

        self.engine.log_key("log.engine_loading")
        threading.Thread(target=self._engine_bootstrap, name="engine-bootstrap", daemon=True).start()

        self._poll_job = self.root.after(60, self._poll)
        self._watch_job = self.root.after(1200, self._watch_tick)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _engine_bootstrap(self) -> None:
        t0 = time.perf_counter()
        try:
            import vs_audio
            st = vs_audio.EngineState()
            eng = vs_audio.MonitorEngine(st)
            self._engine_results.put(("ok", eng, round((time.perf_counter() - t0) * 1000.0, 1), ""))
        except Exception as exc:  # pragma: no cover - defensive
            self._engine_results.put(("err", None, 0.0, str(exc)))

    def _check_engine_bootstrap(self) -> None:
        try:
            kind, eng, ms, err = self._engine_results.get_nowait()
        except queue.Empty:
            return
        if self._closing:
            if kind == "ok":
                try:
                    eng.stop()
                except Exception:
                    pass
            return
        if kind != "ok":
            self._engine_ready = True
            self.engine.log_key("log.engine_load_failed", err=err)
            self._render(self.state.snapshot())
            return
        eng.set_config(
            builtin_enabled=bool(self.builtin_var.get()),
            attenuation_db=int(round(float(self.strength_var.get()))),
            example_threshold=round(float(self.threshold_var.get()), 2),
            balance_enabled=bool(self.balance_var.get()),
            ceiling_db=int(round(float(self.ceiling_var.get()))),
            boost_db=int(round(float(self.boost_var.get()))),
            manual_mute=False,
        )
        self.engine = eng
        self.state = eng.state
        self._engine_ready = True
        self.engine.log_key("log.ready")
        self.watcher = ExampleWatcher(self)
        self.watcher.start()
        self._poll_once()
        if self._start_when_ready:
            self._start_when_ready = False
            self._toggle()

    # ---- settings -------------------------------------------------------
    def _load_settings(self) -> dict:
        data = dict(DEFAULT_SETTINGS)
        path = vs_paths.settings_file()
        try:
            if path.exists():
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for key in ("builtin_enabled", "balance_enabled", "auto_watch"):
                        if isinstance(raw.get(key), bool):
                            data[key] = raw[key]
                    if isinstance(raw.get("strength_db"), (int, float)):
                        data["strength_db"] = int(snap_step(raw["strength_db"], 30, 90, 10, 70))
                    if isinstance(raw.get("ceiling_db"), (int, float)):
                        data["ceiling_db"] = int(snap_step(raw["ceiling_db"], -24, 0, 2, -16))
                    if isinstance(raw.get("boost_db"), (int, float)):
                        data["boost_db"] = int(snap_step(raw["boost_db"], 0, 12, 1, 6))
                    if isinstance(raw.get("example_threshold"), (int, float)):
                        data["example_threshold"] = round(max(0.50, min(0.92, float(raw["example_threshold"]))), 2)
                    if raw.get("language") in ("zh", "en"):
                        data["language"] = raw["language"]
        except Exception:
            pass
        if not data.get("language"):
            data["language"] = vs_i18n.detect_default_language()
        return data

    def _schedule_save(self) -> None:
        if self._closing:
            return
        if self._save_job is not None:
            try:
                self.root.after_cancel(self._save_job)
            except Exception:
                pass
        self._save_job = self.root.after(500, self._save_settings)

    def _save_settings(self) -> None:
        self._save_job = None
        try:
            data = {
                "balance_enabled": bool(self.balance_var.get()),
                "ceiling_db": int(self.ceiling_var.get()),
                "boost_db": int(self.boost_var.get()),
                "builtin_enabled": bool(self.builtin_var.get()),
                "strength_db": int(self.strength_var.get()),
                "example_threshold": round(float(self.threshold_var.get()), 2),
                "auto_watch": bool(self.auto_var.get()),
                "language": self.lang,
            }
            vs_paths.settings_file().write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception:
            pass

    # ---- language -------------------------------------------------------
    def _toggle_language(self) -> None:
        if self._closing:
            return
        self._apply_language("en" if self.lang == "zh" else "zh")

    def _apply_language(self, lang: str) -> None:
        if self._closing:
            return
        self.lang = "en" if lang == "en" else "zh"
        self.settings["language"] = self.lang
        vs_i18n.set_language(self.lang)
        try:
            self.root.title(f"{vs_i18n.t('app.name')} v{vs_paths.APP_VERSION}")
        except Exception:
            pass
        try:
            for child in list(self.content.winfo_children()):
                child.destroy()
        except Exception:
            pass
        self._wrap_labels = []
        self._error_shown = False
        self._bar_state = None
        self._mute_drawn = None
        self._build_ui()
        self._sync_widgets_from_settings()
        try:
            self.root.update_idletasks()
            self._apply_wraps(self.canvas.winfo_width())
            self._render(self.state.snapshot())
            self._on_inner_configure()
            self.root.after(30, self._fit_after_language)
        except Exception:
            pass
        try:
            self.engine.log_key("log.language_switched", language=vs_i18n.t(f"lang.name.{self.lang}"))
        except Exception:
            pass
        self._schedule_save()

    def _fit_after_language(self) -> None:
        if self._closing:
            return
        self._fit_window_height()
        self._on_inner_configure()

    # ---- window / layout ------------------------------------------------
    def _configure_window(self) -> None:
        root = self.root
        root.title(f"{vs_i18n.t('app.name')} v{vs_paths.APP_VERSION}")
        root.configure(bg=BG)
        try:
            dpi_factor = float(root.tk.call("tk", "scaling")) / (96.0 / 72.0)
        except Exception:
            dpi_factor = 1.0
        f = max(1.0, min(2.2, dpi_factor))
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        win_w = min(int(700 * f), max(640, sw - 80))
        win_h = min(int(1200 * f), max(560, sh - 90))
        self._win_w, self._win_h = win_w, win_h
        root.geometry(f"{win_w}x{win_h}")
        root.minsize(min(int(620 * f), win_w), 520)
        try:
            ico = vs_paths.resource_dir() / "app.ico"
            if ico.exists():
                root.iconbitmap(default=str(ico))
        except Exception:
            pass

        outer = tk.Frame(root, bg=BG)
        outer.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(outer, bg=BG, highlightthickness=0, bd=0)
        vbar = tk.Scrollbar(outer, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vbar.set)
        vbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=BG)
        self._inner_window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")

        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        root.bind_all("<MouseWheel>", self._on_mousewheel)

        self.content = tk.Frame(self.inner, bg=BG)
        self.content.pack(fill="x", padx=22, pady=(10, 8))

    def _fit_window_height(self) -> None:
        """Trim the initial window height to the content so no blank area remains."""
        if self._closing:
            return
        try:
            self.root.update_idletasks()
            needed = self.content.winfo_reqheight() + 36
            height = max(560, min(self._win_h, needed))
            if abs(self.root.winfo_height() - height) > 4:
                self.root.geometry(f"{self._win_w}x{height}")
        except Exception:
            pass

    def _on_inner_configure(self, _event=None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _apply_wraps(self, width: int) -> None:
        wrap_main = max(320, int(width) - 96)
        for label, offset in self._wrap_labels:
            try:
                label.configure(wraplength=max(200, wrap_main - offset))
            except Exception:
                pass

    def _on_canvas_configure(self, event) -> None:
        self.canvas.itemconfigure(self._inner_window, width=event.width)
        self._apply_wraps(event.width)
        self._draw_bars(force=True)

    def _on_mousewheel(self, event) -> None:
        try:
            widget = event.widget
            if isinstance(widget, (tk.Scale,)):
                return
            self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        except Exception:
            pass

    def _register_wrap(self, label: tk.Label, offset: int = 0) -> tk.Label:
        self._wrap_labels.append((label, offset))
        label.configure(wraplength=560 - offset)
        return label

    def _card(self, parent: tk.Frame, pady=(0, 7)) -> tk.Frame:
        wrap = tk.Frame(parent, bg=BG)
        wrap.pack(fill="x", pady=pady)
        box = tk.Frame(wrap, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        box.pack(fill="x")
        body = tk.Frame(box, bg=CARD)
        body.pack(fill="x", padx=18, pady=7)
        return body

    def _section_title(self, parent: tk.Frame, text: str, sub: str = "") -> tk.Frame:
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x", pady=(0, 5))
        tk.Label(row, text=text, bg=CARD, fg=TEXT, font=(FONT, 10, "bold")).pack(side="left")
        if sub:
            tk.Label(row, text=sub, bg=CARD, fg=MUTED, font=(FONT, 8)).pack(side="right")
        return row

    def _secondary_button(self, parent: tk.Frame, text: str, command) -> tk.Button:
        return _bind_hover(tk.Button(
            parent, text=text, command=command,
            bg="#EEF4F5", fg=TEXT, activebackground="#DCEAEC", activeforeground=TEXT,
            disabledforeground="#A5B2B6",
            relief="flat", bd=0, highlightthickness=0, padx=10, pady=5,
            font=(FONT, 9), cursor="hand2",
        ), "#EEF4F5", "#DFECEE")

    def _primary_small_button(self, parent: tk.Frame, text: str, command) -> tk.Button:
        return _bind_hover(tk.Button(
            parent, text=text, command=command,
            bg=TEAL_DARK, fg="white", activebackground=TEAL, activeforeground="white",
            disabledforeground="#D5E2E1",
            relief="flat", bd=0, highlightthickness=0, padx=11, pady=5,
            font=(FONT, 9, "bold"), cursor="hand2",
        ), TEAL_DARK, TEAL)

    def _make_scale(self, parent: tk.Frame, var, from_: float, to: float, resolution: float,
                    command) -> FlatSlider:
        return FlatSlider(parent, var, from_, to, resolution, command)

    # ---- UI construction ------------------------------------------------
    def _build_ui(self) -> None:
        content = self.content

        # Header
        header = tk.Frame(content, bg=BG)
        header.pack(fill="x", pady=(0, 8))
        logo = None
        try:
            p = vs_paths.resource_dir() / "icon64.png"
            if p.exists():
                logo = tk.PhotoImage(file=str(p))
                self._logo = logo
        except Exception:
            self._logo = None
        if logo is not None:
            tk.Label(header, image=logo, bg=BG).pack(side="left", padx=(0, 10))
        # Reserve right-side controls first so a long English title never squeezes them.
        self.lang_btn = tk.Button(
            header, text=vs_i18n.t("header.lang_toggle"), command=self._toggle_language,
            bg="#EEF4F5", fg=TEXT, activebackground="#DCEAEC", activeforeground=TEXT,
            relief="flat", bd=0, highlightthickness=0, padx=10, pady=4,
            font=(FONT, 9), cursor="hand2",
        )
        _bind_hover(self.lang_btn, "#EEF4F5", "#DFECEE")
        self.lang_btn.pack(side="right", anchor="n", padx=(8, 0))
        self.pill = tk.Label(header, text=vs_i18n.t("pill.stopped"), bg="#E9EEF0", fg=MUTED,
                             font=(FONT, 9, "bold"), padx=12, pady=5)
        self.pill.pack(side="right", anchor="n", padx=(0, 8))

        title_box = tk.Frame(header, bg=BG)
        title_box.pack(side="left", fill="x", expand=True, padx=(4, 6))
        self._register_wrap(
            tk.Label(title_box, text=vs_i18n.t("app.name"), bg=BG, fg=TEXT,
                     font=(FONT, 13 if self.lang == "en" else 15, "bold"), justify="left", anchor="w"),
            190,
        ).pack(anchor="w")
        self._register_wrap(
            tk.Label(
                title_box, text=vs_i18n.t("header.subtitle"),
                bg=BG, fg=MUTED, font=(FONT, 8), justify="left", anchor="w",
            ),
            240,
        ).pack(anchor="w", pady=(2, 0))

        # Control card
        body = self._card(content)
        self.toggle_btn = tk.Button(
            body, text=vs_i18n.t("btn.start"), command=self._toggle,
            bg=TEAL, fg="white", activebackground=TEAL_DARK, activeforeground="white",
            relief="flat", bd=0, highlightthickness=0, pady=8,
            font=(FONT, 12, "bold"), cursor="hand2",
        )
        self.toggle_btn.pack(fill="x")
        info_row = tk.Frame(body, bg=CARD)
        info_row.pack(fill="x", pady=(5, 0))
        info_row.columnconfigure(0, weight=1)
        self.device_label = self._register_wrap(
            tk.Label(info_row, text=vs_i18n.t("device.none"), bg=CARD, fg=MUTED, font=(FONT, 9), anchor="w")
        )
        self.device_label.grid(row=0, column=0, sticky="w")
        self.master_label = tk.Label(info_row, text=vs_i18n.t("master.none"), bg=CARD, fg=MUTED,
                                     font=(FONT, 9), anchor="e")
        self.master_label.grid(row=0, column=1, sticky="e", padx=(10, 0))
        self._wrap_labels[-1] = (self.device_label, 180)
        self.error_label = self._register_wrap(
            tk.Label(body, text="", bg=CARD, fg=RED, font=(FONT, 9), justify="left", anchor="w")
        )
        self._error_shown = False

        # ---- Status / system mute card ---------------------------------
        body = self._card(content)
        head = tk.Frame(body, bg=CARD)
        head.pack(fill="x", pady=(0, 2))
        tk.Label(head, text=vs_i18n.t("card.mute.title"), bg=CARD, fg=TEXT, font=(FONT, 10, "bold")).pack(side="left")
        self.mute_canvas = tk.Canvas(head, width=46, height=28, bg=CARD, highlightthickness=0, cursor="hand2")
        self.mute_canvas.pack(side="right")
        self.mute_canvas.bind("<Button-1>", self._on_mute_click)
        self.mute_hint = tk.Label(head, text=vs_i18n.t("mute.hint.oneclick"), bg=CARD, fg=MUTED, font=(FONT, 8))
        self.mute_hint.pack(side="right", padx=(0, 4))
        self._draw_mute_icon(muted=False, enabled=False)

        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=(1, 0))
        tk.Label(row, text=vs_i18n.t("label.original"), bg=CARD, fg=MUTED, font=(FONT, 8)).pack(side="left")
        self.input_db_label = tk.Label(row, text="−∞ dB", bg=CARD, fg=TEXT, font=(FONT, 9, "bold"))
        self.input_db_label.pack(side="right")
        self.input_bar = tk.Canvas(body, height=10, bg=CARD, highlightthickness=0, bd=0)
        self.input_bar.pack(fill="x", pady=(2, 5))
        self.input_bar.bind("<Configure>", lambda _e: self._draw_bars(force=True))

        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x")
        tk.Label(row, text=vs_i18n.t("label.processed"), bg=CARD, fg=MUTED, font=(FONT, 8)).pack(side="left")
        self.output_db_label = tk.Label(row, text="−∞ dB", bg=CARD, fg=TEXT, font=(FONT, 9, "bold"))
        self.output_db_label.pack(side="right")
        self.output_bar = tk.Canvas(body, height=10, bg=CARD, highlightthickness=0, bd=0)
        self.output_bar.pack(fill="x", pady=(2, 6))
        self.output_bar.bind("<Configure>", lambda _e: self._draw_bars(force=True))

        stat = tk.Frame(body, bg=CARD)
        stat.pack(fill="x")
        stat.columnconfigure(0, weight=1)
        self.headline = self._register_wrap(
            tk.Label(stat, text=vs_i18n.t("headline.idle"), bg=CARD, fg=TEXT, font=(FONT, 10, "bold"), anchor="w")
        )
        self.headline.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.detect_status_label = self._register_wrap(
            tk.Label(stat, text=vs_i18n.t("detect.idle"), bg=CARD, fg=MUTED, font=(FONT, 8), anchor="w")
        )
        self.detect_status_label.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(2, 0))
        self.gain_label = tk.Label(stat, text=vs_i18n.t("gain.idle"), bg=CARD, fg=TEXT, font=(FONT, 9, "bold"))
        self.gain_label.grid(row=2, column=0, sticky="w", pady=(3, 0))
        self.reduction_label = tk.Label(stat, text=vs_i18n.t("reduction.text", db=0.0), bg=CARD, fg=MUTED, font=(FONT, 8))
        self.reduction_label.grid(row=2, column=1, sticky="e", pady=(3, 0))
        self.event_label = self._register_wrap(
            tk.Label(body, text=vs_i18n.t("event.prefix", text="—"), bg=CARD, fg=MUTED, font=(FONT, 8), anchor="w")
        )
        self.event_label.pack(fill="x", pady=(5, 0))

        # ---- Volume balance card ---------------------------------------
        body = self._card(content)
        self._section_title(body, vs_i18n.t("section.balance.title"), vs_i18n.t("section.balance.sub"))
        self.balance_check = tk.Checkbutton(
            body, text=vs_i18n.t("check.balance"),
            variable=self.balance_var, command=self._on_balance_toggle,
            bg=CARD, fg=TEXT, activebackground=CARD, activeforeground=TEXT,
            selectcolor=CARD, highlightthickness=0, bd=0, font=(FONT, 9), anchor="w",
        )
        self.balance_check.pack(fill="x")
        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=(4, 0))
        tk.Label(row, text=vs_i18n.t("label.ceiling"), bg=CARD, fg=TEXT, font=(FONT, 9)).pack(side="left")
        self.ceiling_value = tk.Label(row, text="−16 dB", bg=CARD, fg=TEAL_DARK, font=(FONT, 10, "bold"))
        self.ceiling_value.pack(side="right")
        self.ceiling_scale = self._make_scale(body, self.ceiling_var, -24, 0, 2, self._on_ceiling_change)
        self.ceiling_scale.pack(fill="x")
        cap = tk.Frame(body, bg=CARD)
        cap.pack(fill="x")
        tk.Label(cap, text="−24 dB", bg=CARD, fg=MUTED, font=(FONT, 8)).pack(side="left")
        tk.Label(cap, text=vs_i18n.t("cap.db0"), bg=CARD, fg=MUTED, font=(FONT, 8)).pack(side="right")

        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=(4, 0))
        tk.Label(row, text=vs_i18n.t("label.boost"), bg=CARD, fg=TEXT, font=(FONT, 9)).pack(side="left")
        self.boost_value = tk.Label(row, text="+6 dB", bg=CARD, fg=TEAL_DARK, font=(FONT, 10, "bold"))
        self.boost_value.pack(side="right")
        self.boost_scale = self._make_scale(body, self.boost_var, 0, 12, 1, self._on_boost_change)
        self.boost_scale.pack(fill="x")
        cap = tk.Frame(body, bg=CARD)
        cap.pack(fill="x")
        tk.Label(cap, text=vs_i18n.t("cap.db0"), bg=CARD, fg=MUTED, font=(FONT, 8)).pack(side="left")
        tk.Label(cap, text=vs_i18n.t("cap.boost_max"), bg=CARD, fg=MUTED, font=(FONT, 8)).pack(side="right")
        self._register_wrap(
            tk.Label(
                body,
                text=vs_i18n.t("balance.tip"),
                bg=CARD, fg=MUTED, font=(FONT, 8), justify="left", anchor="w",
            )
        ).pack(fill="x", pady=(4, 0))

        # ---- Built-in laugh detection card ------------------------------
        body = self._card(content)
        self._section_title(body, vs_i18n.t("section.laugh.title"), vs_i18n.t("section.laugh.sub"))
        self.builtin_check = tk.Checkbutton(
            body, text=vs_i18n.t("check.laugh"),
            variable=self.builtin_var, command=self._on_builtin_toggle,
            bg=CARD, fg=TEXT, activebackground=CARD, activeforeground=TEXT,
            selectcolor=CARD, highlightthickness=0, bd=0, font=(FONT, 9), anchor="w",
        )
        self.builtin_check.pack(fill="x")
        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=(4, 0))
        tk.Label(row, text=vs_i18n.t("label.strength"), bg=CARD, fg=TEXT, font=(FONT, 9)).pack(side="left")
        self.strength_value = tk.Label(row, text="−70 dB", bg=CARD, fg=TEAL_DARK, font=(FONT, 10, "bold"))
        self.strength_value.pack(side="right")
        self.strength_scale = self._make_scale(body, self.strength_var, 30, 90, 10, self._on_strength_change)
        self.strength_scale.pack(fill="x")
        cap = tk.Frame(body, bg=CARD)
        cap.pack(fill="x")
        tk.Label(cap, text=vs_i18n.t("cap.strength_light"), bg=CARD, fg=MUTED, font=(FONT, 8)).pack(side="left")
        tk.Label(cap, text=vs_i18n.t("cap.strength_heavy"), bg=CARD, fg=MUTED, font=(FONT, 8)).pack(side="right")
        self.builtin_score_label = self._register_wrap(
            tk.Label(body, text=vs_i18n.t("builtin.idle"), bg=CARD, fg=MUTED, font=(FONT, 9), anchor="w")
        )
        self.builtin_score_label.pack(fill="x", pady=(4, 0))

        # ---- Typical-sound learning card --------------------------------
        body = self._card(content)
        self._section_title(body, vs_i18n.t("section.examples.title"), vs_i18n.t("section.examples.sub"))
        self._register_wrap(
            tk.Label(
                body,
                text=vs_i18n.t("examples.desc"),
                bg=CARD, fg=TEXT, font=(FONT, 9), justify="left", anchor="w",
            )
        ).pack(fill="x")
        self.path_label = tk.Label(
            body, text=vs_i18n.t("examples.folder", path=vs_paths.examples_dir()), bg=TEAL_SOFT, fg=TEAL_DARK,
            font=(FONT, 9), padx=10, pady=5, anchor="w", justify="left",
        )
        self.path_label.pack(fill="x", pady=(5, 5))
        self._register_wrap(self.path_label, 24)

        btn_row = tk.Frame(body, bg=CARD)
        btn_row.pack(fill="x")
        self.record_btn = self._primary_small_button(btn_row, vs_i18n.t("btn.record"), self._on_record_button)
        self.record_btn.pack(side="left")
        self.open_btn = self._secondary_button(btn_row, vs_i18n.t("btn.open_examples"), self._open_examples_folder)
        self.open_btn.pack(side="left", padx=(8, 0))
        self.import_btn = self._secondary_button(btn_row, vs_i18n.t("btn.import"), self._import_sound_files)
        self.import_btn.pack(side="left", padx=(8, 0))
        self.relearn_btn = self._secondary_button(btn_row, vs_i18n.t("btn.relearn"), self._relearn_examples)
        self.relearn_btn.pack(side="left", padx=(8, 0))

        self.auto_check = tk.Checkbutton(
            body, text=vs_i18n.t("check.auto_watch"),
            variable=self.auto_var, command=self._on_auto_toggle,
            bg=CARD, fg=TEXT, activebackground=CARD, activeforeground=TEXT,
            selectcolor=CARD, highlightthickness=0, bd=0, font=(FONT, 9), anchor="w",
        )
        self.auto_check.pack(fill="x", pady=(6, 0))
        self.examples_status = self._register_wrap(
            tk.Label(body, text=vs_i18n.t("examples.none"), bg=CARD, fg=MUTED,
                     font=(FONT, 9), anchor="w", justify="left")
        )
        self.examples_status.pack(fill="x", pady=(2, 0))
        self.example_score_label = self._register_wrap(
            tk.Label(body, text=vs_i18n.t("example_match.none"), bg=CARD, fg=MUTED,
                     font=(FONT, 9), anchor="w", justify="left")
        )
        self.example_score_label.pack(fill="x", pady=(2, 0))

        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=(6, 0))
        tk.Label(row, text=vs_i18n.t("label.threshold"), bg=CARD, fg=TEXT, font=(FONT, 9)).pack(side="left")
        self.threshold_value = tk.Label(row, text="0.72", bg=CARD, fg=TEAL_DARK, font=(FONT, 10, "bold"))
        self.threshold_value.pack(side="right")
        self.threshold_scale = self._make_scale(body, self.threshold_var, 0.50, 0.92, 0.01, self._on_threshold_change)
        self.threshold_scale.pack(fill="x")
        cap = tk.Frame(body, bg=CARD)
        cap.pack(fill="x")
        tk.Label(cap, text=vs_i18n.t("cap.threshold_sensitive"), bg=CARD, fg=MUTED, font=(FONT, 8)).pack(side="left")
        tk.Label(cap, text=vs_i18n.t("cap.threshold_strict"), bg=CARD, fg=MUTED, font=(FONT, 8)).pack(side="right")

        # Footer
        self._register_wrap(
            tk.Label(
                content, text=vs_i18n.t("footer.notice", version=vs_paths.APP_VERSION),
                bg=BG, fg=MUTED, font=(FONT, 9), anchor="center", justify="center",
            )
        ).pack(fill="x", pady=(4, 1))
        self._register_wrap(
            tk.Label(
                content, text=vs_i18n.t("footer.note"),
                bg=BG, fg=MUTED, font=(FONT, 8), anchor="center", justify="center",
            )
        ).pack(fill="x", pady=(0, 2))

    # ---- widget sync ----------------------------------------------------
    def _sync_widgets_from_settings(self) -> None:
        self.ceiling_value.configure(text=f"−{abs(int(self.ceiling_var.get()))} dB" if self.ceiling_var.get() < 0 else "0 dB")
        boost = int(self.boost_var.get())
        self.boost_value.configure(text="0 dB" if boost == 0 else f"+{boost} dB")
        self.strength_value.configure(text=f"−{int(self.strength_var.get())} dB")
        self.threshold_value.configure(text=f"{float(self.threshold_var.get()):.2f}")

    def _on_balance_toggle(self) -> None:
        enabled = bool(self.balance_var.get())
        self.engine.set_config(balance_enabled=enabled)
        self.engine.log_key("log.balance_on" if enabled else "log.balance_off")
        self._schedule_save()

    def _on_ceiling_change(self, _value=None) -> None:
        value = int(snap_step(self.ceiling_var.get(), -24, 0, 2, -16))
        self.ceiling_value.configure(text=f"−{abs(value)} dB" if value < 0 else "0 dB")
        self.engine.set_config(ceiling_db=value)
        self._schedule_save()

    def _on_boost_change(self, _value=None) -> None:
        value = int(snap_step(self.boost_var.get(), 0, 12, 1, 6))
        self.boost_value.configure(text="0 dB" if value == 0 else f"+{value} dB")
        self.engine.set_config(boost_db=value)
        self._schedule_save()

    def _on_builtin_toggle(self) -> None:
        enabled = bool(self.builtin_var.get())
        self.engine.set_config(builtin_enabled=enabled)
        self._schedule_save()

    def _on_strength_change(self, _value=None) -> None:
        value = int(snap_step(self.strength_var.get(), 30, 90, 10, 70))
        self.strength_value.configure(text=f"−{value} dB")
        self.engine.set_config(attenuation_db=value)
        self._schedule_save()

    def _on_threshold_change(self, _value=None) -> None:
        value = round(float(self.threshold_var.get()), 2)
        self.threshold_value.configure(text=f"{value:.2f}")
        self.engine.set_config(example_threshold=value)
        self._schedule_save()

    def _on_auto_toggle(self) -> None:
        self._schedule_save()
        if self.auto_var.get() and self.watcher is not None:
            self.watcher.tick()

    def _on_mute_click(self, _event=None) -> None:
        snap = self.state.snapshot()
        if not snap["running"]:
            self.engine.log_key("log.mute_need_start")
            return
        muted = not bool(snap["manual_mute"])
        self.engine.set_config(manual_mute=muted)
        if muted:
            self.engine.log_key("log.muted")
        else:
            self.engine.log_key("log.unmuted_balance" if snap["balance_enabled"] else "log.unmuted_normal")

    def _open_examples_folder(self) -> None:
        try:
            folder = vs_paths.ensure_examples_dir()
            os.startfile(str(folder))  # type: ignore[attr-defined]
        except Exception as exc:
            self.engine.log_key("log.open_examples_failed", err=exc)

    def _relearn_examples(self) -> None:
        self._learning_error = ""
        if self.watcher is not None:
            self.watcher.trigger(force=True)
        else:
            self.engine.log_key("log.engine_loading")

    # ---- typical-sound learning ----------------------------------------
    @staticmethod
    def _unique_example_name(folder: Path, stamp: str) -> str:
        name = f"典例_{stamp}.wav"
        n = 2
        while (folder / name).exists():
            name = f"典例_{stamp}_{n}.wav"
            n += 1
        return name

    def _claim_example_path(self, folder: Path) -> Path:
        name = self._learning_name or f"典例_{time.strftime('%Y%m%d_%H%M%S')}.wav"
        dest = folder / name
        if not dest.exists():
            return dest
        stem, suffix = dest.stem, dest.suffix
        n = 2
        while True:
            cand = folder / f"{stem}_{n}{suffix}"
            if not cand.exists():
                return cand
            n += 1

    def _on_record_button(self) -> None:
        if not self._learning_busy:
            self._start_learning_record()
            return
        finish = self._learning_finish
        if (finish is not None and not finish.is_set()
                and self.state.snapshot().get("learning_state") == "recording"):
            finish.set()
            self.state.update(learning_state="finishing")
            self.engine.log_key("log.truncating")
            self._update_learning_controls("finishing")
            self.examples_status.configure(text=vs_i18n.t("examples.status.truncating"), fg=AMBER)

    def _start_learning_record(self) -> None:
        if self._learning_busy:
            return
        if not self._engine_ready:
            self.engine.log_key("log.engine_loading")
            return
        import vs_audio
        folder = vs_paths.ensure_examples_dir()
        stamp = time.strftime("%Y%m%d_%H%M%S")
        name = self._unique_example_name(folder, stamp)
        fd, temp_name = tempfile.mkstemp(prefix="volume-studio-rec-", suffix=".wav")
        os.close(fd)
        temp_path = Path(temp_name)
        self._learning_name = name
        self._learning_temp = temp_path
        self._learning_busy = True
        self._learning_error = ""
        self._learning_cancel = threading.Event()
        self._learning_finish = threading.Event()
        self.state.update(learning_state="recording", learning_progress=0.0,
                          learning_seconds=LEARN_SECONDS, learning_name=name)
        self.engine.log_key("log.record_start")
        self._update_learning_controls("recording")

        cancel = self._learning_cancel
        finish = self._learning_finish

        def work() -> None:
            try:
                res = vs_audio.record_system_excerpt(
                    LEARN_SECONDS, temp_path,
                    progress_cb=lambda f: self.state.update(learning_progress=float(f)),
                    cancel_event=cancel,
                    finish_event=finish,
                )
            except Exception as exc:  # pragma: no cover - defensive
                res = {"ok": False, "error": str(exc)}
            self.learn_results.put(res)

        threading.Thread(target=work, name="typical-sound-record", daemon=True).start()

    def _on_record_done(self, res: dict) -> None:
        temp_path = self._learning_temp
        self._learning_temp = None
        self._learning_finish = None
        self._learning_cancel = None
        if self._closing:
            self._learning_busy = False
            self.state.update(learning_state="idle", learning_progress=0.0)
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass
            return
        if not res.get("ok"):
            self._learning_busy = False
            self.state.update(learning_state="idle", learning_progress=0.0)
            if temp_path is not None:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass
            if res.get("canceled"):
                self.engine.log_key("log.record_canceled")
            else:
                err = str(res.get("error", vs_i18n.t("err.unknown")))
                self._learning_error = err
                self.engine.log_key("log.record_failed", err=err)
            self._update_learning_controls("idle")
            return

        path = Path(str(res.get("path") or (temp_path or "")))
        seconds = float(res.get("seconds", 0.0))
        truncated = bool(res.get("truncated"))
        rms_db = float(res.get("rms_db", 0.0))

        self.state.update(learning_state="prompt", learning_progress=1.0)
        self._update_learning_controls("prompt")
        try:
            self.examples_status.configure(text=vs_i18n.t("examples.status.prompt"), fg=AMBER)
            self.root.update_idletasks()
        except Exception:
            pass

        msg_key = "dialog.record_truncated" if truncated else "dialog.record_full"
        msg = vs_i18n.t(msg_key, seconds=seconds)
        save_it = self._ask_save_confirmation(vs_i18n.t("dialog.save_title"), msg)

        self._learning_busy = False
        self.state.update(learning_state="idle", learning_progress=0.0)
        if save_it:
            try:
                folder = vs_paths.ensure_examples_dir()
                dest = self._claim_example_path(folder)
                if not path.exists():
                    raise FileNotFoundError(vs_i18n.t("err.temp_missing"))
                shutil.move(str(path), str(dest))
            except Exception as exc:
                self._learning_error = vs_i18n.t("err.record_save_failed", err=exc)
                self.engine.log_key("log.save_failed", err=exc)
                try:
                    messagebox.showerror(vs_i18n.t("dialog.save_failed_title"),
                                         vs_i18n.t("dialog.save_failed_body", err=exc), parent=self.root)
                except Exception:
                    pass
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
            else:
                self._learning_error = ""
                self.engine.log_key(
                    "log.saved_example", name=dest.name, seconds=seconds, rms_db=rms_db
                )
                self.watcher.trigger()
        else:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            self.engine.log_key("log.discarded", seconds=seconds)
        self._update_learning_controls("idle")

    def _ask_save_confirmation(self, title: str, message: str) -> bool:
        """In-app modal confirmation so the buttons follow the selected UI language."""
        result = {"value": False}
        try:
            dlg = tk.Toplevel(self.root)
        except Exception:
            return False
        dlg.title(title)
        dlg.configure(bg=CARD)
        try:
            dlg.transient(self.root)
            dlg.resizable(False, False)
        except Exception:
            pass
        body = tk.Frame(dlg, bg=CARD)
        body.pack(fill="both", expand=True, padx=22, pady=16)
        tk.Label(
            body, text=message, bg=CARD, fg=TEXT, font=(FONT, 10),
            justify="left", anchor="w", wraplength=430,
        ).pack(fill="x")
        btns = tk.Frame(body, bg=CARD)
        btns.pack(fill="x", pady=(16, 0))

        def choose(value: bool) -> None:
            result["value"] = bool(value)
            try:
                dlg.grab_release()
            except Exception:
                pass
            try:
                dlg.destroy()
            except Exception:
                pass

        yes_btn = self._primary_small_button(btns, vs_i18n.t("dialog.yes"), lambda: choose(True))
        yes_btn.pack(side="right")
        no_btn = self._secondary_button(btns, vs_i18n.t("dialog.no"), lambda: choose(False))
        no_btn.pack(side="right", padx=(0, 8))
        dlg.protocol("WM_DELETE_WINDOW", lambda: choose(False))
        dlg.bind("<Escape>", lambda _e: choose(False))
        dlg.bind("<Return>", lambda _e: choose(True))
        try:
            dlg.update_idletasks()
            rw, rh = dlg.winfo_reqwidth(), dlg.winfo_reqheight()
            x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - rw) // 2)
            y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - rh) // 3)
            dlg.geometry(f"+{x}+{y}")
        except Exception:
            pass
        try:
            dlg.grab_set()
            dlg.lift()
            dlg.focus_force()
            yes_btn.focus_set()
        except Exception:
            pass
        try:
            self.root.wait_window(dlg)
        except Exception:
            pass
        return bool(result["value"])

    def _import_sound_files(self) -> None:
        if self._learning_busy:
            return
        try:
            selected = filedialog.askopenfilenames(
                parent=self.root,
                title=vs_i18n.t("dialog.import_title"),
                filetypes=[
                    (vs_i18n.t("filter.audio"), "*.wav *.mp3 *.flac *.ogg *.oga *.m4a *.aac"),
                    (vs_i18n.t("filter.all"), "*.*"),
                ],
            )
        except Exception as exc:
            self.engine.log_key("log.import_dialog_failed", err=exc)
            return
        if not selected:
            return
        if not self._engine_ready:
            self.engine.log_key("log.engine_loading")
            return
        import vs_core
        folder = vs_paths.ensure_examples_dir()
        res = vs_core.import_learning_files(folder, [Path(p) for p in selected])
        copied = res.get("copied", [])
        skipped = res.get("skipped", [])
        errors = res.get("errors", [])
        if copied:
            self._learning_error = ""
            self.engine.log_key("log.imported", count=len(copied))
            if self.watcher is not None:
                self.watcher.trigger()
        if skipped:
            self.engine.log_key("log.import_skipped", count=len(skipped))
        if errors:
            self._learning_error = str(errors[0])
            self.engine.log_key("log.import_errors", err=errors[0])

    def _update_learning_controls(self, mode: str = "idle") -> None:
        if mode == "recording":
            self.record_btn.configure(state="normal", text=vs_i18n.t("btn.record"))
            self.import_btn.configure(state="disabled")
        elif mode == "finishing":
            self.record_btn.configure(state="disabled", text=vs_i18n.t("record.truncating_btn"))
            self.import_btn.configure(state="disabled")
        elif mode == "prompt":
            self.record_btn.configure(state="disabled", text=vs_i18n.t("record.prompt_btn"))
            self.import_btn.configure(state="disabled")
        else:
            self.record_btn.configure(state="normal", text=vs_i18n.t("btn.record"))
            self.import_btn.configure(state="normal")

    # ---- meter / bars ---------------------------------------------------
    @staticmethod
    def _ratio_for_db(db: float) -> float:
        if not math.isfinite(db) or db <= -60.0:
            return 0.0
        if db >= 0.0:
            return 1.0
        return (db + 60.0) / 60.0

    def _draw_bars(self, force: bool = False) -> None:
        if self._bar_state is None:
            self._bar_state = (0.0, 0.0, TEAL)
        in_ratio, out_ratio, color = self._bar_state
        for canvas, ratio in ((self.input_bar, in_ratio), (self.output_bar, out_ratio)):
            try:
                w = canvas.winfo_width()
                h = canvas.winfo_height()
            except Exception:
                continue
            if w <= 2:
                continue
            key = ("bar", id(canvas), w, h, round(ratio, 4), color)
            if not force and getattr(canvas, "_bar_key", None) == key:
                continue
            canvas._bar_key = key  # type: ignore[attr-defined]
            canvas.delete("all")
            canvas.create_rectangle(0, 1, w, h - 1, fill=TRACK, outline="")
            fill_w = max(0, min(w, int(round(w * max(0.0, min(1.0, ratio))))))
            if fill_w > 0:
                canvas.create_rectangle(0, 1, fill_w, h - 1, fill=color, outline="")

    def _set_bar_state(self, in_ratio: float, out_ratio: float, color: str) -> None:
        self._bar_state = (in_ratio, out_ratio, color)
        self._draw_bars()

    def _draw_mute_icon(self, muted: bool, enabled: bool) -> None:
        state = (bool(muted), bool(enabled))
        if self._mute_drawn == state:
            return
        self._mute_drawn = state
        c = self.mute_canvas
        c.delete("all")
        color = RED if (muted and enabled) else (TEAL_DARK if enabled else "#9AA9AE")
        # speaker body + cone
        c.create_polygon(7, 11, 12, 11, 19, 5, 19, 23, 12, 17, 7, 17,
                         fill="", outline=color, width=2)
        # sound waves
        c.create_arc(18, 8, 29, 20, start=-55, extent=110, style="arc", outline=color, width=2)
        c.create_arc(18, 4, 35, 24, start=-50, extent=100, style="arc", outline=color, width=2)
        if muted and enabled:
            c.create_line(5, 5, 33, 25, fill=RED, width=3)
        c.configure(cursor="hand2" if enabled else "arrow")

    # ---- actions --------------------------------------------------------
    def _toggle(self) -> None:
        if self._busy:
            return
        if not self._engine_ready:
            self._start_when_ready = True
            self.engine.log_key("log.engine_loading")
            return
        snap = self.state.snapshot()
        if snap["running"]:
            self._busy = True
            self.toggle_btn.configure(text=vs_i18n.t("btn.stopping"), state="disabled")
            self.root.update_idletasks()
            try:
                self.engine.stop()
            finally:
                self._busy = False
                self._was_running = False
                self.root.after(20, self._poll_once)
        else:
            self._busy = True
            try:
                ok = self.engine.start()
                if not ok:
                    self.engine.log_key("log.start_failed")
                self._was_running = bool(ok)
            finally:
                self._busy = False
            self.root.after(20, self._poll_once)

    def _watch_tick(self) -> None:
        if self._closing:
            return
        try:
            if self.watcher is not None:
                self.watcher.tick()
        except Exception:
            pass
        self._watch_job = self.root.after(1200, self._watch_tick)

    def _poll(self) -> None:
        if self._closing:
            return
        self._poll_once()
        self._poll_job = self.root.after(80, self._poll)

    def _poll_once(self) -> None:
        if self._closing:
            return
        self._check_engine_bootstrap()
        try:
            while True:
                res = self.learn_results.get_nowait()
                self._on_record_done(res)
        except queue.Empty:
            pass
        except Exception:
            pass
        try:
            if self.watcher is not None:
                self.watcher.poll()
        except Exception:
            pass
        snap = self.state.snapshot()

        if self._was_running and not snap["running"]:
            # A worker stopped because of an error; join threads and restore volume.
            self._was_running = False
            try:
                self.engine.stop()
            except Exception:
                pass
            snap = self.state.snapshot()
        self._was_running = bool(snap["running"])

        self._render(snap)

    def _render(self, snap: dict) -> None:
        running = bool(snap["running"])
        active = bool(snap["active"])
        mode = str(snap.get("mode") or "off")
        balance_enabled = bool(snap.get("balance_enabled", self.balance_var.get()))
        manual_mute = bool(snap.get("manual_mute", False))
        building = bool(getattr(self, "watcher", None) and self.watcher.building)
        learning_state = str(snap.get("learning_state") or "idle")
        recording = (learning_state == "recording")
        finishing = (learning_state == "finishing")
        prompting = (learning_state == "prompt")

        # Button
        if not self._busy:
            if running:
                self.toggle_btn.configure(text=vs_i18n.t("btn.stop"), state="normal", bg="#20343A",
                                          activebackground="#2B464D")
            else:
                self.toggle_btn.configure(text=vs_i18n.t("btn.start"), state="normal", bg=TEAL,
                                          activebackground=TEAL_DARK)

        # Pill
        if snap["error"] and not running:
            self.pill.configure(text=vs_i18n.t("pill.error"), bg=RED_SOFT, fg=RED)
        elif running and manual_mute:
            self.pill.configure(text=vs_i18n.t("pill.muted"), bg="#E9EEF0", fg=TEXT)
        elif running and active:
            self.pill.configure(text=vs_i18n.t("pill.suppressing"), bg=RED_SOFT, fg=RED)
        elif running and balance_enabled:
            self.pill.configure(text=vs_i18n.t("pill.balancing"), bg=TEAL_SOFT, fg=TEAL_DARK)
        elif running:
            self.pill.configure(text=vs_i18n.t("pill.listening"), bg=TEAL_SOFT, fg=TEAL_DARK)
        else:
            self.pill.configure(text=vs_i18n.t("pill.stopped"), bg="#E9EEF0", fg=MUTED)

        # Error / device / master volume
        err_text = f"⚠ {snap['error']}" if snap["error"] else ""
        if err_text:
            self.error_label.configure(text=err_text)
            if not self._error_shown:
                self.error_label.pack(fill="x", pady=(5, 0))
                self._error_shown = True
        else:
            if self._error_shown:
                self.error_label.pack_forget()
                self._error_shown = False
        if snap["device_name"]:
            self.device_label.configure(text=vs_i18n.t("device.label", name=snap["device_name"]))
        else:
            self.device_label.configure(text=vs_i18n.t("device.none"))

        mv = snap.get("master_volume")
        bv = snap.get("base_volume")
        if mv is None:
            self.master_label.configure(text=vs_i18n.t("master.none"))
        elif running and bv is not None and abs(float(mv) - float(bv)) > 0.004:
            self.master_label.configure(
                text=vs_i18n.t("master.base", pct=float(mv) * 100, base=float(bv) * 100)
            )
        else:
            self.master_label.configure(text=vs_i18n.t("master.plain", pct=float(mv) * 100))

        # Headline / mode
        if running:
            warm = (snap["example_state"] == "warmup" and snap["example_count"] > 0 and not active)
            if manual_mute:
                self.headline.configure(text=vs_i18n.t("headline.muted"), fg=TEXT)
            elif active:
                source = vs_i18n.source_text(
                    builtin=bool(snap.get("builtin_active")),
                    example=bool(snap.get("example_active")),
                    example_file=str(snap.get("example_file") or "") if snap.get("example_active") else "",
                ) or str(snap.get("active_source") or "") or vs_i18n.t("source.target")
                self.headline.configure(text=vs_i18n.t("headline.suppressing", source=source), fg=RED)
            elif warm:
                self.headline.configure(text=vs_i18n.t("headline.warmup"), fg=TEXT)
            elif mode == "balance":
                self.headline.configure(text=vs_i18n.t("headline.balancing"), fg=TEXT)
            else:
                self.headline.configure(text=vs_i18n.t("headline.listening"), fg=TEXT)
        elif snap["error"]:
            self.headline.configure(text=vs_i18n.t("headline.interrupted"), fg=RED)
        else:
            self.headline.configure(text=vs_i18n.t("headline.idle"), fg=TEXT)

        # Original / processed level + bars
        in_db = float(snap["level_db"]) if running else -120.0
        in_rms = float(snap["level_rms"]) if running else 0.0
        gain = float(snap.get("applied_gain", 1.0)) if running else 1.0
        if running and not manual_mute and gain > 1e-6 and in_rms > 1e-5:
            out_db = max(-120.0, in_db + 20.0 * math.log10(max(gain, 1e-6)))
        else:
            out_db = -120.0
        if running and in_rms > 1e-5:
            self.input_db_label.configure(text=fmt_db(in_db))
        else:
            self.input_db_label.configure(text="−∞ dB")
        if running and out_db > -115.0:
            self.output_db_label.configure(text=fmt_db(out_db))
        else:
            self.output_db_label.configure(text="−∞ dB")
        bar_color = ORANGE if (active or manual_mute) else TEAL
        self._set_bar_state(
            self._ratio_for_db(in_db) if running else 0.0,
            self._ratio_for_db(out_db) if running else 0.0,
            bar_color,
        )

        # Gain / reduction
        if not running:
            self.gain_label.configure(text=vs_i18n.t("gain.idle"))
        elif manual_mute:
            self.gain_label.configure(text=vs_i18n.t("gain.muted"))
        elif gain <= 1e-6:
            self.gain_label.configure(text=vs_i18n.t("gain.tiny"))
        elif gain < 0.01:
            self.gain_label.configure(text=vs_i18n.t("gain.small", gain=gain))
        else:
            self.gain_label.configure(text=vs_i18n.t("gain.normal", gain=gain))
        reduction = float(snap.get("balance_reduction_db", 0.0)) if (running and balance_enabled) else 0.0
        self.reduction_label.configure(text=vs_i18n.t("reduction.text", db=max(0.0, reduction)))

        # Detection status line
        if not running:
            self.detect_status_label.configure(text=vs_i18n.t("detect.idle"))
        else:
            bscore = float(snap["builtin_score"]) if self.builtin_var.get() else 0.0
            escore = float(snap["example_score"]) if (snap["example_count"] > 0 and snap["example_state"] == "ready") else 0.0
            recent = max(bscore, escore)
            extra = f" · {snap['builtin_label']}" if (self.builtin_var.get() and snap["builtin_label"]) else ""
            phase = vs_i18n.t("phase.triggered") if active else vs_i18n.t("phase.listening")
            self.detect_status_label.configure(
                text=vs_i18n.t("detect.status", phase=phase, score=recent, extra=extra)
            )

        # Built-in score
        if not self.builtin_var.get():
            self.builtin_score_label.configure(text=vs_i18n.t("builtin.off"), fg=MUTED)
        elif running:
            label = snap["builtin_label"]
            extra = vs_i18n.t("builtin.extra", label=label) if label else ""
            self.builtin_score_label.configure(
                text=vs_i18n.t("builtin.score", score=float(snap["builtin_score"]), extra=extra),
                fg=RED if snap["builtin_active"] else MUTED,
            )
        else:
            self.builtin_score_label.configure(text=vs_i18n.t("builtin.idle"), fg=MUTED)

        # Example match score
        if snap["example_count"] == 0:
            self.example_score_label.configure(text=vs_i18n.t("example_match.none"), fg=MUTED)
        elif running:
            if snap["example_state"] == "warmup":
                remain = max(0, snap["bg_need"] - snap["bg_count"])
                self.example_score_label.configure(
                    text=vs_i18n.t("example_match.warmup", count=snap["bg_count"],
                                   need=snap["bg_need"], remain=remain * 0.3),
                    fg=MUTED,
                )
            else:
                extra = vs_i18n.t("match.extra", file=snap["example_file"]) if snap["example_file"] else ""
                self.example_score_label.configure(
                    text=vs_i18n.t("example_match.score", score=float(snap["example_score"]), extra=extra),
                    fg=RED if snap["example_active"] else MUTED,
                )
        else:
            self.example_score_label.configure(
                text=vs_i18n.t("example_match.learned_idle", count=snap["example_count"]), fg=MUTED
            )

        # Learning status / buttons
        if recording:
            seconds = float(snap.get("learning_seconds", LEARN_SECONDS))
            progress = float(snap.get("learning_progress", 0.0))
            remain = max(0.0, seconds * (1.0 - min(1.0, max(0.0, progress))))
            self._update_learning_controls("recording")
            self.record_btn.configure(text=vs_i18n.t("record.button_countdown", remain=remain))
            self.examples_status.configure(
                text=vs_i18n.t("record.status", seconds=seconds, remain=remain),
                fg=AMBER,
            )
        elif finishing:
            self._update_learning_controls("finishing")
            self.examples_status.configure(text=vs_i18n.t("examples.status.truncating"), fg=AMBER)
        elif prompting:
            self._update_learning_controls("prompt")
            self.examples_status.configure(text=vs_i18n.t("examples.status.prompt"), fg=AMBER)
        elif building:
            self._update_learning_controls("idle")
            self.examples_status.configure(text=vs_i18n.t("examples.status.building"), fg=AMBER)
        elif self._learning_error:
            self._update_learning_controls("idle")
            self.examples_status.configure(
                text=vs_i18n.t("examples.status.failed", err=self._learning_error), fg=RED
            )
        else:
            self._update_learning_controls("idle")
            errors = getattr(getattr(self, "watcher", None), "last_errors", []) or []
            if errors and snap["example_count"] == 0:
                first = errors[0]
                more = vs_i18n.t("examples.status.more_failed", n=len(errors) - 1) if len(errors) > 1 else ""
                self.examples_status.configure(
                    text=vs_i18n.t("examples.status.errors_zero", first=first, more=more), fg=RED
                )
            elif snap["example_count"] > 0:
                text = vs_i18n.t("examples.status.learned", count=snap["example_count"],
                                 windows=snap["example_windows"])
                if errors:
                    text += vs_i18n.t("examples.status.partial")
                self.examples_status.configure(text=text, fg=TEAL_DARK)
            else:
                self.examples_status.configure(text=vs_i18n.t("examples.none"), fg=MUTED)

        # Mute icon
        self._draw_mute_icon(muted=manual_mute, enabled=running)
        if not running:
            self.mute_hint.configure(text=vs_i18n.t("mute.hint.after_start"))
        elif manual_mute:
            self.mute_hint.configure(text=vs_i18n.t("mute.hint.muted"))
        else:
            self.mute_hint.configure(text=vs_i18n.t("mute.hint.oneclick"))

        self.event_label.configure(
            text=vs_i18n.t("event.prefix", text=snap["last_event"] or "—")
        )

    def _on_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        try:
            if self._learning_finish is not None:
                self._learning_finish.set()
            if self._learning_cancel is not None:
                self._learning_cancel.set()
        except Exception:
            pass
        temp_path = self._learning_temp
        self._learning_temp = None
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
        for job in (self._poll_job, self._watch_job, self._save_job):
            if job is not None:
                try:
                    self.root.after_cancel(job)
                except Exception:
                    pass
        self._save_job = None
        self._save_settings()
        try:
            self.root.update_idletasks()
        except Exception:
            pass
        try:
            self.engine.stop()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass


def run_app() -> None:
    enable_dpi_awareness()
    vs_paths.ensure_examples_dir()
    root = tk.Tk()
    VolumeStudioApp(root)
    root.mainloop()


if __name__ == "__main__":
    run_app()