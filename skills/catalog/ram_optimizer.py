"""
skills/catalog/ram_optimizer.py — RAM Optimization, Task Priority & 90% Kill-Decision Skill

Monitors live host RAM, prioritizes which queued tasks should run first based on available
memory headroom, and generates a safe process kill plan when RAM crosses 90% (protecting
OS-critical and ROSE processes). Actual process termination is Tier 2 gated via SecurityBroker.

Security Tiers:
- Tier 0: analyze, prioritize, kill_plan (read-only)
- Tier 2: kill (terminates a PID — requires SecurityBroker approval & honors dry_run)
"""

from __future__ import annotations

import json
import os
from typing import Any

import psutil

SKILL_META = {
    "name": "ram_optimizer",
    "description": (
        "Analyze live RAM usage, decide which tasks to run first based on memory headroom, "
        "and recommend safe processes to terminate when RAM >= 90%."
    ),
    "version": "1.0.0",
    "author": "ROSE",
    "tags": ["ram", "memory", "optimization", "scheduler", "system", "performance"],
    "tier": 0,
}

# Processes that must NEVER be recommended for termination or killed
PROTECTED_PROCESS_NAMES: set[str] = {
    "system",
    "system idle process",
    "registry",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "winlogon.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "dwm.exe",
    "explorer.exe",
    "memory compression",
    "memcompression",
    "msmpeng.exe",
    "antimalware service executable",
    "systemd",
    "init",
    "kthreadd",
    "launchd",
    "kernel_task",
    "windowserver",
    "sshd",
}

# Heuristic memory footprints (MB) & default priorities for common ROSE/dev tasks
DEFAULT_TASK_PROFILES: dict[str, dict[str, int]] = {
    "chat": {"ram_mb": 300, "priority": 10},
    "voice": {"ram_mb": 600, "priority": 10},
    "whisper": {"ram_mb": 1200, "priority": 9},
    "tts": {"ram_mb": 500, "priority": 9},
    "ollama": {"ram_mb": 4500, "priority": 8},
    "coding": {"ram_mb": 3500, "priority": 8},
    "browser": {"ram_mb": 1500, "priority": 6},
    "rag_index": {"ram_mb": 1800, "priority": 5},
    "image_gen": {"ram_mb": 6000, "priority": 4},
    "backup": {"ram_mb": 400, "priority": 3},
}


def get_ram_snapshot() -> dict[str, Any]:
    """Return current RAM and swap telemetry (Tier 0)."""
    vm = psutil.virtual_memory()
    sw = psutil.swap_memory()
    return {
        "total_gb": round(vm.total / (1024**3), 2),
        "available_gb": round(vm.available / (1024**3), 2),
        "used_gb": round(vm.used / (1024**3), 2),
        "percent": round(vm.percent, 1),
        "swap_percent": round(sw.percent, 1),
        "pressure": (
            "CRITICAL" if vm.percent >= 90 else
            "HIGH" if vm.percent >= 80 else
            "MODERATE" if vm.percent >= 65 else
            "HEALTHY"
        ),
    }


def _is_protected(pid: int, name: str) -> bool:
    if pid <= 4 or pid == os.getpid() or pid == os.getppid():
        return True
    return name.strip().lower() in PROTECTED_PROCESS_NAMES


