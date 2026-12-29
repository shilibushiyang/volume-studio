# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the volume-studio Windows desktop edition (onedir, fast start)."""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all

project = Path(SPECPATH).resolve()
assets = project / "assets"

datas = [(str(assets), "assets")]
binaries = []
hiddenimports = [
    "soundcard",
    "soundfile",
    "comtypes",
    "comtypes.client",
    "comtypes.stream",
    "pycaw",
    "pycaw.pycaw",
    "ai_edge_litert",
    "ai_edge_litert.interpreter",
    "numpy",
    "tkinter",
    "_tkinter",
]

for package in ("ai_edge_litert", "soundcard", "soundfile", "pycaw", "comtypes"):
    try:
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    except Exception as exc:  # pragma: no cover
        print(f"[spec] collect_all({package}) skipped: {exc}")
        continue
    # Avoid duplicate/irrelevant docs & tests to keep the bundle lean.
    def keep(path: str) -> bool:
        low = path.replace("\\", "/").lower()
        return not (low.endswith((".pyc", ".pyo")) or "/tests/" in low or "/__pyinstaller/" in low)

    datas += [(src, dst) for src, dst in pkg_datas if keep(src)]
    binaries += [(src, dst) for src, dst in pkg_binaries if keep(src)]
    hiddenimports += [h for h in pkg_hidden if "test" not in h.lower()]

# libsndfile lives next to soundfile.py in the _soundfile_data directory.
try:
    import soundfile as _sf  # noqa: F401
    sf_dir = Path(_sf.__file__).resolve().parent / "_soundfile_data"
    if sf_dir.exists():
        datas.append((str(sf_dir), "_soundfile_data"))
except Exception as exc:  # pragma: no cover
    print(f"[spec] soundfile data skipped: {exc}")

a = Analysis(
    [str(project / "main.py")],
    pathex=[str(project)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["PIL", "matplotlib", "pytest", "pandas", "scipy"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="音量平衡和私人音效控制-桌面版",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(assets / "app.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="volume-studio-desktop-v0.2.7",
)
