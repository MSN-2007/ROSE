"""
actions/startup_manager.py — ROSE OS Startup Registration

Enables auto-starting Project ROSE on computer boot across Windows, macOS, and Linux.
"""

from __future__ import annotations

import logging
import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_OS = platform.system()
BASE_DIR = Path(__file__).resolve().parent.parent


class StartupManager:
    """Manages OS startup / autostart configuration."""

    REG_APP_NAME = "ProjectROSE"

    def __init__(self) -> None:
        self.py_executable = sys.executable
        self.main_script = BASE_DIR / "main.py"

    def is_autostart_enabled(self) -> bool:
        if _OS == "Windows":
            try:
                import winreg
                key = winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Run",
                    0,
                    winreg.KEY_READ,
                )
                try:
                    val, _ = winreg.QueryValueEx(key, self.REG_APP_NAME)
                    return bool(val)
                except FileNotFoundError:
                    return False
                finally:
                    winreg.CloseKey(key)
            except Exception as e:
                logger.error(f"Error checking Windows startup reg: {e}")
                return False

        elif _OS == "Darwin":
            plist_path = Path.home() / "Library" / "LaunchAgents" / "com.rose.assistant.plist"
            return plist_path.exists()

        elif _OS == "Linux":
            desktop_path = Path.home() / ".config" / "autostart" / "rose.desktop"
            return desktop_path.exists()

        return False

    def enable_autostart(self) -> dict[str, Any]:
        """Registers ROSE to start on computer boot."""
        cmd = f'"{self.py_executable}" "{self.main_script}"'

        if _OS == "Windows":
            try:
                import winreg
                key = winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Run",
                    0,
                    winreg.KEY_SET_VALUE,
                )
                winreg.SetValueEx(key, self.REG_APP_NAME, 0, winreg.REG_SZ, cmd)
                winreg.CloseKey(key)
                return {"ok": True, "message": "ROSE registered to startup on Windows boot."}
            except Exception as e:
                return {"ok": False, "error": f"Failed to set Windows registry key: {e}"}

        elif _OS == "Darwin":
            plist_dir = Path.home() / "Library" / "LaunchAgents"
            plist_dir.mkdir(parents=True, exist_ok=True)
            plist_path = plist_dir / "com.rose.assistant.plist"
            plist_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.rose.assistant</string>
    <key>ProgramArguments</key>
    <array>
        <string>{self.py_executable}</string>
        <string>{self.main_script}</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
</dict>
</plist>"""
            plist_path.write_text(plist_content, encoding="utf-8")
            return {"ok": True, "message": "ROSE LaunchAgent registered for macOS boot."}

        elif _OS == "Linux":
            desktop_dir = Path.home() / ".config" / "autostart"
            desktop_dir.mkdir(parents=True, exist_ok=True)
            desktop_path = desktop_dir / "rose.desktop"
            desktop_content = f"""[Desktop Entry]
Type=Application
Exec={cmd}
Hidden=false
NoDisplay=false
X-GNOME-Autostart-enabled=true
Name=Project ROSE
Comment=ROSE Local AI Companion
"""
            desktop_path.write_text(desktop_content, encoding="utf-8")
            return {"ok": True, "message": "ROSE desktop autostart entry created on Linux."}

        return {"ok": False, "error": f"Unsupported OS: {_OS}"}

    def disable_autostart(self) -> dict[str, Any]:
        """Unregisters ROSE from starting on computer boot."""
        if _OS == "Windows":
            try:
                import winreg
                key = winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Run",
                    0,
                    winreg.KEY_SET_VALUE,
                )
                try:
                    winreg.DeleteValue(key, self.REG_APP_NAME)
                except FileNotFoundError:
                    pass
                finally:
                    winreg.CloseKey(key)
                return {"ok": True, "message": "ROSE removed from Windows startup."}
            except Exception as e:
                return {"ok": False, "error": f"Failed to delete registry key: {e}"}

        elif _OS == "Darwin":
            plist_path = Path.home() / "Library" / "LaunchAgents" / "com.rose.assistant.plist"
            if plist_path.exists():
                plist_path.unlink()
            return {"ok": True, "message": "ROSE LaunchAgent removed."}

        elif _OS == "Linux":
            desktop_path = Path.home() / ".config" / "autostart" / "rose.desktop"
            if desktop_path.exists():
                desktop_path.unlink()
            return {"ok": True, "message": "ROSE autostart removed."}

        return {"ok": False, "error": f"Unsupported OS: {_OS}"}


_startup_instance = StartupManager()

def get_startup_manager() -> StartupManager:
    return _startup_instance