def build_kill_plan(threshold_percent: float = 90.0, top_n: int = 8) -> dict[str, Any]:
    """
    Identify safe kill candidates ranked by reclaimable RAM (Tier 0).
    Flags whether emergency relief is triggered (RAM >= threshold_percent).
    """
    snap = get_ram_snapshot()
    candidates: list[dict[str, Any]] = []
    protected_top: list[dict[str, Any]] = []

    for proc in psutil.process_iter(["pid", "name", "memory_info", "status"]):
        try:
            info = proc.info
            pid = int(info["pid"])
            name = str(info.get("name") or "unknown")
            mem_info = info.get("memory_info")
            rss_mb = round((mem_info.rss if mem_info else 0) / (1024**2), 1)
            if rss_mb < 25:
                continue

            entry = {
                "pid": pid,
                "name": name,
                "ram_mb": rss_mb,
                "status": info.get("status", "unknown"),
            }
            if _is_protected(pid, name):
                protected_top.append(entry)
            else:
                # Score safety: browsers/electron/idle helpers are safer to restart than IDEs/databases
                n_low = name.lower()
                if any(k in n_low for k in ("chrome", "msedge", "brave", "firefox", "electron", "discord", "slack", "teams", "spotify")):
                    entry["impact"] = "LOW (restartable app)"
                    entry["kill_score"] = rss_mb * 1.2
                elif any(k in n_low for k in ("python", "node", "java", "ollama")):
                    entry["impact"] = "MEDIUM (active runtime/worker — verify before killing)"
                    entry["kill_score"] = rss_mb * 0.85
                else:
                    entry["impact"] = "MEDIUM"
                    entry["kill_score"] = rss_mb
                candidates.append(entry)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue

    candidates.sort(key=lambda x: x["kill_score"], reverse=True)
    protected_top.sort(key=lambda x: x["ram_mb"], reverse=True)

    triggered = snap["percent"] >= threshold_percent
    reclaim_needed_mb = 0.0
    if triggered:
        # Target bringing RAM down to 78%
        target_free_pct = max(0.0, snap["percent"] - 78.0)
        reclaim_needed_mb = round((target_free_pct / 100.0) * snap["total_gb"] * 1024, 1)

    recommended_kills: list[dict[str, Any]] = []
    reclaimed = 0.0
    for c in candidates[:top_n]:
        recommended_kills.append(c)
        reclaimed += c["ram_mb"]
        if triggered and reclaim_needed_mb > 0 and reclaimed >= reclaim_needed_mb:
            break

    return {
        "ram": snap,
        "threshold_percent": threshold_percent,
        "emergency_triggered": triggered,
        "reclaim_needed_mb": reclaim_needed_mb,
        "recommended_kills": recommended_kills,
        "protected_heavy_processes": protected_top[:5],
    }


def prioritize_tasks(
    tasks: list[dict[str, Any] | str],
    available_ram_mb: float | None = None,
) -> dict[str, Any]:
    """
    Decide which task to execute first given available RAM headroom (Tier 0).

    Each task can be a string (e.g. 'ollama', 'backup') or dict:
      {"name": "rag_index", "ram_mb": 1800, "priority": 7}
    """
    snap = get_ram_snapshot()
    avail_mb = available_ram_mb if available_ram_mb is not None else round(snap["available_gb"] * 1024, 1)
    # Keep 15% safety buffer so OS never hits 90%+
    safe_budget_mb = max(256.0, round(avail_mb * 0.85, 1))

    normalized: list[dict[str, Any]] = []
    for item in tasks:
        if isinstance(item, str):
            key = item.strip().lower()
            prof = DEFAULT_TASK_PROFILES.get(key, {"ram_mb": 500, "priority": 5})
            normalized.append({"name": item.strip(), "ram_mb": prof["ram_mb"], "priority": prof["priority"]})
        elif isinstance(item, dict):
            name = str(item.get("name", "unnamed_task"))
            prof = DEFAULT_TASK_PROFILES.get(name.lower(), {"ram_mb": 500, "priority": 5})
            normalized.append({
                "name": name,
                "ram_mb": float(item.get("ram_mb", prof["ram_mb"])),
                "priority": int(item.get("priority", prof["priority"])),
            })

    # Score: high priority & fits comfortably inside safe budget goes first
    run_now: list[dict[str, Any]] = []
    defer_or_free_ram: list[dict[str, Any]] = []

    for t in normalized:
        fits = t["ram_mb"] <= safe_budget_mb
        # Efficiency score favors higher priority and lower memory footprint when RAM is tight
        t["fits_budget"] = fits
        t["score"] = round(t["priority"] * 10 - (t["ram_mb"] / max(safe_budget_mb, 1.0)) * 15, 2)
        if fits:
            run_now.append(t)
        else:
            defer_or_free_ram.append(t)

    run_now.sort(key=lambda x: x["score"], reverse=True)
    defer_or_free_ram.sort(key=lambda x: (-x["priority"], x["ram_mb"]))

    return {
        "ram": snap,
        "safe_budget_mb": safe_budget_mb,
        "execution_order": run_now,
        "deferred_needs_ram": defer_or_free_ram,
    }


