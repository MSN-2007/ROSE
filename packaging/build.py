"""
packaging/build.py — gather everything the Windows installer contains. Run on Windows.

    python packaging/build.py
    iscc /DVersion=1.0.0 packaging\\rose.iss

The result needs neither Python nor Git: build/rose holds ROSE's files and a Python of its own
with the core packages. The large parts are added later, in Settings.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.app_control import INSTALLED, NOT_SHIPPED, fingerprint  # noqa: E402

OUT = ROOT / "build" / "rose"


def run(*command: str) -> str:
    return subprocess.run(command, cwd=ROOT, check=True, stdout=subprocess.PIPE, text=True).stdout


def main() -> None:
    shutil.rmtree(OUT.parent, ignore_errors=True)
    names = [n for n in run("git", "ls-files").splitlines() if not n.startswith(NOT_SHIPPED)]
    for name in names:
        (OUT / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, OUT / name)
    (OUT / INSTALLED).write_text(json.dumps({"commit": run("git", "rev-parse", "HEAD").strip(),
                                             "files": {n: fingerprint(OUT / n) for n in names}}))
    store = OUT.parent / "python"
    run("uv", "python", "install", "3.12", "--install-dir", str(store), "--no-bin")
    home = next(p.parent for p in store.glob("cpython-3.12*/python.exe") if not p.parent.is_symlink())
    shutil.copytree(home, OUT / "python", ignore=shutil.ignore_patterns("__pycache__", "tcl", "tkinter", "idlelib", "turtledemo", "include"))
    python = OUT / "python" / "python.exe"
    for marker in python.parent.rglob("EXTERNALLY-MANAGED"):
        marker.unlink()   # this Python belongs to ROSE, which adds parts to it with pip
    run(str(python), "-m", "pip", "install", "-q", "--no-compile", "--no-warn-script-location", "-r", str(ROOT / "requirements.txt"))
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    print(f"{OUT}: {size / 1e6:.0f} MB, {len(names)} files of ROSE")


if __name__ == "__main__":
    main()
