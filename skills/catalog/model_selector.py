"""
skills/catalog/model_selector.py — Hardware-Aware Local LLM Model Selector Skill

Automatically inspects host RAM and GPU VRAM (NVIDIA / Windows WMI / Apple Silicon / CPU-only),
checks currently installed local Ollama models, and recommends the best local model for each
task type (coding, reasoning, chat, vision, fast, embeddings, hardware, summarization).

Includes a self-improving benchmark log (`memory/model_benchmarks.json`) so model selection
adapts over time based on observed speed (tokens/sec) and user ratings.

Security Tiers:
- Tier 0: probe, select, matrix (read-only)
- Tier 1: record_benchmark (reversible local benchmark log)
"""

from __future__ import annotations

import json
import platform
import subprocess
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil

SKILL_META = {
    "name": "model_selector",
    "description": (
        "Detect host RAM and GPU VRAM and select the optimal local LLM (Ollama/llama.cpp) "
        "for coding, reasoning, vision, chat, hardware, or fast tasks."
    ),
    "version": "1.0.0",
    "author": "ROSE",
    "tags": ["llm", "ollama", "vram", "ram", "hardware", "model-selection", "self-improving"],
    "tier": 0,
}

BASE_DIR = Path(__file__).resolve().parent.parent.parent
BENCHMARK_FILE = BASE_DIR / "memory" / "model_benchmarks.json"

# ── Curated Local Model Catalog (Q4_K_M footprints) ──────────────────────────
MODEL_CATALOG: list[dict[str, Any]] = [
    # Coding & Hardware / Embedded
    {"model": "qwen2.5-coder:32b", "tasks": ["coding", "hardware", "reasoning"], "vram_gb": 20.0, "ram_gb": 24.0, "quality": 96, "quant": "Q4_K_M"},
    {"model": "qwen2.5-coder:14b", "tasks": ["coding", "hardware"], "vram_gb": 9.5, "ram_gb": 12.0, "quality": 90, "quant": "Q4_K_M"},
    {"model": "qwen2.5-coder:7b", "tasks": ["coding", "hardware"], "vram_gb": 5.0, "ram_gb": 8.0, "quality": 82, "quant": "Q4_K_M"},
    {"model": "qwen2.5-coder:1.5b", "tasks": ["coding", "hardware", "fast"], "vram_gb": 1.5, "ram_gb": 3.0, "quality": 66, "quant": "Q4_K_M"},
    # Deep Reasoning & Research
    {"model": "deepseek-r1:32b", "tasks": ["reasoning", "research"], "vram_gb": 20.0, "ram_gb": 24.0, "quality": 95, "quant": "Q4_K_M"},
    {"model": "deepseek-r1:14b", "tasks": ["reasoning", "research"], "vram_gb": 9.5, "ram_gb": 12.0, "quality": 89, "quant": "Q4_K_M"},
    {"model": "deepseek-r1:8b", "tasks": ["reasoning", "research"], "vram_gb": 5.5, "ram_gb": 8.0, "quality": 81, "quant": "Q4_K_M"},
    {"model": "deepseek-r1:1.5b", "tasks": ["reasoning", "fast"], "vram_gb": 1.5, "ram_gb": 3.0, "quality": 65, "quant": "Q4_K_M"},
    # General Chat & Summarization
    {"model": "qwen3.5:9b", "tasks": ["chat", "summarization", "research"], "vram_gb": 7.5, "ram_gb": 12.0, "quality": 91, "quant": "Q4_K_M"},
    {"model": "qwen3.5:4b", "tasks": ["chat", "fast", "summarization"], "vram_gb": 4.0, "ram_gb": 7.0, "quality": 84, "quant": "Q4_K_M"},
    {"model": "qwen2.5:14b", "tasks": ["chat", "summarization", "research"], "vram_gb": 9.5, "ram_gb": 12.0, "quality": 90, "quant": "Q4_K_M"},
    {"model": "llama3.1:8b", "tasks": ["chat", "summarization", "research"], "vram_gb": 5.5, "ram_gb": 8.0, "quality": 83, "quant": "Q4_K_M"},
    {"model": "qwen2.5:7b", "tasks": ["chat", "summarization"], "vram_gb": 5.0, "ram_gb": 8.0, "quality": 82, "quant": "Q4_K_M"},
    {"model": "llama3.2:3b", "tasks": ["chat", "fast", "summarization"], "vram_gb": 2.4, "ram_gb": 4.0, "quality": 72, "quant": "Q4_K_M"},
    {"model": "llama3.2:1b", "tasks": ["chat", "fast"], "vram_gb": 1.2, "ram_gb": 2.5, "quality": 60, "quant": "Q4_K_M"},
    # Vision / Screen Analysis
    {"model": "qwen2.5vl:7b", "tasks": ["vision"], "vram_gb": 6.0, "ram_gb": 10.0, "quality": 88, "quant": "Q4_K_M"},
    {"model": "qwen2.5vl:3b", "tasks": ["vision", "fast"], "vram_gb": 3.0, "ram_gb": 6.0, "quality": 78, "quant": "Q4_K_M"},
    {"model": "llava:7b", "tasks": ["vision"], "vram_gb": 5.5, "ram_gb": 8.0, "quality": 76, "quant": "Q4_K_M"},
    # Embeddings / RAG
    {"model": "nomic-embed-text", "tasks": ["embeddings"], "vram_gb": 0.5, "ram_gb": 1.0, "quality": 90, "quant": "F16"},
]