def kill_process(pid: int, dry_run: bool = True) -> dict[str, Any]:
    """
    Safely terminate a non-protected process (Tier 2).
    Honors dry_run=True by default and enforces SecurityBroker confirmation.
    """
    try:
        proc = psutil.Process(pid)
        name = proc.name()
        rss_mb = round(proc.memory_info().rss / (1024**2), 1)
    except psutil.NoSuchProcess:
        return {"ok": False, "error": f"PID {pid} does not exist."}
    except psutil.AccessDenied:
        return {"ok": False, "error": f"Access denied inspecting PID {pid}."}

    if _is_protected(pid, name):
        return {
            "ok": False,
            "blocked": True,
            "error": f"Refused: '{name}' (PID {pid}) is a protected OS/ROSE process.",
        }

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "tier": 2,
            "would_kill": {"pid": pid, "name": name, "reclaim_mb": rss_mb},
            "message": f"[DRY RUN] Would terminate '{name}' (PID {pid}) to free ~{rss_mb} MB RAM.",
        }

    from actions.security_broker import get_security_broker

    def _exec_kill() -> dict[str, Any]:
        try:
            proc.terminate()
            proc.wait(timeout=3)
            return {"ok": True, "killed": {"pid": pid, "name": name, "freed_mb": rss_mb}}
        except Exception as e:
            return {"ok": False, "error": f"Failed to terminate PID {pid}: {e}"}

    broker = get_security_broker()
    return broker.request_execution(
        tool_name="ram_kill_process",
        description=f"Terminate process '{name}' (PID {pid}) to reclaim ~{rss_mb} MB RAM",
        parameters={"pid": pid, "name": name, "reclaim_mb": rss_mb},
        execute_fn=_exec_kill,
        dry_run=dry_run,
    )


def run(
    action: str = "analyze",
    tasks: list[dict[str, Any] | str] | None = None,
    threshold_percent: float = 90.0,
    pid: int | None = None,
    dry_run: bool = True,
) -> str:
    """
    Unified entrypoint for ROSE's SkillManager.

    Actions:
    - analyze: Live RAM pressure report + top kill candidates if >= 90%.
    - prioritize: Rank which queued tasks to execute first given current RAM.
    - kill_plan: Show ranked safe-to-kill processes and protected processes.
    - kill: Terminate a specific PID (Tier 2 gated, dry_run=True default).
    """
    act = action.strip().lower()

    if act in ("analyze", "kill_plan"):
        plan = build_kill_plan(threshold_percent=threshold_percent)
        ram = plan["ram"]
        lines = [
            f"🧠 **RAM Optimizer Report ({ram['pressure']})**",
            f"• Used: `{ram['used_gb']} / {ram['total_gb']} GB` (**{ram['percent']}%**) | Available: `{ram['available_gb']} GB` | Swap: `{ram['swap_percent']}%`",
            f"• 90% Kill Trigger: `{'ACTIVE — free ~' + str(plan['reclaim_needed_mb']) + ' MB' if plan['emergency_triggered'] else 'Standby (below ' + str(threshold_percent) + '%)'}`",
            "",
            "🎯 **Top Safe Kill Candidates (Ranked):**",
        ]
        for c in plan["recommended_kills"][:6]:
            lines.append(f"  - PID `{c['pid']}` **{c['name']}** — `{c['ram_mb']} MB` ({c['impact']})")
        if not plan["recommended_kills"]:
            lines.append("  *(No heavy non-protected processes found.)*")
        return "\n".join(lines)

    if act == "prioritize":
        sample_tasks = tasks or ["voice", "coding", "rag_index", "image_gen", "backup"]
        res = prioritize_tasks(sample_tasks)
        lines = [
            f"📋 **RAM-Aware Task Priority Plan** (Safe Budget: `{res['safe_budget_mb']} MB`, RAM: `{res['ram']['percent']}%`)",
            "• **Run First (Fits in RAM):**",
        ]
        for idx, t in enumerate(res["execution_order"], 1):
            lines.append(f"  {idx}. **{t['name']}** (~{t['ram_mb']} MB, priority {t['priority']}, score {t['score']})")
        if res["deferred_needs_ram"]:
            lines.append("• **Defer Until RAM Freed:**")
            for t in res["deferred_needs_ram"]:
                lines.append(f"  - **{t['name']}** (~{t['ram_mb']} MB, priority {t['priority']})")
        return "\n".join(lines)

    if act == "kill":
        if pid is None:
            return "⚠️ Provide `pid` (integer) to terminate."
        return json.dumps(kill_process(int(pid), dry_run=dry_run), indent=2)

    return f"❓ Unknown RAM optimizer action '{action}'. Use: analyze, prioritize, kill_plan, kill."
