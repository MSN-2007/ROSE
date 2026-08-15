"""
ROSE Platform Abstraction — Windows Adapter (concrete PlatformBase)
Assembles all Windows subsystem modules into one PlatformBase implementation.
"""
from __future__ import annotations

import subprocess
from typing import Optional

from rose_platform.base import PlatformBase
from rose_platform.windows import audio, power, window_mgr, startup as startup_mod


class WindowsPlatform(PlatformBase):
    """Concrete PlatformBase for Windows 10/11."""

    @property
    def os_name(self) -> str:
        return "windows"

    # ── Audio ─────────────────────────────────────────────────────────────────
    def get_volume(self) -> int:          return audio.get_volume()
    def set_volume(self, level: int) -> str:   return audio.set_volume(level)
    def volume_up(self, step: int = 10) -> str:  return audio.volume_up(step)
    def volume_down(self, step: int = 10) -> str: return audio.volume_down(step)
    def mute(self) -> str:                 return audio.mute()

    # ── Brightness ────────────────────────────────────────────────────────────
    def get_brightness(self) -> int:       return power.get_brightness()
    def set_brightness(self, level: int) -> str: return power.set_brightness(level)

    # ── Power ─────────────────────────────────────────────────────────────────
    def lock_screen(self) -> str:                    return power.lock_screen()
    def sleep(self) -> str:                          return power.sleep()
    def shutdown(self, delay_sec: int = 0) -> str:   return power.shutdown(delay_sec)
    def restart(self, delay_sec: int = 0) -> str:    return power.restart(delay_sec)
    def cancel_shutdown(self) -> str:                return power.cancel_shutdown()
    def toggle_dark_mode(self) -> str:               return power.toggle_dark_mode()

    # ── Applications ──────────────────────────────────────────────────────────
    def open_application(self, app_name: str) -> str:
        try:
            subprocess.Popen(
                ["start", "", app_name],
                shell=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            return f"Opening {app_name}."
        except Exception as e:
            return f"Could not open '{app_name}': {e}"

    def close_application(self, app_name: str) -> str:
        try:
            subprocess.run(
                ["taskkill", "/F", "/IM", f"{app_name}.exe"],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            return f"Closed {app_name}."
        except Exception as e:
            return f"Could not close '{app_name}': {e}"

    # ── Windows ───────────────────────────────────────────────────────────────
    def maximize_window(self, title: Optional[str] = None) -> str:
        return window_mgr.maximize_window(title)
    def minimize_window(self, title: Optional[str] = None) -> str:
        return window_mgr.minimize_window(title)
    def restore_window(self, title: Optional[str] = None) -> str:
        return window_mgr.restore_window(title)
    def snap_left(self) -> str:  return window_mgr.snap_left()
    def snap_right(self) -> str: return window_mgr.snap_right()
    def list_windows(self) -> list[str]: return window_mgr.list_windows()
    def switch_virtual_desktop(self, direction: str = "right") -> str:
        return window_mgr.switch_virtual_desktop(direction)
    def set_wallpaper(self, path: str) -> str: return window_mgr.set_wallpaper(path)

    # ── Startup ───────────────────────────────────────────────────────────────
    def register_startup(self, exe_path: str, name: str = "ROSE") -> str:
        return startup_mod.register_startup(exe_path, name)
    def unregister_startup(self, name: str = "ROSE") -> str:
        return startup_mod.unregister_startup(name)
    def is_registered_startup(self, name: str = "ROSE") -> bool:
        return startup_mod.is_registered_startup(name)

    # ── Clipboard ─────────────────────────────────────────────────────────────
    def get_clipboard(self) -> str:
        try:
            import pyperclip
            return pyperclip.paste() or ""
        except Exception:
            return ""

    def set_clipboard(self, text: str) -> str:
        try:
            import pyperclip
            pyperclip.copy(text)
            return "Copied to clipboard."
        except Exception as e:
            return f"Clipboard failed: {e}"

    # ── Screen ────────────────────────────────────────────────────────────────
    def take_screenshot(self, path: Optional[str] = None) -> str:
        import tempfile, os
        from pathlib import Path
        dest = path or str(Path(tempfile.gettempdir()) / "rose_screenshot.png")
        try:
            import mss
            with mss.mss() as sct:
                sct.shot(output=dest)
            return dest
        except Exception as e:
            return f"Screenshot failed: {e}"

    # ── Keyboard ──────────────────────────────────────────────────────────────
    def type_text(self, text: str) -> str:
        try:
            import pyautogui
            pyautogui.typewrite(text, interval=0.03)
            return f"Typed: {text[:40]}"
        except Exception as e:
            return f"Type failed: {e}"

    def hotkey(self, *keys: str) -> str:
        try:
            import pyautogui
            pyautogui.hotkey(*keys)
            return f"Pressed {'+'.join(keys)}."
        except Exception as e:
            return f"Hotkey failed: {e}"

    # ── Network ───────────────────────────────────────────────────────────────
    def get_wifi_status(self) -> dict:   return window_mgr.get_wifi_status()
    def toggle_wifi(self) -> str:        return window_mgr.toggle_wifi()

    # ── Capabilities ──────────────────────────────────────────────────────────
    def capabilities(self) -> dict[str, bool]:
        base = super().capabilities()
        base["virtual_desktop"] = True   # Windows 10/11 support Ctrl+Win+Arrow
        base["wifi_toggle"]     = True
        base["dark_mode"]       = True
        return base
