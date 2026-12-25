"""
core/extras.py — the large parts of ROSE that are added only when someone wants them.

The core install is small. Each part here is a file in requirements/ and can be added from
Settings, or with `python setup.py --add voice`. setup.py reads this file before any package
is installed, so it uses the standard library only.
"""
from __future__ import annotations

import importlib
import os
import subprocess
import sys
import threading
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_installing = threading.Lock()


@dataclass(frozen=True)
class Extra:
    title: str
    about: str
    megabytes: int             # download on Windows, models included
    modules: tuple[str, ...]   # the first one shows whether the part is there


EXTRAS = {
    "voice": Extra("Voice", "Talk to ROSE, dictate, record meetings and use a wake phrase. Speech is recognised on this computer.",
                   230, ("faster_whisper", "ctranslate2", "onnxruntime", "av")),
    "speech": Extra("Natural voice", "ROSE answers in a natural voice in English, Hindi and Hinglish, made on this computer. Without it, Windows' own voice is used.",
                    125, ("kokoro_onnx", "phonemizer", "espeakng_loader")),
    "browser": Extra("Browser control", "ROSE fills in pages, clicks and tests the 3D pages it makes. It uses the Edge or Chrome you already have.",
                     43, ("playwright",)),
    "camera": Extra("Camera", "ROSE can look at something you hold up.", 48, ("cv2",)),
    "desktop": Extra("Desktop window", "A separate ROSE window with live meters. Without it, ROSE opens in a browser window.", 85, ("PyQt6",)),
}


def have(name: str) -> bool:
    return find_spec(EXTRAS[name].modules[0]) is not None


def missing(name: str) -> str:
    e = EXTRAS[name]
    return f"{e.title} isn't added yet ({e.megabytes} MB). Add it in Settings under Extra parts, then start ROSE again."


def explain(error: BaseException) -> str:
    """The error in words. A missing package names the part to add."""
    if isinstance(error, ImportError) and error.name:
        for name, extra in EXTRAS.items():
            if error.name.split(".")[0] in extra.modules:
                return missing(name)
    return str(error)


def installed_browser() -> Path | None:
    """Edge or Chrome on Windows. Edge comes with Windows."""
    for base in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        for app in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
            path = Path(os.environ.get(base) or "-") / app
            if path.is_file():
                return path
    return None


def pip_install(python: Path | str, requirements: Path) -> None:
    """Install a requirements file, with uv when it is there because it is several times faster."""
    pip = [str(python), "-m", "pip", "install", "--disable-pip-version-check", "-r", str(requirements)]
    uv = [str(python), "-m", "uv", "pip", "install", "--python", str(python), "-r", str(requirements)]
    if subprocess.run(uv, cwd=ROOT, capture_output=True).returncode:
        # Opened from its icon ROSE has no console, and pip stops when it has nowhere to print
        out = None if sys.__stdout__ else subprocess.DEVNULL
        done = subprocess.run(pip, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.PIPE, text=True, errors="replace")
        if done.returncode:
            raise RuntimeError(f"The packages did not install: {(done.stderr.strip().splitlines() or ['no reason given'])[-1][:300]}")


def _run(python: Path | str, *args: str) -> None:
    done = subprocess.run([str(python), *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        raise RuntimeError((done.stderr.strip().splitlines() or ["no reason given"])[-1][:300])


def install(name: str, python: Path | str = sys.executable) -> None:
    """Download one part. Raises RuntimeError with the reason when it fails."""
    if name not in EXTRAS:
        raise ValueError("There is no such part.")
    if not _installing.acquire(blocking=False):
        raise RuntimeError("Another part is still being added. Try again when it is done.")
    try:
        pip_install(python, ROOT / "requirements" / f"{name}.txt")
        if name == "voice":
            _run(python, "-c", "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8')")
            _run(python, "-c", "from core.wake_word import download_models; download_models()")
        if name == "speech":
            _run(python, "-c", "from core.tts import KokoroTTSEngine as K; K.download()")
        if name == "browser" and not installed_browser():
            _run(python, "-m", "playwright", "install", "chromium")
        importlib.invalidate_caches()
    finally:
        _installing.release()


def status() -> list[dict[str, object]]:
    return [{"id": n, "title": e.title, "about": e.about, "megabytes": e.megabytes, "added": have(n)} for n, e in EXTRAS.items()]