def _detect_gpu_vram() -> dict[str, Any]:
    """Detect GPU name and total/free VRAM in GB across NVIDIA, Windows WMI, and macOS."""
    # 1. NVIDIA nvidia-smi (most accurate)
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL,
            timeout=4,
            text=True,
        ).strip()
        if out:
            gpus = []
            total_vram = 0.0
            free_vram = 0.0
            for line in out.splitlines():
                parts = [p.strip() for p in line.split(",")]
                if len(parts) >= 3:
                    t_gb = round(float(parts[1]) / 1024.0, 2)
                    f_gb = round(float(parts[2]) / 1024.0, 2)
                    gpus.append({"name": parts[0], "vram_total_gb": t_gb, "vram_free_gb": f_gb})
                    total_vram += t_gb
                    free_vram += f_gb
            if gpus:
                return {
                    "has_gpu": True,
                    "backend": "cuda/nvidia",
                    "gpus": gpus,
                    "vram_total_gb": round(total_vram, 2),
                    "vram_free_gb": round(free_vram, 2),
                }
    except Exception:
        pass

    # 2. Apple Silicon unified memory
    if platform.system() == "Darwin" and platform.machine().lower() in ("arm64", "aarch64"):
        vm = psutil.virtual_memory()
        unified_gb = round((vm.total / (1024**3)) * 0.75, 2)
        return {
            "has_gpu": True,
            "backend": "metal/apple-silicon",
            "gpus": [{"name": "Apple Silicon Unified GPU", "vram_total_gb": unified_gb, "vram_free_gb": unified_gb}],
            "vram_total_gb": unified_gb,
            "vram_free_gb": unified_gb,
        }

    # 3. Windows WMI fallback (AMD / Intel / NVIDIA without nvidia-smi in PATH)
    if platform.system() == "Windows":
        try:
            cmd = "Get-CimInstance Win32_VideoController | Select-Object Name, AdapterRAM | ConvertTo-Json -Compress"
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", cmd],
                stderr=subprocess.DEVNULL,
                timeout=4,
                text=True,
            ).strip()
            if out:
                items = json.loads(out)
                if isinstance(items, dict):
                    items = [items]
                gpus = []
                best_vram = 0.0
                for item in items:
                    ram_bytes = int(item.get("AdapterRAM") or 0)
                    gb = round(ram_bytes / (1024**3), 2)
                    gpus.append({"name": item.get("Name", "GPU"), "vram_total_gb": gb, "vram_free_gb": gb})
                    if gb > best_vram:
                        best_vram = gb
                if gpus and best_vram > 0:
                    return {
                        "has_gpu": True,
                        "backend": "windows-wmi",
                        "gpus": gpus,
                        "vram_total_gb": best_vram,
                        "vram_free_gb": best_vram,
                    }
        except Exception:
            pass

    return {
        "has_gpu": False,
        "backend": "cpu-only",
        "gpus": [],
        "vram_total_gb": 0.0,
        "vram_free_gb": 0.0,
    }


