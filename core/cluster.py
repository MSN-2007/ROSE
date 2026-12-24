"""
core/cluster.py — use several computers as one with exo (https://github.com/exo-explore/exo).

exo joins computers on the same network and splits a model across them, so together they
can run one that is too large for any of them. It is installed and started separately on each.
ROSE finds it here, loads the chosen model and then talks to it like any OpenAI-style server.
"""
from __future__ import annotations

import json
from typing import Any

import requests

URL = "http://localhost:52415"
GUIDE = "https://github.com/exo-explore/exo#quick-start"


def _get(path: str, **params: str) -> Any:
    r = requests.get(URL + path, params=params, timeout=5)
    r.raise_for_status()
    return r.json()


def _nodes(state: dict[str, Any]) -> int:
    nodes = (state.get("topology") or {}).get("nodes")
    return len(nodes) if isinstance(nodes, (list, dict)) else 0


def _loaded(state: dict[str, Any], model: str) -> bool:
    return json.dumps(model) in json.dumps(state.get("instances") or {})


def status() -> dict[str, Any]:
    try:
        state = _get("/state")
        listed = _get("/v1/models")
    except (requests.RequestException, ValueError):
        return {"running": False, "computers": 0, "models": [], "guide": GUIDE}
    entries = listed.get("data", []) if isinstance(listed, dict) else listed
    models = sorted({str(m["id"]) for m in entries if isinstance(m, dict) and m.get("id")})
    return {"running": True, "computers": _nodes(state), "models": models,
            "loaded": [m for m in models if _loaded(state, m)], "guide": GUIDE}


def use(model: str) -> dict[str, Any]:
    """Load a model across the computers and make it the one ROSE thinks with."""
    from memory.config_manager import update_config
    now = status()
    if not now["running"]:
        raise RuntimeError("exo isn't running on this computer. Start it here and on the others, then try again.")
    if model not in now["models"]:
        raise ValueError(f"exo doesn't offer a model called {model}.")
    if model not in now["loaded"]:
        options = _get("/instance/previews", model_id=model).get("previews", [])
        fits = [p["instance"] for p in options if not p.get("error") and p.get("instance")]
        if not fits:
            why = next((str(p["error"]) for p in options if p.get("error")), "there isn't enough free memory")
            raise RuntimeError(f"{model} doesn't fit on these computers: {why}")
        requests.post(f"{URL}/instance", json={"instance": fits[0]}, timeout=30).raise_for_status()
    update_config({"mode": "local", "llm_provider": "openai", "llm_url": URL, "llm_model": model, "llm_api_key": None})
    return {**now, "message": f"ROSE now uses {model} on {now['computers'] or 'your'} computer{'' if now['computers'] == 1 else 's'}. The first answer waits while it loads."}
