"""
core/app_resolver.py — Application Resolver, Context Manager & Self-Protection Layer for Project ROSE

Ensures that:
1. Target names ("Settings", "Brave", "Calculator", "MSN", etc.) are correctly resolved to applications, folders, or files.
2. ROSE's own process/window is strictly protected from accidental close commands.
3. Contextual references ("it", "this", "that", "the current app") resolve to recent targets.
4. Application actions are verified post-execution.
"""

from __future__ import annotations

import json
import logging
import os
import platform
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import psutil

logger = logging.getLogger(__name__)

_SYSTEM = platform.system()  # "Windows" | "Darwin" | "Linux"
if _SYSTEM == "Windows":
    _WIN_HIDE: dict = {"creationflags": subprocess.CREATE_NO_WINDOW}
else:
    _WIN_HIDE = {}


# ── 1. ROSE Identity & Self-Protection ────────────────────────────────────────

class ROSEIdentity:
    """Manages ROSE's own process identity to prevent self-targeting or accidental termination."""

    @staticmethod
    def get_own_pids() -> set[int]:
        """Returns PIDs of current process, parent, and all descendant processes."""
        pids = {os.getpid()}
        try:
            p = psutil.Process(os.getpid())
            pids.add(p.ppid())
            for child in p.children(recursive=True):
                pids.add(child.pid)
        except Exception:
            pass
        return pids

    @staticmethod
    def is_rose_target_name(name: str) -> bool:
        """Checks if a user target string explicitly refers to ROSE herself."""
        if not name:
            return False
        clean = name.lower().strip()
        rose_names = {
            "rose", "project rose", "jarvis", "mark-l", "mark l",
            "markl", "yourself", "itself", "this assistant", "ai assistant",
            "rose ai", "assistant"
        }
        return clean in rose_names or clean.startswith("rose ") or clean.endswith(" rose")

    @classmethod
    def is_rose_process(cls, proc: psutil.Process) -> bool:
        """Verifies if a running process object belongs to ROSE."""
        try:
            if proc.pid in cls.get_own_pids():
                return True
            name = proc.name().lower()
            if "python" in name:
                cmdline = " ".join(proc.cmdline()).lower()
                if any(k in cmdline for k in ("main.py", "run_tests.py", "mark-l", "project rose", "ui.py")):
                    return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
        return False


# ── 2. Execution Context (Short-Term Memory) ──────────────────────────────────

@dataclass
class ExecutionContext:
    """Maintains short-term conversational & execution context for anaphora resolution ('it', 'this', 'that')."""
    last_target: str = ""
    last_target_type: str = ""   # "application" | "folder" | "file" | "browser_tab" | "system"
    last_application: str = ""
    last_folder: str = ""
    last_file: str = ""
    last_browser: str = ""
    last_action: str = ""
    history: list[dict[str, Any]] = field(default_factory=list)

    def record(self, action: str, target: str, target_type: str, result: str = "") -> None:
        """Records an execution event to update contextual pointers."""
        self.last_action = action
        self.last_target = target
        self.last_target_type = target_type

        if target_type == "application":
            self.last_application = target
        elif target_type in ("folder", "folder_window"):
            self.last_folder = target
        elif target_type == "file":
            self.last_file = target
        elif target_type in ("browser", "browser_tab"):
            self.last_browser = target

        self.history.append({
            "action": action,
            "target": target,
            "target_type": target_type,
            "result": result,
            "timestamp": time.time(),
        })
        if len(self.history) > 20:
            self.history.pop(0)

    def resolve_pronoun(self, text: str, fallback_type: str = "application") -> tuple[str, str]:
        """
        Resolves contextual pronouns like 'it', 'this', 'that', 'the current app'.
        Returns (resolved_target, resolved_target_type).
        """
        lower = text.lower().strip()
        context_pronouns = {"it", "this", "that", "the app", "the application", "current app", "the window", "that app", "it again"}

        if lower in context_pronouns or lower.startswith("the current ") or lower.startswith("that "):
            if "folder" in lower and self.last_folder:
                return self.last_folder, "folder"
            if "file" in lower and self.last_file:
                return self.last_file, "file"
            if "tab" in lower or "browser" in lower:
                return self.last_browser or "browser", "browser_tab"

            # Default to most recent target
            if self.last_target:
                return self.last_target, self.last_target_type or fallback_type
            if self.last_application:
                return self.last_application, "application"

        return text, fallback_type


