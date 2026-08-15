"""
ROSE Platform Capability Detector
===================================
Runs once at startup.  Probes installed tools, reachable services, and
hardware to build a CapabilityMap used by ROSE Core and the Skill Registry.

Usage:
    from platform.capability import CapabilityMap, check_capabilities, print_report
    caps = check_capabilities()
    print_report(caps)
    if caps["ollama"]:
        ...
"""
from __future__ import annotations

import json
import shutil
import socket
import subprocess
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional


@dataclass
class CapabilityMap:
    # ── OS ──────────────────────────────────────────────────────────────────
    os:          str  = ""    # windows | linux | macos
    os_version:  str  = ""
    cpu_name:    str  = ""
    ram_gb:      int  = 0
    gpu_name:    str  = ""
    gpu_vram_gb: float = 0.0

    # ── Core voice pipeline ─────────────────────────────────────────────────
    microphone:  bool = False
    camera:      bool = False
    ollama:      bool = False
    whisper:     bool = False
    kokoro:      bool = False

    # ── Platform features ────────────────────────────────────────────────────
    volume_ctrl:  bool = False
    brightness:   bool = False
    window_mgmt:  bool = False
    power_ctrl:   bool = False
    startup_reg:  bool = False
    gpu_monitor:  bool = False

    # ── Connectivity & tools ─────────────────────────────────────────────────
    internet:        bool = False
    git:             bool = False
    browser:         bool = False
    home_assistant:  bool = False
    obsidian_vault:  bool = False
    mcp_servers:     bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _probe_internet(timeout: int = 3) -> bool:
    try:
        socket.setdefaulttimeout(timeout)
        socket.socket(socket.AF_INET, socket.SOCK_STREAM).connect(("8.8.8.8", 53))
        return True
    except Exception:
        return False


def _probe_ollama() -> bool:
    try:
        import requests
        r = requests.get("http://localhost:11434/api/tags", timeout=3)
        return r.status_code == 200
    except Exception:
        return False


def _probe_microphone() -> bool:
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        return any(d["max_input_channels"] > 0 for d in devices)
    except Exception:
        return False


def _probe_camera() -> bool:
    try:
        import cv2
        cap = cv2.VideoCapture(0)
        ok = cap.isOpened()
        cap.release()
        return ok
    except Exception:
        return False


def _probe_whisper() -> bool:
    try:
        from faster_whisper import WhisperModel  # noqa: F401
        return True
    except Exception:
        return False


def _probe_kokoro() -> bool:
    try:
        from kokoro import KPipeline  # noqa: F401
        return True
    except Exception:
        return False


def _get_hardware_info() -> tuple[str, str, int, str, float]:
    """Returns (os_name, os_version, ram_gb, gpu_name, gpu_vram_gb)."""
    os_name = sys.platform
    os_version = ""
    ram_gb = 0
    gpu_name = ""
    gpu_vram = 0.0

    try:
        import platform as _plat
        os_version = _plat.version()
    except Exception:
        pass

    try:
        import psutil
        ram_gb = int(psutil.virtual_memory().total / 1e9)
    except Exception:
        pass

    try:
        import torch
        if torch.cuda.is_available():
            gpu_name  = torch.cuda.get_device_name(0)
            gpu_vram  = round(torch.cuda.get_device_properties(0).total_memory / 1e9, 1)
    except Exception:
        pass

    return os_name, os_version, ram_gb, gpu_name, gpu_vram


def _probe_obsidian() -> bool:
    base = Path(__file__).resolve().parent.parent
    if (base / "obsidian_vault").exists():
        return True
    docs = Path.home() / "Documents" / "Obsidian Vault"
    return docs.exists()


def _probe_ha() -> bool:
    try:
        import requests
        from core.llm_client import _load_config  # type: ignore
        cfg = _load_config() if callable(_load_config) else {}
        ha_url = cfg.get("home_assistant_url", "http://localhost:8123")
        r = requests.get(f"{ha_url}/api/", timeout=2)
        return r.status_code == 200
    except Exception:
        return False