def _get_installed_ollama_models(base_url: str = "http://localhost:11434") -> list[str]:
    """Query local Ollama daemon for already-downloaded models."""
    try:
        req = urllib.request.Request(f"{base_url}/api/tags", headers={"User-Agent": "ROSE-ModelSelector/1.0"})
        with urllib.request.urlopen(req, timeout=2) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return [m.get("name", "") for m in data.get("models", []) if m.get("name")]
    except Exception:
        return []


def _load_benchmarks() -> dict[str, Any]:
    if not BENCHMARK_FILE.exists():
        return {"records": []}
    try:
        return json.loads(BENCHMARK_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"records": []}


def record_benchmark(model: str, task: str, tokens_per_sec: float, rating: int = 5) -> dict[str, Any]:
    """Self-improving feedback: record real observed speed & rating for a local model (Tier 1)."""
    BENCHMARK_FILE.parent.mkdir(parents=True, exist_ok=True)
    data = _load_benchmarks()
    entry = {
        "model": model,
        "task": task.lower(),
        "tokens_per_sec": round(float(tokens_per_sec), 2),
        "rating": max(1, min(5, int(rating))),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    data.setdefault("records", []).append(entry)
    BENCHMARK_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "recorded": entry}


def detect_hardware() -> dict[str, Any]:
    """Probe host RAM, GPU VRAM, CPU cores, and installed Ollama models (Tier 0)."""
    vm = psutil.virtual_memory()
    gpu = _detect_gpu_vram()
    installed = _get_installed_ollama_models()
    return {
        "os": platform.system(),
        "cpu_cores": psutil.cpu_count(logical=True) or 1,
        "ram_total_gb": round(vm.total / (1024**3), 2),
        "ram_available_gb": round(vm.available / (1024**3), 2),
        "ram_used_percent": round(vm.percent, 1),
        **gpu,
        "installed_ollama_models": installed,
    }