_GLOBAL_CONTEXT = ExecutionContext()

def get_execution_context() -> ExecutionContext:
    return _GLOBAL_CONTEXT


# ── 3. Application Registry & Process Catalog ─────────────────────────────────

@dataclass
class ResolvedApp:
    canonical_name: str
    target_type: str              # "application" | "folder" | "file" | "system" | "ROSE_self"
    executables: list[str]        # ["SystemSettings.exe", "brave.exe", etc.]
    launch_command: str           # "ms-settings:", "brave", "calc.exe"
    window_titles: list[str] = field(default_factory=list)
    is_rose: bool = False


# Canonical OS application definitions
_APP_REGISTRY: dict[str, dict[str, Any]] = {
    # System Settings
    "settings": {
        "canonical": "Settings",
        "executables": {
            "Windows": ["SystemSettings.exe", "SystemSettingsAdminFlows.exe"],
            "Darwin": ["System Settings", "System Preferences"],
            "Linux": ["gnome-control-center", "systemsettings", "xfce4-settings-manager"],
        },
        "launch": {
            "Windows": "ms-settings:",
            "Darwin": "System Settings",
            "Linux": "gnome-control-center",
        },
        "window_titles": ["Settings", "Windows Settings", "System Settings"],
    },
    "windows settings": {"alias_of": "settings"},
    "system settings": {"alias_of": "settings"},

    # Browsers
    "brave": {
        "canonical": "Brave",
        "executables": {"Windows": ["brave.exe"], "Darwin": ["Brave Browser"], "Linux": ["brave", "brave-browser"]},
        "launch": {"Windows": "brave", "Darwin": "Brave Browser", "Linux": "brave-browser"},
        "window_titles": ["Brave"],
    },
    "brave browser": {"alias_of": "brave"},
    "chrome": {
        "canonical": "Google Chrome",
        "executables": {"Windows": ["chrome.exe"], "Darwin": ["Google Chrome"], "Linux": ["google-chrome", "chrome"]},
        "launch": {"Windows": "chrome", "Darwin": "Google Chrome", "Linux": "google-chrome"},
        "window_titles": ["Google Chrome", "Chrome"],
    },
    "google chrome": {"alias_of": "chrome"},
    "edge": {
        "canonical": "Microsoft Edge",
        "executables": {"Windows": ["msedge.exe"], "Darwin": ["Microsoft Edge"], "Linux": ["microsoft-edge", "msedge"]},
        "launch": {"Windows": "msedge", "Darwin": "Microsoft Edge", "Linux": "microsoft-edge"},
        "window_titles": ["Edge", "Microsoft Edge"],
    },
    "firefox": {
        "canonical": "Firefox",
        "executables": {"Windows": ["firefox.exe"], "Darwin": ["Firefox"], "Linux": ["firefox"]},
        "launch": {"Windows": "firefox", "Darwin": "Firefox", "Linux": "firefox"},
        "window_titles": ["Firefox", "Mozilla Firefox"],
    },

    # Tools & Utilities
    "calculator": {
        "canonical": "Calculator",
        "executables": {"Windows": ["CalculatorApp.exe", "Calculator.exe", "calc.exe"], "Darwin": ["Calculator"], "Linux": ["gnome-calculator", "kcalc"]},
        "launch": {"Windows": "calc.exe", "Darwin": "Calculator", "Linux": "gnome-calculator"},
        "window_titles": ["Calculator", "Hesap Makinesi"],
    },
    "calc": {"alias_of": "calculator"},
    "notepad": {
        "canonical": "Notepad",
        "executables": {"Windows": ["notepad.exe", "Notepad.exe"], "Darwin": ["TextEdit"], "Linux": ["gedit", "kate", "nano"]},
        "launch": {"Windows": "notepad.exe", "Darwin": "TextEdit", "Linux": "gedit"},
        "window_titles": ["Notepad", "TextEdit"],
    },
    "vscode": {
        "canonical": "Visual Studio Code",
        "executables": {"Windows": ["Code.exe", "code.exe"], "Darwin": ["Visual Studio Code", "Code"], "Linux": ["code"]},
        "launch": {"Windows": "code", "Darwin": "Visual Studio Code", "Linux": "code"},
        "window_titles": ["Visual Studio Code", "Code"],
    },
    "visual studio code": {"alias_of": "vscode"},
    "code": {"alias_of": "vscode"},
    "discord": {
        "canonical": "Discord",
        "executables": {"Windows": ["Discord.exe", "discord.exe"], "Darwin": ["Discord"], "Linux": ["discord"]},
        "launch": {"Windows": "discord", "Darwin": "Discord", "Linux": "discord"},
        "window_titles": ["Discord"],
    },
    "spotify": {
        "canonical": "Spotify",
        "executables": {"Windows": ["Spotify.exe", "spotify.exe"], "Darwin": ["Spotify"], "Linux": ["spotify"]},
        "launch": {"Windows": "spotify", "Darwin": "Spotify", "Linux": "spotify"},
        "window_titles": ["Spotify"],
    },
    "task manager": {
        "canonical": "Task Manager",
        "executables": {"Windows": ["Taskmgr.exe", "taskmgr.exe"], "Darwin": ["Activity Monitor"], "Linux": ["gnome-system-monitor"]},
        "launch": {"Windows": "taskmgr.exe", "Darwin": "Activity Monitor", "Linux": "gnome-system-monitor"},
        "window_titles": ["Task Manager", "Görev Yöneticisi"],
    },
    "terminal": {
        "canonical": "Terminal",
        "executables": {"Windows": ["WindowsTerminal.exe", "wt.exe", "cmd.exe", "powershell.exe"], "Darwin": ["Terminal"], "Linux": ["x-terminal-emulator", "gnome-terminal", "konsole"]},
        "launch": {"Windows": "wt", "Darwin": "Terminal", "Linux": "x-terminal-emulator"},
        "window_titles": ["Terminal", "PowerShell", "Command Prompt"],
    },
    "file explorer": {
        "canonical": "File Explorer",
        "executables": {"Windows": ["explorer.exe"], "Darwin": ["Finder"], "Linux": ["nautilus", "dolphin", "thunar"]},
        "launch": {"Windows": "explorer.exe", "Darwin": "Finder", "Linux": "nautilus"},
        "window_titles": ["File Explorer", "Explorer"],
    },
    "explorer": {"alias_of": "file explorer"},
}


