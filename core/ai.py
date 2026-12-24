"""
core/ai.py — one text/vision generation entry point for every action module.

Local mode never leaves the machine. Gemini is used only when the user picked
cloud mode and supplied a key; if it then fails, the local model is tried.
"""
from __future__ import annotations

import base64
import io
from types import SimpleNamespace
from typing import Any

from memory.config_manager import cloud_allowed, get_gemini_key

GEMINI_TEXT_MODEL = "gemini-2.5-flash"


def _flatten(contents: Any) -> tuple[str, list[bytes]]:
    """Split Gemini-style contents (str | PIL image | list of either) into text + PNG images."""
    items = contents if isinstance(contents, (list, tuple)) else [contents]
    texts: list[str] = []
    images: list[bytes] = []
    for item in items:
        if isinstance(item, str):
            texts.append(item)
        elif isinstance(item, bytes):
            images.append(item)
        elif hasattr(item, "save"):  # PIL.Image
            buf = io.BytesIO()
            item.convert("RGB").save(buf, format="PNG")
            images.append(buf.getvalue())
        else:
            data = getattr(getattr(item, "inline_data", None), "data", None)
            text = getattr(item, "text", None)
            if data:
                images.append(data)
            elif text:
                texts.append(text)
    return "\n".join(texts), images


def generate_text(contents: Any, system: str | None = None, timeout: int = 120) -> str:
    """Generate text from a prompt (optionally with images). Raises RuntimeError on failure."""
    cloud_error: Exception | None = None
    if cloud_allowed():
        try:
            from google import genai
            client = genai.Client(api_key=get_gemini_key())
            cfg = {"system_instruction": system} if system else None
            resp = client.models.generate_content(model=GEMINI_TEXT_MODEL, contents=contents, config=cfg)
            text = (resp.text or "").strip()
            if text:
                return text
            cloud_error = RuntimeError("Gemini returned an empty response")
        except Exception as e:
            cloud_error = e

    from core.llm_client import call_llm_text
    prompt, images = _flatten(contents)
    try:
        return call_llm_text(prompt, system=system, timeout=timeout,
                             images=[base64.b64encode(i).decode() for i in images] or None)
    except Exception as e:
        if cloud_error:
            raise RuntimeError(f"Gemini failed ({cloud_error}); local model failed ({e})") from e
        raise


class TextModel:
    """Duck-types the small part of the Gemini client the action modules use."""

    def generate_content(self, contents: Any, **_: Any) -> SimpleNamespace:
        return SimpleNamespace(text=generate_text(contents))


def get_text_model(*_: Any, **__: Any) -> TextModel:
    return TextModel()
