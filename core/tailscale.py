"""
core/tailscale.py — reach ROSE away from home through the user's own Tailscale network.

Uses `tailscale serve`, which gives the dashboard a real certificate and an address
only the user's own signed-in devices can open. ROSE keeps listening on this computer
only, and a new device still has to be paired. Funnel, which would publish it to the
whole internet, is never used.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

DOWNLOAD = "https://tailscale.com/download"
_USUAL = {"darwin": "/Applications/Tailscale.app/Contents/MacOS/Tailscale", "win32": r"C:\Program Files\Tailscale\tailscale.exe"}


def _program() -> str | None:
    usual = _USUAL.get(sys.platform, "")
    return shutil.which("tailscale") or (usual if usual and Path(usual).exists() else None)


def _run(*args: str, timeout: float = 10) -> tuple[int, str]:
    program = _program()
    if not program:
        return 127, ""
    flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    try:
        done = subprocess.run([program, *args], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, **flags)
        return done.returncode, done.stdout + (done.stderr if done.returncode else "")
    except subprocess.TimeoutExpired as e:   # it waits while the user still has to allow something in a browser
        parts = (e.stdout, e.stderr)
        return 124, "".join(p.decode(errors="replace") if isinstance(p, bytes) else p or "" for p in parts)
    except OSError as e:
        return 126, str(e)


def _json(*args: str) -> dict[str, Any]:
    code, out = _run(*args)
    try:
        data = json.loads(out) if code == 0 else {}
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def _served(port: int) -> tuple[bool, bool]:
    """(ROSE is shared, something else already uses the address)"""
    targets = [handler.get("Proxy", "other") for site, web in (_json("serve", "status", "--json").get("Web") or {}).items()
               if site.endswith(":443") for handler in (web.get("Handlers") or {}).values()]
    ours = [t for t in targets if re.fullmatch(rf"https?://(127\.0\.0\.1|localhost):{port}/?", t)]
    return bool(ours), len(targets) > len(ours)


def status(port: int) -> dict[str, Any]:
    if not _program():
        return {"state": "missing", "on": False, "url": "", "message": f"Install Tailscale from {DOWNLOAD} on this computer and your phone, then sign in on both."}
    info = _json("status", "--json")
    name = str((info.get("Self") or {}).get("DNSName") or "").rstrip(".")
    if info.get("BackendState") != "Running" or not name:
        return {"state": "signed_out", "on": False, "url": "", "message": "Open Tailscale on this computer and sign in."}
    on = _served(port)[0]
    return {"state": "ready", "on": on, "url": f"https://{name}", "message": f"On at https://{name}" if on else "Ready to turn on."}


def enable(port: int) -> dict[str, Any]:
    now = status(port)
    if now["state"] != "ready" or now["on"]:
        return now
    if _served(port)[1]:
        raise RuntimeError("Tailscale already shares something else at this computer's address. Turn that off first with: tailscale serve reset")
    code, out = _run("serve", "--bg", str(port), timeout=25)
    now = status(port)
    if now["on"]:
        return now
    link = re.search(r"https://login\.tailscale\.com/\S+", out)
    if link:
        return {**now, "allow_url": link[0], "message": "Allow HTTPS for your Tailscale network on this page, then try again."}
    if "denied" in out.lower() or "operator" in out.lower():
        raise RuntimeError("Tailscale needs permission. Run this once, then try again: sudo tailscale set --operator=$USER")
    raise RuntimeError(f"Tailscale could not share ROSE: {out.strip()[-300:] or f'error {code}'}")


def disable(port: int) -> dict[str, Any]:
    if _served(port)[0]:
        _run("serve", "--https=443", "off")
    return status(port)