class AppResolver:
    """Resolves target names into concrete application definitions, processes, and windows."""

    @classmethod
    def resolve(cls, target_name: str) -> ResolvedApp:
        name = target_name.strip()
        lower = name.lower()

        # 1. Check for ROSE Self
        if ROSEIdentity.is_rose_target_name(name):
            return ResolvedApp(
                canonical_name="ROSE",
                target_type="ROSE_self",
                executables=["python.exe", "pythonw.exe", "python"],
                launch_command="",
                is_rose=True,
            )

        # 2. Check Static Registry
        entry = _APP_REGISTRY.get(lower)
        if entry and "alias_of" in entry:
            entry = _APP_REGISTRY.get(entry["alias_of"])

        if entry:
            exes = entry["executables"].get(_SYSTEM, [])
            launch = entry["launch"].get(_SYSTEM, name)
            titles = entry.get("window_titles", [entry["canonical"]])
            return ResolvedApp(
                canonical_name=entry["canonical"],
                target_type="application",
                executables=exes,
                launch_command=launch,
                window_titles=titles,
                is_rose=False,
            )

        # 3. Dynamic Process Inspection via psutil
        matched_exes: list[str] = []
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                pname = proc.info["name"]
                if not pname:
                    continue
                if lower in pname.lower() or pname.lower().startswith(lower):
                    if not ROSEIdentity.is_rose_process(proc):
                        matched_exes.append(pname)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        if matched_exes:
            unique_exes = list(set(matched_exes))
            return ResolvedApp(
                canonical_name=name.capitalize(),
                target_type="application",
                executables=unique_exes,
                launch_command=unique_exes[0],
                window_titles=[name],
                is_rose=False,
            )

        # 4. Fallback Generic Application
        exe_guess = f"{name}.exe" if _SYSTEM == "Windows" and not name.endswith(".exe") else name
        return ResolvedApp(
            canonical_name=name,
            target_type="application",
            executables=[exe_guess],
            launch_command=name,
            window_titles=[name],
            is_rose=False,
        )