def check_capabilities() -> CapabilityMap:
    """Run all probes and return a CapabilityMap."""
    caps = CapabilityMap()

    os_name, os_version, ram_gb, gpu_name, gpu_vram = _get_hardware_info()
    caps.os         = {"win32": "windows", "linux": "linux", "darwin": "macos"}.get(os_name, os_name)
    caps.os_version = os_version
    caps.ram_gb     = ram_gb
    caps.gpu_name   = gpu_name
    caps.gpu_vram_gb = gpu_vram

    # CPU name
    try:
        import cpuinfo
        caps.cpu_name = cpuinfo.get_cpu_info().get("brand_raw", "")
    except Exception:
        pass
    if not caps.cpu_name:
        try:
            import platform as _plat
            caps.cpu_name = _plat.processor() or _plat.machine()
        except Exception:
            pass

    caps.microphone = _probe_microphone()
    caps.camera     = _probe_camera()
    caps.ollama     = _probe_ollama()
    caps.whisper    = _probe_whisper()
    caps.kokoro     = _probe_kokoro()
    caps.internet   = _probe_internet()
    caps.git        = bool(shutil.which("git"))
    caps.obsidian_vault = _probe_obsidian()
    caps.home_assistant = _probe_ha()

    # Platform features
    if caps.os == "windows":
        caps.volume_ctrl  = True
        caps.brightness   = True
        caps.window_mgmt  = True
        caps.power_ctrl   = True
        caps.startup_reg  = True
    elif caps.os == "linux":
        caps.volume_ctrl  = bool(shutil.which("amixer") or shutil.which("pactl"))
        caps.brightness   = bool(shutil.which("brightnessctl") or shutil.which("xbacklight"))
        caps.window_mgmt  = bool(shutil.which("wmctrl") or shutil.which("xdotool"))
        caps.power_ctrl   = bool(shutil.which("systemctl"))
        caps.startup_reg  = True  # XDG autostart always works
    elif caps.os == "macos":
        caps.volume_ctrl  = True  # osascript always available
        caps.brightness   = bool(shutil.which("brightness"))
        caps.window_mgmt  = True  # pyautogui + osascript
        caps.power_ctrl   = True
        caps.startup_reg  = True  # launchd always available

    caps.gpu_monitor = bool(gpu_name) or bool(shutil.which("nvidia-smi"))

    # Browser detection
    for b in ["chrome", "google-chrome", "firefox", "msedge", "edge", "brave", "safari"]:
        if shutil.which(b):
            caps.browser = True
            break

    return caps


def print_report(caps: CapabilityMap) -> None:
    """Print a colourised system check report to stdout."""
    def _row(label: str, ok: bool, extra: str = "") -> str:
        icon  = "✓" if ok else "○"
        extra = f"  ({extra})" if extra else ""
        return f"  {icon} {label}{extra}"

    lines = [
        "═" * 44,
        "  ROSE SYSTEM CHECK",
        "═" * 44,
        f"  OS:  {caps.os.upper()} {caps.os_version[:30]}",
        f"  CPU: {caps.cpu_name[:38]}",
        f"  RAM: {caps.ram_gb} GB",
        f"  GPU: {caps.gpu_name or 'None detected'}",
        "",
        "  VOICE PIPELINE",
        _row("Microphone",         caps.microphone),
        _row("Camera",             caps.camera),
        _row("Local LLM (Ollama)", caps.ollama, "http://localhost:11434"),
        _row("STT (Whisper)",      caps.whisper),
        _row("TTS (Kokoro)",       caps.kokoro),
        "",
        "  PLATFORM",
        _row("Volume control",     caps.volume_ctrl),
        _row("Brightness control", caps.brightness),
        _row("Window management",  caps.window_mgmt),
        _row("Power control",      caps.power_ctrl),
        _row("Startup registration", caps.startup_reg),
        _row("GPU monitoring",     caps.gpu_monitor),
        "",
        "  CONNECTIVITY & TOOLS",
        _row("Internet",           caps.internet),
        _row("Git",                caps.git),
        _row("Browser",            caps.browser),
        _row("Home Assistant",     caps.home_assistant),
        _row("Obsidian vault",     caps.obsidian_vault),
        "═" * 44,
    ]
    print("\n".join(lines))


# Module-level singleton (computed once, cached)
_CAPS: Optional[CapabilityMap] = None


def get_capabilities() -> CapabilityMap:
    """Return the cached CapabilityMap, computing it on first call."""
    global _CAPS
    if _CAPS is None:
        _CAPS = check_capabilities()
    return _CAPS
