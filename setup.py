"""
setup.py — installs everything ROSE needs. Run: python setup.py

Creates a private Python environment in .venv, installs the core packages, and
offers Ollama with a language model. The large parts (voice, browser control,
camera, desktop window) are added later in Settings, or here with --add or
--full. Safe to run again: finished steps are skipped. Use --yes to accept
every step and --check to only see what is missing.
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

from core import extras

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
WINDOWS = platform.system() == "Windows"
PYTHON = VENV / ("Scripts/python.exe" if WINDOWS else "bin/python")
START = "start.bat" if WINDOWS else "./start.sh"
OLLAMA = "http://127.0.0.1:11434"
SMALL_MODEL = "qwen3.5:2b"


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
    """The model that did best in evals/run.py.

    The 9B is not better with more memory: it picked the right tool less often than the 4B, at times said it had
    done something it hadn't, and was a third slower on an 8 GB graphics card.
    """
    return "qwen3.5:4b" if ram_gb >= 7 else "qwen3.5:2b"


def packages() -> bool:
    if sys.prefix == sys.base_prefix and not PYTHON.exists() and not run(sys.executable, "-m", "venv", VENV):
        print("   Could not create .venv. On Ubuntu or Debian, run: sudo apt install python3-venv")
        return False
    run(PYTHON, "-m", "pip", "install", "uv", "-q", "--disable-pip-version-check")   # faster, but pip alone also works
    try:
        extras.pip_install(PYTHON, ROOT / "requirements.txt")
    except RuntimeError as e:
        print(f"   {e}")
        return False
    return True


def add(name: str) -> bool:
    extra = extras.EXTRAS[name]
    print(f"{extra.title}, {extra.megabytes} MB")
    try:
        extras.install(name, PYTHON)
    except RuntimeError as e:
        print(f"   {e}")
        return False
    print("   Added.")
    return True


def ollama_path() -> str | None:
    usual = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe"
    return shutil.which("ollama") or (str(usual) if WINDOWS and usual.exists() else None)


def models() -> list[str] | None:
    try:
        with urllib.request.urlopen(f"{OLLAMA}/api/tags", timeout=3) as r:
            return [m["name"] for m in json.load(r).get("models", [])]
    except (OSError, ValueError):
        return None


def choose_model(best: str, yes: bool) -> str:
    """The model to download, or '' for none."""
    if yes:
        return best
    print(f"   1  {best}: best for this computer, a few gigabytes")
    print(f"   2  {SMALL_MODEL}: a smaller download, but it makes more mistakes" if best != SMALL_MODEL else "   2  the same one")
    print("   3  None now. Use Google Gemini or another online model with your own key, in Settings")
    try:
        choice = input("   Which one? [1] ").strip()
    except EOFError:
        return ""
    return {"": best, "1": best, "2": SMALL_MODEL}.get(choice, "")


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
    model = choose_model(pick_model(memory_gb()), yes)
    if not model:
        return True   # chose to use an online model
    if not run(exe, "pull", model):
        return False
    return run(PYTHON, "-c", f"from memory.config_manager import update_config; update_config({{'llm_model': {model!r}}})")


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
        def works(module: str) -> bool:
            return run(PYTHON, "-c", f"import {module}", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for module, what in (("fastapi", "dashboard"), ("sounddevice", "microphone and speakers")):
            ok = works(module)
            ready = ready and ok
            print(f"   {'ok' if ok else 'missing'}: {what}")
        for name, extra in extras.EXTRAS.items():
            print(f"   {'ok' if works(extra.modules[0]) else 'not added'}: {extra.title} (extra part, python setup.py --add {name})")
    have = models()
    print(f"   {'ok: language model ' + have[0] if have else 'missing: language model (Ollama is not running or has no model)'}")
    return ready and bool(have)


def main() -> int:
    global PYTHON
    parser = argparse.ArgumentParser(description="Install everything ROSE needs")
    parser.add_argument("--yes", action="store_true", help="accept every step")
    parser.add_argument("--add", action="append", choices=list(extras.EXTRAS), default=[], help="add one large part")
    parser.add_argument("--full", action="store_true", help="add every large part")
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

    if args.add and (PYTHON.exists() or sys.prefix != sys.base_prefix):
        return 0 if all([add(name) for name in args.add]) else 1

    print("1. Python packages")
    if not packages():
        print("\nThe packages did not install. The message above says why. Fix that, then run this again.")
        return 1
    missing = []
    for number, (title, step) in enumerate((
            ("Obsidian vault auto-setup", obsidian_vault), ("Ollama", lambda: install_ollama(args.yes)),
            ("Language model", lambda: language_model(args.yes))), 2):
        print(f"{number}. {title}")
        if number == 3:
            print(f"   This is the big download. ROSE already starts without it: open another window and run {START}")
        if not step():
            missing.append(title)
    missing += [extras.EXTRAS[name].title for name in (extras.EXTRAS if args.full else args.add) if not add(name)]
    if args.voice_cloning:
        print("Voice cloning")
        if voice_cloning():
            print("   Installed. Record a voice under Settings, Your own voice.")
        else:
            missing.append("Voice cloning")
    print("\nEverything is installed." if not missing else f"\nNot finished: {', '.join(missing)}. ROSE still starts without them.")
    print(f"Start ROSE with {START}")
    print("Voice, browser control, the camera and the desktop window are extra parts. Add them in Settings when you want them.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