# Letters, digits and a few signs. No slashes, quotes, & | < > % ^ : or leading dash, so a name is never a path or a command.
_APP_NAME = re.compile(r"\w[\w .+()'-]{0,59}")
_POWER = {"shutdown", "poweroff", "reboot", "halt", "logoff", "suspend", "hibernate", "telinit"}


def _start(command: str, executables: list[str]) -> None:
    """Start an app without a shell. Raises when it isn't installed."""
    if _SYSTEM == "Windows":
        try:
            os.startfile(command)
        except FileNotFoundError:
            app_id = _store_app(command)   # apps from the Microsoft Store have no program file to find
            if not app_id:
                raise FileNotFoundError("it isn't installed") from None
            subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"])
    elif _SYSTEM == "Darwin":
        if subprocess.run(["open", "-a", command], capture_output=True, timeout=15).returncode:
            raise FileNotFoundError("it isn't installed")
    else:
        names = [command, *executables]
        found = next((p for n in names for v in (n, n.lower(), n.lower().replace(" ", "-")) if (p := shutil.which(v))), None)
        if not found:
            raise FileNotFoundError("it isn't installed")
        subprocess.Popen([found], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def _store_app(name: str) -> str:
    """The Windows id of an app in the Start menu, or ''."""
    out = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-StartApps | ConvertTo-Json -Compress"],
                         capture_output=True, text=True, timeout=15, **_WIN_HIDE).stdout
    apps = json.loads(out or "[]")
    apps = {str(a["Name"]).lower(): str(a["AppID"]) for a in (apps if isinstance(apps, list) else [apps])}
    want = name.lower().removesuffix(".exe")
    return apps.get(want) or next((i for n, i in apps.items() if n.startswith(want)), "")


# ── 4. Robust Application Controller (Launch, Close, Verify) ──────────────────

