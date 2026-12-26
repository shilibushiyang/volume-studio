"""Frozen-exe / source self-test: verifies model, example learning and gate."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

import numpy as np
import soundfile as sf

import vs_core
import vs_paths


def run_selftest(out_path: str | None = None) -> int:
    report: dict = {"ok": False, "version": vs_paths.APP_VERSION, "checks": {}}
    try:
        res = vs_paths.resource_dir()
        for name in ("yamnet.tflite", "laughter-calibration.json", "yamnet_class_map.csv"):
            report["checks"][f"asset_{name}"] = (res / name).exists()

        labels = vs_core.load_labels(res / "yamnet_class_map.csv")
        cal = vs_core.load_calibration(res / "laughter-calibration.json")
        report["checks"]["labels_count"] = len(labels)
        report["checks"]["asset_yamnet.tflite"] = (res / "yamnet.tflite").exists()
        model_bytes = (res / "yamnet.tflite").read_bytes()
        model = vs_core.YamnetModel(model_bytes)

        sr = vs_core.SR
        t = np.arange(vs_core.WIN, dtype=np.float32) / sr
        window = (0.25 * np.sin(2 * np.pi * 440.0 * t)
                  + 0.10 * np.sin(2 * np.pi * 880.0 * t)
                  + 0.03 * np.random.default_rng(1).standard_normal(vs_core.WIN)).astype(np.float32)
        scores, emb = model.infer(window)
        report["checks"]["model_ready"] = bool(model.ready)
        report["checks"]["scores_shape"] = list(scores.shape)
        report["checks"]["emb_shape"] = list(emb.shape)
        report["checks"]["finite"] = bool(np.isfinite(scores).all() and np.isfinite(emb).all())

        # Gate quick check: two hits inside the confirmation window should open.
        gate = vs_core.LaughterGate(cal)
        aux_clean = {"scores": {"Music": 0.0, "Speech": 0.02}, "topScore": 0.5, "topClass": "Laughter"}
        g1 = gate.update(0.5, 1000.0, aux_clean)
        g2 = gate.update(0.5, 1300.0, aux_clean)
        report["checks"]["gate_confirms"] = bool(g2["active"])
        report["checks"]["gate_hold_ms"] = round(g2["holdRemainingMs"], 1)

        # Example learning from a temporary folder containing a synthetic clip.
        tmp = Path(tempfile.mkdtemp(prefix="vs_selftest_"))
        try:
            tt = np.arange(int(sr * 2.2), dtype=np.float32) / sr
            tone = (0.30 * np.sin(2 * np.pi * 330.0 * tt)
                    * (0.6 + 0.4 * np.sin(2 * np.pi * 3.0 * tt))).astype(np.float32)
            sf.write(str(tmp / "测试典例.wav"), tone, sr)
            bank = vs_core.build_example_bank(tmp, model_bytes, max_windows_per_file=16)
            report["checks"]["example_files"] = bank.count
            report["checks"]["example_windows"] = int(bank.total_windows)
            report["checks"]["example_errors"] = bank.errors

            bg = vs_core.BackgroundStats(maxlen=30, min_count=15)
            rng = np.random.default_rng(2)
            for _ in range(15):
                bg.add(rng.standard_normal(vs_core.EMB_DIM).astype(np.float32) * 0.1)
            matcher = vs_core.ExampleMatcher()
            sample_emb = bank.refs[0] if bank.refs is not None else np.zeros(vs_core.EMB_DIM, dtype=np.float32)
            res_m = matcher.update(sample_emb, 5000.0, bank, bg, 0.72)
            report["checks"]["matcher_ready"] = bool(res_m["ready"])
            report["checks"]["matcher_self_score"] = round(float(res_m["score"]), 3)

            # Volume balance policy (same makeup -> compressor curve as the extension).
            bp = vs_core.BalanceProcessor(enabled=True, ceiling_db=-16, boost_db=6)
            quiet = {}
            for _ in range(40):
                quiet = bp.step(-40.0, 0.01)
            bp.reset()
            loud = {}
            for _ in range(80):
                loud = bp.step(-10.0, 0.01)
            bp.reset()
            silence = {}
            for _ in range(20):
                silence = bp.step(-90.0, 0.01)
            report["checks"]["balance_quiet_gain"] = round(float(quiet.get("gain_linear", 0.0)), 3)
            report["checks"]["balance_loud_reduction_db"] = round(float(loud.get("reduction_db", 0.0)), 2)
            report["checks"]["balance_loud_gain"] = round(float(loud.get("gain_linear", 0.0)), 3)
            report["checks"]["balance_silence_gain"] = round(float(silence.get("gain_linear", 0.0)), 3)

            # Typical-sound file import + PCM16 WAV writer.
            dst = tmp / "learn_dst"
            ignored = tmp / "ignore.txt"
            ignored.write_text("x", encoding="utf-8")
            first = vs_core.import_learning_files(dst, [tmp / "测试典例.wav", tmp / "missing.wav", ignored])
            second = vs_core.import_learning_files(dst, [tmp / "测试典例.wav"])
            report["checks"]["import_copied"] = list(first.get("copied", []))
            report["checks"]["import_skipped_duplicate"] = list(second.get("skipped", []))
            wav_out = tmp / "writer_test.wav"
            stereo = np.stack([tone, tone * 0.5], axis=1)
            vs_core.write_wav_pcm16(wav_out, stereo, sr)
            info = sf.info(str(wav_out))
            report["checks"]["wav_writer_ok"] = (info.frames == len(tone) and info.channels == 2 and info.samplerate == sr)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

        # Audio backends: import each in its own thread. soundcard and
        # comtypes/pycaw initialize COM with different apartment models and
        # must not be imported on the same thread.
        def import_in_thread(module_name: str) -> tuple[bool, str]:
            box: dict = {}

            def worker() -> None:
                try:
                    __import__(module_name)
                    box["ok"] = True
                except Exception as exc:  # pragma: no cover - diagnostic
                    box["error"] = f"{type(exc).__name__}: {exc}"

            thread = threading.Thread(target=worker, daemon=True)
            thread.start()
            thread.join(8.0)
            return bool(box.get("ok")), str(box.get("error", "导入超时"))

        backend_errors = []
        for mod in ("pycaw.pycaw", "comtypes", "soundcard"):
            ok_import, err = import_in_thread(mod)
            if not ok_import:
                backend_errors.append(f"{mod}: {err}")
        if backend_errors:
            report["checks"]["audio_backends"] = "导入失败：" + "；".join(backend_errors)
        else:
            report["checks"]["audio_backends"] = True

        folder = vs_paths.ensure_examples_dir()
        report["checks"]["examples_dir_ready"] = bool(folder.exists() and (folder / "说明.txt").exists())
        report["examples_dir"] = str(folder)
        report["settings_file"] = str(vs_paths.settings_file())
        report["frozen"] = vs_paths.is_frozen()

        checks = report["checks"]
        ok = (
            checks.get("model_ready") and checks.get("finite")
            and checks.get("scores_shape") == [521]
            and checks.get("emb_shape") == [1024]
            and checks.get("labels_count") == 521
            and checks.get("gate_confirms") is True
            and checks.get("example_files") == 1
            and checks.get("example_windows", 0) >= 1
            and checks.get("matcher_ready") is True
            and checks.get("matcher_self_score", 0.0) >= 0.9
            and 1.85 <= checks.get("balance_quiet_gain", 0.0) <= 2.15
            and checks.get("balance_loud_reduction_db", 0.0) >= 9.0
            and 0.4 <= checks.get("balance_loud_gain", 0.0) <= 0.75
            and abs(checks.get("balance_silence_gain", 0.0) - 1.0) <= 0.01
            and checks.get("import_copied") == ["测试典例.wav"]
            and checks.get("import_skipped_duplicate") == ["测试典例.wav"]
            and checks.get("wav_writer_ok") is True
            and checks.get("audio_backends") is True
            and checks.get("examples_dir_ready") is True
        )
        report["ok"] = bool(ok)
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()

    report_text = json.dumps(report, ensure_ascii=False, indent=2)
    target = Path(out_path) if out_path else (vs_paths.app_dir() / "desktop-selftest.json")
    try:
        target.write_text(report_text, encoding="utf-8")
    except Exception:
        pass
    try:
        if sys.stdout is not None:
            print(report_text)
    except Exception:
        pass
    return 0 if report.get("ok") else 1


def run_engine_test(out_path: str | None = None) -> int:
    """Live smoke test: WASAPI loopback capture + endpoint volume round trip."""
    report: dict = {"ok": False, "version": vs_paths.APP_VERSION, "checks": {}}
    checks = report["checks"]
    vol = None
    v0 = None
    eng = None
    try:
        import comtypes
        try:
            comtypes.CoInitialize()
        except Exception:
            pass
        from pycaw.pycaw import AudioUtilities
        vol = AudioUtilities.GetSpeakers().EndpointVolume
        v0 = float(vol.GetMasterVolumeLevelScalar())
        checks["volume_before"] = round(v0, 4)
        test_level = max(0.005, min(0.5, v0 * 0.5)) if v0 > 0 else 0.0
        try:
            vol.SetMasterVolumeLevelScalar(test_level, None)
            v_set = float(vol.GetMasterVolumeLevelScalar())
            checks["pycaw_set_level"] = round(v_set, 4)
            checks["pycaw_set_ok"] = abs(v_set - test_level) <= 0.06
        finally:
            vol.SetMasterVolumeLevelScalar(v0, None)
            time.sleep(0.15)
            checks["pycaw_roundtrip_ok"] = abs(float(vol.GetMasterVolumeLevelScalar()) - v0) <= 0.01

        import vs_audio
        state = vs_audio.EngineState()
        eng = vs_audio.MonitorEngine(state)
        started = bool(eng.start())
        checks["started"] = started
        max_db = -120.0
        if started:
            deadline = time.time() + 3.0
            while time.time() < deadline:
                snap = state.snapshot()
                max_db = max(max_db, float(snap["level_db"]))
                if snap["error"]:
                    break
                time.sleep(0.1)
        snap = state.snapshot()
        checks["running"] = bool(snap["running"])
        checks["error"] = snap["error"]
        checks["device"] = snap["device_name"]
        checks["max_level_db"] = round(max_db, 1)
        checks["builtin_score"] = round(float(snap["builtin_score"]), 3)
        log_entries = state_logs(eng)
        eng.stop()
        eng = None
        time.sleep(0.35)
        after = float(vol.GetMasterVolumeLevelScalar())
        checks["volume_after"] = round(after, 4)
        checks["master_restored"] = abs(after - v0) <= 0.01
        checks["logs"] = [f"{t} {m}" for t, m in log_entries]
        report["ok"] = bool(
            started
            and not checks.get("error")
            and checks.get("device")
            and checks.get("pycaw_set_ok")
            and checks.get("pycaw_roundtrip_ok")
            and checks.get("master_restored")
        )
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()
    finally:
        if eng is not None:
            try:
                eng.stop()
            except Exception:
                pass
        if vol is not None and v0 is not None:
            try:
                time.sleep(0.2)
                if abs(float(vol.GetMasterVolumeLevelScalar()) - v0) > 0.01:
                    vol.SetMasterVolumeLevelScalar(v0, None)
            except Exception:
                pass

    report_text = json.dumps(report, ensure_ascii=False, indent=2)
    target = Path(out_path) if out_path else (vs_paths.app_dir() / "desktop-engine-test.json")
    try:
        target.write_text(report_text, encoding="utf-8")
    except Exception:
        pass
    try:
        if sys.stdout is not None:
            print(report_text)
    except Exception:
        pass
    return 0 if report.get("ok") else 1


def state_logs(engine) -> list[tuple[str, str]]:
    if engine is None:
        return []
    try:
        return engine.log_tail(10)
    except Exception:
        return []


if __name__ == "__main__":
    raise SystemExit(run_selftest())