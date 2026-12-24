"""
memory/config_manager.py — single reader/writer for config/api_keys.json.

Every write is a locked read-modify-write through an atomic replace, so two
subsystems saving at once cannot drop each other's keys or leave half a file.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any


def get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR    = get_base_dir()
CONFIG_DIR  = BASE_DIR / "config"
CONFIG_FILE = CONFIG_DIR / "api_keys.json"
_lock       = threading.RLock()


def write_json_atomic(path: Path, data: Any, private: bool = False) -> None:
    """Write JSON via a temp file + rename so readers never see a partial file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False, default=str)
        if not private:
            os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def ensure_config_dir() -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)


def config_exists() -> bool:
    return CONFIG_FILE.exists()


def load_api_keys() -> dict:
    with _lock:
        if not CONFIG_FILE.exists():
            return {}
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception as e:
            print(f"[Config] Failed to load api_keys.json: {e}")
            return {}


def update_config(patch: dict) -> dict:
    """Merge `patch` into the config (a value of None removes the key)."""
    with _lock:
        data: dict = {}
        if CONFIG_FILE.exists():
            try:
                data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            except Exception as e:
                # Never silently replace a file that holds the user's keys.
                raise RuntimeError(f"config/api_keys.json is not valid JSON, refusing to overwrite it: {e}") from e
        for key, value in patch.items():
            if value is None:
                data.pop(key, None)
            else:
                data[key] = value
        write_json_atomic(CONFIG_FILE, data, private=True)
        return data


def save_api_keys(gemini_api_key: str) -> None:
    update_config({"gemini_api_key": gemini_api_key.strip()})


def get_gemini_key() -> str | None:
    return load_api_keys().get("gemini_api_key")


def get_mode() -> str:
    """'local' or 'gemini'. Without an explicit choice: gemini only if a key exists."""
    cfg = load_api_keys()
    mode = str(cfg.get("mode") or "").strip().lower()
    if mode in ("local", "gemini"):
        return mode
    return "gemini" if cfg.get("gemini_api_key") else "local"


def cloud_allowed() -> bool:
    """True only when the user chose cloud mode and supplied a key."""
    return get_mode() == "gemini" and bool(get_gemini_key())


def is_configured() -> bool:
    if get_mode() == "local":
        return True
    key = get_gemini_key()
    return bool(key and len(key) > 15)


def get_assistant_name() -> str:
    return load_api_keys().get("assistant_name", "ROSE") or "ROSE"


def get_user_name() -> str:
    return load_api_keys().get("user_name", "")


def save_assistant_config(assistant_name: str, user_name: str) -> None:
    update_config({
        "assistant_name": assistant_name.strip() or "ROSE",
        "user_name": user_name.strip(),
    })


def get_brief_enabled() -> bool:
    return bool(load_api_keys().get("morning_brief_enabled", True))


def save_brief_enabled(enabled: bool) -> None:
    update_config({"morning_brief_enabled": bool(enabled)})