def select_best_model(
    task: str = "chat",
    hw_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Select the best local model for a given task based on RAM, VRAM, installed models,
    and historical self-improved benchmarks (Tier 0).
    """
    hw = hw_override or detect_hardware()
    t = task.strip().lower()
    vram_budget = round(float(hw.get("vram_free_gb") or hw.get("vram_total_gb") or 0.0) * 0.88, 2)
    ram_budget = round(float(hw.get("ram_available_gb") or hw.get("ram_total_gb") or 4.0) * 0.75, 2)
    installed = set(hw.get("installed_ollama_models", []))

    # Load benchmark bonuses
    bench_bonus: dict[str, float] = {}
    for rec in _load_benchmarks().get("records", []):
        if rec.get("task") == t:
            m = rec.get("model", "")
            bonus = (rec.get("rating", 3) - 3) * 3.0 + min(5.0, float(rec.get("tokens_per_sec", 0)) / 20.0)
            bench_bonus[m] = bench_bonus.get(m, 0.0) + bonus

    candidates = [m for m in MODEL_CATALOG if t in m["tasks"]] or [m for m in MODEL_CATALOG if "chat" in m["tasks"]]

    scored: list[dict[str, Any]] = []
    for c in candidates:
        fits_vram = vram_budget >= c["vram_gb"] and vram_budget > 0
        fits_ram = ram_budget >= c["ram_gb"]
        if not fits_vram and not fits_ram:
            continue

        is_installed = any(c["model"] in inst for inst in installed)
        mode = "GPU (Full VRAM)" if fits_vram else "CPU/RAM Offload"
        score = float(c["quality"])
        if fits_vram:
            score += 15.0  # Strongly prefer GPU-resident models
        if is_installed:
            score += 5.0   # Small bonus for already-pulled models
        score += bench_bonus.get(c["model"], 0.0)

        scored.append({
            **c,
            "execution_mode": mode,
            "installed_locally": is_installed,
            "pull_command": None if is_installed else f"ollama pull {c['model']}",
            "score": round(score, 2),
        })

    scored.sort(key=lambda x: x["score"], reverse=True)
    if not scored:
        # Ultra-low memory fallback
        fallback = {"model": "llama3.2:1b", "execution_mode": "CPU/RAM Minimal", "vram_gb": 1.2, "ram_gb": 2.5, "installed_locally": False, "pull_command": "ollama pull llama3.2:1b", "score": 50.0}
        return {"task": t, "hardware": hw, "recommended": fallback, "alternatives": []}

    return {
        "task": t,
        "hardware": hw,
        "vram_budget_gb": vram_budget,
        "ram_budget_gb": ram_budget,
        "recommended": scored[0],
        "alternatives": scored[1:3],
    }


def run(
    action: str = "select",
    task: str = "chat",
    model: str = "",
    tokens_per_sec: float = 0.0,
    rating: int = 5,
) -> str:
    """
    Unified entrypoint for ROSE's SkillManager.

    Actions:
    - probe: Show detected RAM, GPU VRAM, and installed Ollama models.
    - select: Recommend the best local model for `task` (coding, reasoning, chat, vision, fast, embeddings, hardware).
    - matrix: Show recommended best model across all major task categories.
    - record_benchmark: Log real observed tokens/sec & rating to self-improve selection.
    """
    act = action.strip().lower()

    if act == "probe":
        hw = detect_hardware()
        gpu_desc = ", ".join(f"{g['name']} ({g['vram_total_gb']} GB)" for g in hw["gpus"]) or "None (CPU-only)"
        return (
            f"🖥️ **Local AI Hardware Probe ({hw['os']})**\n"
            f"• RAM: `{hw['ram_available_gb']} GB free / {hw['ram_total_gb']} GB total` ({hw['ram_used_percent']}% used)\n"
            f"• GPU / VRAM: `{gpu_desc}` (Backend: `{hw['backend']}`)\n"
            f"• CPU Threads: `{hw['cpu_cores']}`\n"
            f"• Installed Ollama Models ({len(hw['installed_ollama_models'])}): `{', '.join(hw['installed_ollama_models']) or 'None detected'}`"
        )

    if act == "select":
        res = select_best_model(task=task)
        rec = res["recommended"]
        hw = res["hardware"]
        lines = [
            f"🤖 **Best Local Model for `{res['task']}`**",
            f"• Hardware: RAM `{hw['ram_available_gb']}/{hw['ram_total_gb']} GB`, VRAM `{hw['vram_free_gb']}/{hw['vram_total_gb']} GB` (`{hw['backend']}`)",
            f"• **Selected:** `{rec['model']}` — {rec['execution_mode']} (Score: {rec['score']})",
            f"• Status: `{'Installed locally ✅' if rec['installed_locally'] else 'Run: ' + str(rec['pull_command'])}`",
        ]
        if res["alternatives"]:
            alts = ", ".join(f"`{a['model']}` ({a['execution_mode']})" for a in res["alternatives"])
            lines.append(f"• Alternatives: {alts}")
        return "\n".join(lines)

    if act == "matrix":
        hw = detect_hardware()
        lines = [
            f"📊 **Task-to-Model Selection Matrix** (RAM: `{hw['ram_total_gb']} GB` | VRAM: `{hw['vram_total_gb']} GB`)"
        ]
        for t in ("coding", "reasoning", "chat", "vision", "hardware", "fast", "embeddings"):
            rec = select_best_model(task=t, hw_override=hw)["recommended"]
            lines.append(f"• **{t:12s}** → `{rec['model']}` ({rec['execution_mode']})")
        return "\n".join(lines)

    if act == "record_benchmark":
        if not model:
            return "⚠️ Provide `model` name and `tokens_per_sec`."
        res = record_benchmark(model=model, task=task, tokens_per_sec=tokens_per_sec, rating=rating)
        return f"📈 Recorded benchmark: `{model}` on `{task}` — {tokens_per_sec} tok/s (rating {rating}/5)."

    return f"❓ Unknown model_selector action '{action}'. Use: probe, select, matrix, record_benchmark."
