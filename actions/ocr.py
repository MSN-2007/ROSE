"""
actions/ocr.py — read text from an image or the screen, locally (Tier 0).

Uses PaddleOCR when installed, otherwise the Tesseract command-line program.
Text on screen may include one-time codes: they are shown, never submitted.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path


def read_image(path: Path) -> str:
    """Text in an image. Raises RuntimeError when no OCR engine is installed."""
    try:
        from paddleocr import PaddleOCR
    except Exception:
        PaddleOCR = None
    if PaddleOCR is not None:
        result = PaddleOCR(lang="en").predict(str(path))
        return "\n".join(t for page in result for t in page.get("rec_texts", []))
    exe = shutil.which("tesseract")
    if not exe:
        raise RuntimeError("no OCR engine is installed. Install Tesseract, or run: pip install paddleocr")
    res = subprocess.run([exe, str(path), "stdout"], capture_output=True, text=True, timeout=60)
    if res.returncode:
        raise RuntimeError(res.stderr.strip()[:200])
    return res.stdout.strip()


def ocr(parameters: dict, player=None) -> str:
    raw = str(parameters.get("path") or "").strip()
    try:
        if raw:
            path = Path(raw).expanduser()
            if not path.is_file():
                return f"File not found: {raw}"
            text = read_image(path)
        else:
            from actions.screen_processor import _capture_screen
            data, mime = _capture_screen()
            with tempfile.TemporaryDirectory() as tmp:
                shot = Path(tmp) / f"screen.{mime.split('/')[-1]}"
                shot.write_bytes(data)
                text = read_image(shot)
        return text or "I found no readable text."
    except Exception as e:
        return f"Could not read the text: {e}"
