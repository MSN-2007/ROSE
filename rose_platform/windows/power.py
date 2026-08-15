"""
ROSE Platform Abstraction — Windows Adapter
Power subsystem: shutdown, restart, sleep, lock, brightness
"""
from __future__ import annotations
import subprocess
import sys


def shutdown(delay_sec: int = 0) -> str:
    try:
        subprocess.run(
            ["shutdown", "/s", "/t", str(delay_sec)],
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return f"Shutting down in {delay_sec}s." if delay_sec else "Shutting down now."
    except Exception as e:
        return f"Shutdown failed: {e}"


def restart(delay_sec: int = 0) -> str:
    try:
        subprocess.run(
            ["shutdown", "/r", "/t", str(delay_sec)],
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return f"Restarting in {delay_sec}s." if delay_sec else "Restarting now."
    except Exception as e:
        return f"Restart failed: {e}"


def cancel_shutdown() -> str:
    try:
        subprocess.run(
            ["shutdown", "/a"],
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return "Scheduled shutdown cancelled."
    except Exception as e:
        return f"Cancel shutdown failed: {e}"


def sleep() -> str:
    try:
        subprocess.run(
            ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return "System going to sleep."
    except Exception as e:
        return f"Sleep failed: {e}"


def lock_screen() -> str:
    try:
        import ctypes
        ctypes.windll.user32.LockWorkStation()
        return "Screen locked."
    except Exception as e:
        return f"Lock screen failed: {e}"


def get_brightness() -> int:
    """Return current screen brightness 0-100, or -1 if unsupported."""
    try:
        import wmi
        c = wmi.WMI(namespace="wmi")
        brightness = c.WmiMonitorBrightness()[0].CurrentBrightness
        return int(brightness)
    except Exception:
        return -1


def set_brightness(level: int) -> str:
    """Set brightness via WMI (works on laptops with supported drivers)."""
    level = max(0, min(100, int(level)))
    try:
        import wmi
        c = wmi.WMI(namespace="wmi")
        c.WmiMonitorBrightnessMethods()[0].WmiSetBrightness(level, 0)
        return f"Brightness set to {level}%."
    except Exception:
        # Fallback: PowerShell (Windows 10+)
        try:
            ps = (
                f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods)"
                f".WmiSetBrightness(1,{level})"
            )
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps],
                creationflags=subprocess.CREATE_NO_WINDOW,
                check=True,
            )
            return f"Brightness set to {level}%."
        except Exception as e:
            return f"Brightness control failed: {e}"


def toggle_dark_mode() -> str:
    """Toggle Windows light/dark theme via Registry."""
    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, key_path,
            0, winreg.KEY_READ | winreg.KEY_WRITE,
        )
        value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        new_value = 0 if value else 1
        winreg.SetValueEx(key, "AppsUseLightTheme", 0, winreg.REG_DWORD, new_value)
        winreg.SetValueEx(key, "SystemUsesLightTheme", 0, winreg.REG_DWORD, new_value)
        winreg.CloseKey(key)
        mode = "light" if new_value else "dark"
        return f"Switched to {mode} mode."
    except Exception as e:
        return f"Dark mode toggle failed: {e}"
