"""
setup.py — installs everything ROSE needs. Run: python setup.py

Creates a private Python environment in .venv, installs the packages, the
browser ROSE automates, Ollama, a language model that suits this computer and
the speech model. Safe to run again: finished steps are skipped. Use --yes to
accept every step and --check to only see what is missing.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
WINDOWS = platform.system() == "Windows"
PYTHON = VENV / ("Scripts/python.exe" if WINDOWS else "bin/python")
OLLAMA = "http://127.0.0.1:11434"
SPEECH_MODEL = "base"


def run(*cmd: object, **kwargs: object) -> bool:
    try:
        return subprocess.run([str(c) for c in cmd], cwd=ROOT, **kwargs).returncode == 0   # type: ignore[call-overload]
    except OSError as e:
        print(f"   {e}")
        return False


def ask(question: str, yes: bool) -> bool:
    if yes:
        return True
    try:
        return input(f"   {question} [Y/n] ").strip().lower() in ("", "y", "yes")
    except EOFError:
        return False


def memory_gb() -> float:
    out = subprocess.run([str(PYTHON), "-c", "import psutil; print(psutil.virtual_memory().total / 2**30)"],
                         capture_output=True, text=True)
    return float(out.stdout or 8)


def pick_model(ram_gb: float) -> str:
    """The largest general model that uses tools well and leaves room for everything else."""
    if ram_gb >= 30:
        return "qwen2.5:14b"
    return "qwen2.5:7b" if ram_gb >= 14 else "qwen2.5:3b"


def packages() -> bool:
    if sys.prefix == sys.base_prefix and not PYTHON.exists() and not run(sys.executable, "-m", "venv", VENV):
        print("   Could not create .venv. On Ubuntu or Debian, run: sudo apt install python3-venv")
        return False
    return run(PYTHON, "-m", "pip", "install", "--upgrade", "pip", "-q") and run(
        PYTHON, "-m", "pip", "install", "-r", "requirements.txt")


def browser() -> bool:
    return run(PYTHON, "-m", "playwright", "install", "chromium")


def ollama_path() -> str | None:
    usual = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe"
    return shutil.which("ollama") or (str(usual) if WINDOWS and usual.exists() else None)


def models() -> list[str] | None:
    try:
        with urllib.request.urlopen(f"{OLLAMA}/api/tags", timeout=3) as r:
            return [m["name"] for m in json.load(r).get("models", [])]
    except (OSError, ValueError):
        return None


def install_ollama(yes: bool) -> bool:
    if ollama_path():
        return True
    if not ask("Install Ollama, which runs the language model on this computer?", yes):
        return False
    if WINDOWS and shutil.which("winget"):
        run("winget", "install", "-e", "--id", "Ollama.Ollama", "--accept-package-agreements", "--accept-source-agreements")
    elif shutil.which("brew"):
        run("brew", "install", "ollama")
    if ollama_path():
        return True
    print("   Install it from https://ollama.com/download, then run this again.")
    return False


def language_model(yes: bool) -> bool:
    exe = ollama_path()
    if not exe:
        return False
    if models() is None:
        subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(20):
            time.sleep(1)
            if models() is not None:
                break
    have = models()
    if have is None:
        print("   Ollama did not start. Open the Ollama app, then run this again.")
        return False
    chat = [m for m in have if "embed" not in m]
    if chat:
        print(f"   Already have {', '.join(chat[:4])}.")
        return True
    model = pick_model(memory_gb())
    if not ask(f"Download {model}? It is a few gigabytes.", yes) or not run(exe, "pull", model):
        return False
    return run(PYTHON, "-c", f"from memory.config_manager import update_config; update_config({{'llm_model': {model!r}}})")


def speech() -> bool:
    code = f"from faster_whisper import WhisperModel; WhisperModel({SPEECH_MODEL!r}, device='cpu', compute_type='int8')"
    return run(PYTHON, "-c", code)


def wake_word() -> bool:
    return run(PYTHON, "-c", "from core.wake_word import download_models; download_models()")


def voice_cloning() -> bool:
    """Optional: PyTorch and Coqui TTS, for speaking in a cloned voice."""
    return run(PYTHON, "-m", "pip", "install", "torch", "torchaudio", "coqui-tts[codec]")


def obsidian_vault() -> bool:
    code = (
        "from connectors.obsidian_connector import get_obsidian_connector; "
        "res = get_obsidian_connector().auto_setup_vault(); "
        "print(f\"   Obsidian vault ready: {res['vault_path']} ({res['note_count']} notes)\")"
    )
    return run(PYTHON, "-c", code)


def check() -> bool:
    """Say what works, without installing anything."""
    ready = PYTHON.exists()
    print(f"   {'ok' if ready else 'missing'}: Python environment")
    if ready:
        for module, what in (("fastapi", "dashboard"), ("PyQt6.QtWidgets", "desktop window"), ("faster_whisper", "voice to text"),
                             ("sounddevice", "microphone and speakers"), ("playwright", "browser control")):
            ok = run(PYTHON, "-c", f"import {module}", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            ready = ready and ok
            print(f"   {'ok' if ok else 'missing'}: {what}")
    have = models()
    print(f"   {'ok: language model ' + have[0] if have else 'missing: language model (Ollama is not running or has no model)'}")
    return ready and bool(have)


def main() -> int:
    global PYTHON
    parser = argparse.ArgumentParser(description="Install everything ROSE needs")
    parser.add_argument("--yes", action="store_true", help="accept every step")
    parser.add_argument("--voice-cloning", action="store_true", help="also install voice cloning, a few gigabytes")
    parser.add_argument("--check", action="store_true", help="only report what is missing")
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        print("ROSE needs Python 3.11 or newer. Get it from https://www.python.org/downloads/")
        return 1
    if sys.prefix != sys.base_prefix:
        PYTHON = Path(sys.executable)   # already inside an environment: use that one
    if args.check:
        return 0 if check() else 1

    print("1. Python packages")
    if not packages():
        print("\nThe packages did not install. The message above says why. Fix that, then run this again.")
        return 1
    missing = []
    for number, (title, step) in enumerate((
            ("Browser for web tasks", browser), ("Ollama", lambda: install_ollama(args.yes)),
            ("Language model", lambda: language_model(args.yes)), ("Speech recognition model", speech), ("Wake phrase models", wake_word),
            ("Obsidian vault auto-setup", obsidian_vault)), 2):
        print(f"{number}. {title}")
        if not step():
            missing.append(title)
    if args.voice_cloning:
        print("Voice cloning")
        if voice_cloning():
            print("   Installed. Record a voice under Settings, Your own voice.")
        else:
            missing.append("Voice cloning")
    print("\nEverything is installed." if not missing else f"\nNot finished: {', '.join(missing)}. ROSE still starts without them.")
    print(f"Start ROSE with {'start.bat' if WINDOWS else './start.sh'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