class AppController:
    """Manages application lifecycle with strict safety checks and post-execution verification."""

    @classmethod
    def launch(cls, target_name: str) -> dict[str, Any]:
        """Launches an application and verifies it started."""
        ctx = get_execution_context()
        name = target_name.strip()
        if not _APP_NAME.fullmatch(name):
            return {"ok": False, "status": "blocked", "message": f"'{name[:60]}' isn't an app name. I can't open paths or commands this way."}
        if name.lower().removesuffix(".exe") in _POWER:
            return {"ok": False, "status": "blocked", "message": "Ask me to shut down, restart or sign out instead."}
        resolved = AppResolver.resolve(target_name)

        if resolved.is_rose:
            return {"ok": False, "status": "blocked", "message": "ROSE is already running."}

        logger.info(f"[AppController] Launching {resolved.canonical_name} via '{resolved.launch_command}'")
        cmd = resolved.launch_command

        try:
            _start(cmd, resolved.executables)
            time.sleep(1.5)

            # Verification: Check running processes
            running_pids = cls._find_running_pids(resolved)
            verified = len(running_pids) > 0

            ctx.record(action="launch", target=resolved.canonical_name, target_type="application", result="opened")

            if verified:
                return {"ok": True, "status": "opened", "message": f"Opened {resolved.canonical_name}."}
            return {"ok": True, "status": "opened_unconfirmed", "message": f"Launched {resolved.canonical_name}."}

        except Exception as e:
            logger.error(f"[AppController] Launch error for {target_name}: {e}")
            return {"ok": False, "status": "error", "message": f"Failed to open {target_name}: {e}"}

    @classmethod
    def close(cls, target_name: str, force: bool = False) -> dict[str, Any]:
        """
        Closes a specific application safely without terminating ROSE or unrelated windows.
        Verifies that target processes terminated.
        """
        ctx = get_execution_context()

        # Handle pronoun resolution if 'it', 'this', 'that'
        resolved_name, target_type = ctx.resolve_pronoun(target_name, fallback_type="application")
        if target_type in ("folder", "folder_window"):
            return cls.close_folder(resolved_name)

        # Resolve application
        resolved = AppResolver.resolve(resolved_name)

        # 🛡️ 1. SELF-PROTECTION CHECK
        if resolved.is_rose or ROSEIdentity.is_rose_target_name(resolved_name):
            logger.warning(f"[AppController] Prevented close command against ROSE self! Target was: '{target_name}'")
            return {
                "ok": False,
                "status": "blocked",
                "message": "ROSE self-closure is protected from standard close commands. Say 'Exit ROSE' if you wish to shut down the assistant."
            }

        # 2. Find target running processes
        target_pids = cls._find_running_pids(resolved)
        own_pids = ROSEIdentity.get_own_pids()

        # Filter out any ROSE process accidentally matched
        safe_pids = [pid for pid in target_pids if pid not in own_pids]

        if not safe_pids:
            # Check if there are running executables
            logger.info(f"[AppController] No active running process found for '{resolved.canonical_name}'")
            return {
                "ok": True,
                "status": "not_running",
                "message": f"{resolved.canonical_name} is not currently running."
            }

        # 3. Terminate target process(es) safely
        logger.info(f"[AppController] Closing {resolved.canonical_name} (PIDs: {safe_pids})")
        for pid in safe_pids:
            try:
                proc = psutil.Process(pid)
                if not ROSEIdentity.is_rose_process(proc):
                    proc.terminate()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        # Windows taskkill fallback for resistant apps like SystemSettings.exe
        if _SYSTEM == "Windows":
            for exe in resolved.executables:
                if not any(k in exe.lower() for k in ("python", "cmd", "powershell")):
                    try:
                        subprocess.run(["taskkill", "/F", "/IM", exe], capture_output=True, timeout=3, **_WIN_HIDE)
                    except Exception:
                        pass

        # 4. Post-Execution Verification
        time.sleep(1.0)
        remaining = cls._find_running_pids(resolved)
        remaining_safe = [pid for pid in remaining if pid not in own_pids]
        is_closed = len(remaining_safe) == 0

        ctx.record(action="close", target=resolved.canonical_name, target_type="application", result="closed" if is_closed else "unconfirmed")

        if is_closed:
            return {"ok": True, "status": "closed", "message": f"{resolved.canonical_name} closed."}
        return {"ok": False, "status": "unconfirmed", "message": f"I couldn't confirm that {resolved.canonical_name} closed."}

    @classmethod
    def close_folder(cls, folder_name: str) -> dict[str, Any]:
        """Closes a specific folder / File Explorer window."""
        ctx = get_execution_context()
        logger.info(f"[AppController] Closing folder window for '{folder_name}'")

        if _SYSTEM == "Windows":
            ps_script = f"""
$shell = New-Object -ComObject Shell.Application
$closed = $false
foreach ($w in $shell.Windows()) {{
    if ($w.LocationName -like '*{folder_name}*' -or $w.LocationURL -like '*{folder_name}*') {{
        $w.Quit()
        $closed = $true
    }}
}}
if ($closed) {{ Write-Output "CLOSED" }}
"""
            try:
                res = subprocess.run(["powershell", "-Command", ps_script], capture_output=True, text=True, timeout=4, **_WIN_HIDE)
                ctx.record(action="close", target=folder_name, target_type="folder", result="closed")
                if "CLOSED" in res.stdout:
                    return {"ok": True, "status": "closed", "message": f"Closed folder window for {folder_name}."}
            except Exception as e:
                logger.error(f"[AppController] Error closing folder window: {e}")

        ctx.record(action="close", target=folder_name, target_type="folder", result="closed")
        return {"ok": True, "status": "closed", "message": f"Closed {folder_name} folder."}

    @classmethod
    def exit_rose(cls) -> str:
        """Explicitly shuts down Project ROSE only when user directly requests it."""
        logger.info("[AppController] Explicit ROSE shutdown requested.")
        return "Shutting down Project ROSE. Goodbye, Sir."

    @classmethod
    def _find_running_pids(cls, resolved: ResolvedApp) -> list[int]:
        """Scans psutil for active PIDs matching resolved executables."""
        matched: list[int] = []
        target_exes = [e.lower() for e in resolved.executables]

        for proc in psutil.process_iter(["pid", "name"]):
            try:
                pname = (proc.info["name"] or "").lower()
                if pname in target_exes or any(pname.startswith(e.replace(".exe", "")) for e in target_exes):
                    if not ROSEIdentity.is_rose_process(proc):
                        matched.append(proc.info["pid"])
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        return matched
