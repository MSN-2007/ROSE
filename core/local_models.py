"""
core/local_models.py — get a language model onto this computer from the dashboard.

Ollama does the download and can pick an interrupted one up again. One download runs at a time.
"""
from __future__ import annotations

import json
import re
import shutil
import threading
from pathlib import Path
from typing import Any

import requests

GUIDE = "https://ollama.com/download"
SPARE = 2 * 10**9   # bytes that stay free on the disk
_NAME = re.compile(r"[\w][\w.\-]*(/[\w.\-]+){0,2}(:[\w.\-]+)?", re.ASCII)


class Download:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self.model = ""
        self.active = False
        self.step = ""
        self.done = self.total = 0
        self.error = ""

    def state(self) -> dict[str, Any]:
        return {"model": self.model, "active": self.active, "step": self.step, "done": self.done, "total": self.total, "error": self.error}

    def start(self, model: str) -> None:
        model = model.strip()
        if not _NAME.fullmatch(model):
            raise ValueError("That isn't a model name. They look like qwen3.5:4b.")
        with self._lock:
            if self.active:
                raise RuntimeError(f"{self.model} is still downloading.")
            self.model, self.active, self.step, self.done, self.total, self.error = model, True, "Starting", 0, 0, ""
            self._stop.clear()
        threading.Thread(target=self._run, daemon=True).start()

    def cancel(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        try:
            self._pull()
            if not self._stop.is_set():
                self._use()
                self.step = "Ready"
        except requests.RequestException:
            self.error = "The download stopped. Check that Ollama is running and that there is internet, then try again. It goes on where it was."
        except Exception as e:
            self.error = str(e)
        finally:
            self.active = False

    def _pull(self) -> None:
        layers: dict[str, tuple[int, int]] = {}
        with requests.post(f"{_url()}/api/pull", json={"model": self.model, "stream": True}, stream=True, timeout=(10, 120)) as r:
            for line in r.iter_lines():
                if self._stop.is_set():
                    self.step = "Stopped"
                    return
                if not line:
                    continue
                part = json.loads(line)
                if part.get("error"):
                    raise RuntimeError(f"Ollama says: {part['error']}")
                if part.get("total"):
                    layers[part.get("digest", "")] = (int(part.get("completed") or 0), int(part["total"]))
                    self.done, self.total = (sum(x) for x in zip(*layers.values()))
                    self.step = "Downloading"
                    if shutil.disk_usage(Path.home()).free < self.total - self.done + SPARE:
                        raise RuntimeError(f"There isn't enough free space. {self.model} needs {(self.total + SPARE) / 1e9:.0f} GB.")
                elif part.get("status") == "success":
                    return
                elif self.done:
                    self.step = "Checking the download"
        raise RuntimeError("The download ended early. Try again. It goes on where it was.")

    def _use(self) -> None:
        from core import llm_client
        from memory.config_manager import update_config
        update_config({"mode": "local", "llm_provider": "ollama", "llm_model": self.model})
        llm_client._cached_resolved_model = None


_download = Download()


def get_download() -> Download:
    return _download


def _url() -> str:
    from memory.config_manager import load_api_keys
    cfg = load_api_keys()
    other = str(cfg.get("llm_provider") or "ollama") != "ollama"   # its address belongs to a different server
    return "http://localhost:11434" if other else str(cfg.get("llm_url") or "http://localhost:11434").rstrip("/")


def status() -> dict[str, Any]:
    import psutil
    from setup import SMALL_MODEL, ollama_path, pick_model
    try:
        found = requests.get(f"{_url()}/api/tags", timeout=2).json().get("models", [])
        models, running = [m["name"] for m in found if "embed" not in m["name"]], True
    except (requests.RequestException, ValueError):
        models, running = [], False
    best = pick_model(psutil.virtual_memory().total / 2**30)
    return {"installed": running or bool(ollama_path()), "running": running, "models": models, "best": best,
            "small": SMALL_MODEL if best != SMALL_MODEL else "", "guide": GUIDE, "download": _download.state()}
