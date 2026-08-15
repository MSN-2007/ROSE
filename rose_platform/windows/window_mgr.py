"""
ROSE Platform Abstraction — Windows Adapter
Window management: maximize, minimize, snap, list, wallpaper
"""
from __future__ import annotations
import subprocess
from typing import Optional


def _get_active_window():
    try:
        import pygetwindow as gw
        return gw.getActiveWindow()
    except Exception:
        return None


def _find_window(title: str):
    try:
        import pygetwindow as gw
        wins = gw.getWindowsWithTitle(title)
        return wins[0] if wins else None
    except Exception:
        return None


def maximize_window(title: Optional[str] = None) -> str:
    try:
        win = _find_window(title) if title else _get_active_window()
        if win:
            win.maximize()
            return f"Maximized '{win.title}'."
        return "No window found to maximize."
    except Exception as e:
        return f"Maximize failed: {e}"


def minimize_window(title: Optional[str] = None) -> str:
    try:
        win = _find_window(title) if title else _get_active_window()
        if win:
            win.minimize()
            return f"Minimized '{win.title}'."
        return "No window found to minimize."
    except Exception as e:
        return f"Minimize failed: {e}"


def restore_window(title: Optional[str] = None) -> str:
    try:
        win = _find_window(title) if title else _get_active_window()
        if win:
            win.restore()
            return f"Restored '{win.title}'."
        return "No window found."
    except Exception as e:
        return f"Restore failed: {e}"


def snap_left() -> str:
    """Snap active window to left half using Win+Left."""
    try:
        import pyautogui
        pyautogui.hotkey("win", "left")
        return "Window snapped to left."
    except Exception as e:
        return f"Snap left failed: {e}"


def snap_right() -> str:
    """Snap active window to right half using Win+Right."""
    try:
        import pyautogui
        pyautogui.hotkey("win", "right")
        return "Window snapped to right."
    except Exception as e:
        return f"Snap right failed: {e}"


def list_windows() -> list[str]:
    try:
        import pygetwindow as gw
        return [w.title for w in gw.getAllWindows() if w.title.strip()]
    except Exception:
        return []


def switch_virtual_desktop(direction: str = "right") -> str:
    """Switch virtual desktop via Ctrl+Win+Arrow."""
    try:
        import pyautogui
        key = "right" if direction.lower() == "right" else "left"
        pyautogui.hotkey("ctrl", "win", key)
        return f"Switched virtual desktop to the {key}."
    except Exception as e:
        return f"Virtual desktop switch failed: {e}"


def set_wallpaper(path: str) -> str:
    try:
        import ctypes
        SPI_SETDESKWALLPAPER = 20
        result = ctypes.windll.user32.SystemParametersInfoW(
            SPI_SETDESKWALLPAPER, 0, path, 3
        )
        return "Wallpaper set." if result else "Wallpaper change failed."
    except Exception as e:
        return f"Wallpaper failed: {e}"


def get_wifi_status() -> dict:
    try:
        result = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"],
            capture_output=True, text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        out = result.stdout
        connected = "State" in out and "connected" in out.lower()
        ssid = ""
        for line in out.splitlines():
            if "SSID" in line and "BSSID" not in line:
                ssid = line.split(":", 1)[-1].strip()
                break
        return {"connected": connected, "ssid": ssid, "signal": -1}
    except Exception:
        return {"connected": False, "ssid": "", "signal": -1}


def toggle_wifi() -> str:
    try:
        status = get_wifi_status()
        action = "disable" if status["connected"] else "enable"
        subprocess.run(
            ["netsh", "interface", "set", "interface", "Wi-Fi", action],
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return f"Wi-Fi {action}d."
    except Exception as e:
        return f"Wi-Fi toggle failed: {e}"
