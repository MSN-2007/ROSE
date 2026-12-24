"""
skills/manager.py — ROSE Skill Manager

Manages installable skills: catalog discovery, enable/disable, execution.
Skills are Python modules in skills/catalog/ with a standard interface:

  SKILL_META = {
      "name": "arxiv_search",
      "description": "Search and summarize arXiv academic papers",
      "version": "1.0.0",
      "author": "ROSE",
      "tags": ["research", "academic"],
  }

  def run(query: str, **kwargs) -> str:
      ...
"""

from __future__ import annotations

import ast
import importlib.util
import inspect
import json
import logging
import re
import sys
import time
from pathlib import Path
from threading import Lock
from typing import Any

_BASE_DIR  = Path(__file__).resolve().parent
_CATALOG   = _BASE_DIR / "catalog"
_STATE_FILE = _BASE_DIR / "skills_state.json"   # enabled/disabled per skill
_lock      = Lock()


def _load_state() -> dict:
    if not _STATE_FILE.exists():
        return {}
    try:
        return json.loads(_STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(state: dict) -> None:
    _STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def _load_module(path: Path):
    """Dynamically load a skill module from a file path."""
    spec = importlib.util.spec_from_file_location(path.stem, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load skill from {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"rose_skill_{path.stem}"] = mod
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


# Skills that ship with ROSE. Their declared tier is trusted; anything else is
# third-party or generated code and always needs approval to run.
_BUNDLED = {
    "arxiv_search", "calculator", "crypto_tracker", "datasheet_reader", "github_manager",
    "hardware_controller", "mckinsey_report_analyzer", "memory_maintenance", "messaging_hub",
    "model_selector", "obsidian_search", "paper_analyzer", "pdf_summarizer", "ram_optimizer",
    "skill_evolver", "speedtest_runner", "system_backup", "unit_converter",
}
_SKILL_ID = re.compile(r"\w{1,64}", re.ASCII)


def _skill_path(skill_id: str) -> Path | None:
    """Catalog file for an id, or None when the id could escape the catalog."""
    return _CATALOG / f"{skill_id}.py" if _SKILL_ID.fullmatch(str(skill_id)) else None


def _read_meta(path: Path) -> dict:
    """Read SKILL_META and run()'s parameters without executing the file."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    meta: dict = {}
    for node in tree.body:
        target = node.targets[0] if isinstance(node, ast.Assign) else getattr(node, "target", None)
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and getattr(target, "id", "") == "SKILL_META" and node.value:
            meta = ast.literal_eval(node.value)
        elif isinstance(node, ast.FunctionDef) and node.name == "run":
            args = node.args.args
            required = len(args) - len(node.args.defaults)
            meta["params"] = [{"name": a.arg, "required": i < required} for i, a in enumerate(args)]
    return meta


def get_skill_tier(skill_id: str, arguments: Any = None) -> int:
    """Security tier for running a skill (see STANDARDS.md)."""
    path = _skill_path(skill_id)
    if skill_id not in _BUNDLED or path is None or not path.exists():
        return 2
    if skill_id == "github_manager" and isinstance(arguments, dict):
        if str(arguments.get("action", "")).lower() in ("create_pr", "commit", "push", "delete"):
            return 2
    try:
        return int(_read_meta(path).get("tier", 0))
    except Exception:
        return 2


class SkillManager:
    """Singleton-style manager. Use SkillManager() anywhere — state is file-backed."""

    def __init__(self) -> None:
        _CATALOG.mkdir(parents=True, exist_ok=True)

    # ── Discovery ─────────────────────────────────────────────────────────────

    def list_skills(self) -> list[dict]:
        """Return metadata for all catalog skills, including enabled and platform support status."""
        state = _load_state()
        skills: list[dict] = []

        # Probe system capabilities
        caps_dict = {}
        curr_os = sys.platform
        try:
            from rose_platform.capability import get_capabilities
            caps = get_capabilities()
            caps_dict = caps.to_dict()
            curr_os = caps.os
        except Exception:
            pass

        for py in sorted(_CATALOG.glob("*.py")):
            if py.name.startswith("_"):
                continue
            try:
                meta = _read_meta(py)
                name = meta.get("name", py.stem)

                # Check platform requirement
                platform_req = meta.get("platform_req", ["windows", "linux", "macos"])
                is_platform_supported = curr_os in platform_req or "all" in platform_req

                # Check hardware/feature requirement
                hardware_req = meta.get("hardware_req", [])
                missing_hw = [req for req in hardware_req if not caps_dict.get(req, True)]
                is_hw_supported = len(missing_hw) == 0

                supported = is_platform_supported and is_hw_supported
                author = meta.get("author", "ROSE")
                knowledge_type = "LEARNED" if ("Synthesizer" in author or meta.get("learned", False)) else "KNOWN"

                skills.append({
                    "id":                   py.stem,
                    "name":                 name,
                    "description":          meta.get("description", "No description"),
                    "version":              meta.get("version", "1.0.0"),
                    "author":               author,
                    "knowledge_type":       knowledge_type,
                    "tags":                 meta.get("tags", []),
                    "tier":                 get_skill_tier(py.stem),
                    "params":               meta.get("params", []),
                    "bundled":              py.stem in _BUNDLED,
                    "platform_req":         platform_req,
                    "hardware_req":         hardware_req,
                    "supported":            supported,
                    "enabled":              state.get(py.stem, True) and supported,
                    "file":                 str(py),
                })
            except Exception as e:
                skills.append({
                    "id":          py.stem,
                    "name":        py.stem,
                    "description": f"Error loading skill: {e}",
                    "enabled":     False,
                    "supported":   False,
                    "error":       True,
                })
        return skills

    # ── Enable / Disable ──────────────────────────────────────────────────────

    def enable_skill(self, skill_id: str) -> str:
        with _lock:
            state = _load_state()
            state[skill_id] = True
            _save_state(state)
        return f"Skill '{skill_id}' enabled."

    def disable_skill(self, skill_id: str) -> str:
        with _lock:
            state = _load_state()
            state[skill_id] = False
            _save_state(state)
        return f"Skill '{skill_id}' disabled."

    # ── Install ───────────────────────────────────────────────────────────────

    def install_skill(self, source: str, name: str | None = None) -> str:
        """
        Install a skill from a URL or local file path.
        source: URL (https://...) or local path to a .py file
        """
        import urllib.request

        try:
            skill_id = re.sub(r"[^A-Za-z0-9_]", "_", name or Path(source).stem).strip("_")
            dest = _skill_path(skill_id)
            if dest is None:
                return "Failed to install skill: it needs a plain name."
            if skill_id in _BUNDLED:
                return f"Failed to install skill: '{skill_id}' is a built-in skill."
            if source.startswith(("http://", "https://")):
                with urllib.request.urlopen(source, timeout=20) as resp:
                    code = resp.read(1_000_000).decode("utf-8")
            else:
                src = Path(source).expanduser()
                if not src.is_file():
                    return f"Failed to install skill: file not found: {source}"
                code = src.read_text(encoding="utf-8")
            tree = ast.parse(code)
            if not any(isinstance(n, ast.FunctionDef) and n.name == "run" for n in tree.body):
                return "Failed to install skill: it has no run() function."
            dest.write_text(code, encoding="utf-8")
            return f"Skill installed: {skill_id}"
        except Exception as e:
            return f"Failed to install skill: {e}"

    def delete_skill(self, skill_id: str) -> str:
        target = _skill_path(skill_id)
        if target and target.exists():
            target.unlink()
            with _lock:
                state = _load_state()
                state.pop(skill_id, None)
                _save_state(state)
            return f"Skill '{skill_id}' deleted."
        return f"Skill '{skill_id}' not found."

    # ── Execute ───────────────────────────────────────────────────────────────

    def execute_skill(self, skill_id: str, **kwargs: Any) -> str:
        """Run a skill's `run()` function. Returns result string."""
        state = _load_state()
        if not state.get(skill_id, True):
            return f"Skill '{skill_id}' is disabled."

        path = _skill_path(skill_id)
        if path is None or not path.exists():
            return f"Skill '{skill_id}' not found in catalog."

        t0 = time.perf_counter()
        try:
            mod = _load_module(path)
            fn  = getattr(mod, "run", None)
            if fn is None:
                return f"Skill '{skill_id}' has no run() function."
            try:
                inspect.signature(fn).bind(**kwargs)
            except TypeError as e:
                raise TypeError(f"{e}. It takes: {_signature(fn)}") from None
            result = fn(**kwargs)
            latency_ms = (time.perf_counter() - t0) * 1000.0
            try:
                from core.self_improvement import record_skill_run
                record_skill_run(skill_id, success=True, latency_ms=latency_ms, error="")
            except Exception:
                pass
            return str(result)
        except Exception as exc:
            latency_ms = (time.perf_counter() - t0) * 1000.0
            try:
                from core.self_improvement import record_skill_run
                record_skill_run(
                    skill_id,
                    success=False,
                    latency_ms=latency_ms,
                    error=f"{type(exc).__name__}: {exc}",
                )
            except Exception:
                pass
            logging.getLogger(__name__).error("Skill %s failed", skill_id, exc_info=True)
            return f"Skill '{skill_id}' error: {type(exc).__name__}: {exc}"


def _signature(fn: Any) -> str:
    params = inspect.signature(fn).parameters.values()
    return ", ".join(p.name + ("" if p.default is p.empty else " (optional)") for p in params) or "nothing"


# Global instance
_manager = SkillManager()

def list_skills() -> list[dict]:
    return _manager.list_skills()

def enable_skill(skill_id: str) -> str:
    return _manager.enable_skill(skill_id)

def disable_skill(skill_id: str) -> str:
    return _manager.disable_skill(skill_id)

def install_skill(source: str, name: str | None = None) -> str:
    return _manager.install_skill(source, name)

def delete_skill(skill_id: str) -> str:
    return _manager.delete_skill(skill_id)

def execute_skill(skill_id: str, **kwargs: Any) -> str:
    return _manager.execute_skill(skill_id, **kwargs)
