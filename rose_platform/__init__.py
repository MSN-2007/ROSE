"""
ROSE Platform Abstraction — Top-Level Entry Point
===================================================
Auto-detects OS and returns the appropriate PlatformBase adapter.

Usage anywhere in ROSE:
    from platform import get_platform
    p = get_platform()
    p.set_volume(50)
    p.lock_screen()
    p.open_application("VS Code")

The adapter is a singleton — created once and reused.
"""
from __future__ import annotations

import sys
from typing import Optional

from rose_platform.base import PlatformBase

_PLATFORM_INSTANCE: Optional[PlatformBase] = None


def get_platform() -> PlatformBase:
    """
    Return the OS-appropriate PlatformBase adapter (singleton).

    Raises RuntimeError only if called on an unrecognised platform.
    """
    global _PLATFORM_INSTANCE
    if _PLATFORM_INSTANCE is not None:
        return _PLATFORM_INSTANCE

    os_name = sys.platform

    if os_name == "win32":
        from rose_platform.windows import WindowsPlatform
        _PLATFORM_INSTANCE = WindowsPlatform()

    elif os_name == "linux":
        from rose_platform.linux import LinuxPlatform
        _PLATFORM_INSTANCE = LinuxPlatform()

    elif os_name == "darwin":
        from rose_platform.macos import MacOSPlatform
        _PLATFORM_INSTANCE = MacOSPlatform()

    else:
        # Fallback: return a minimal no-op adapter so ROSE doesn't crash
        # on exotic platforms (BSD, etc.)
        from rose_platform.base import PlatformBase as _Base

        class _Fallback(_Base):
            @property
            def os_name(self) -> str: return os_name
            def get_volume(self)              -> int:       return -1
            def set_volume(self, l)           -> str:       return "Unsupported."
            def volume_up(self, s=10)         -> str:       return "Unsupported."
            def volume_down(self, s=10)       -> str:       return "Unsupported."
            def mute(self)                    -> str:       return "Unsupported."
            def get_brightness(self)          -> int:       return -1
            def set_brightness(self, l)       -> str:       return "Unsupported."
            def lock_screen(self)             -> str:       return "Unsupported."
            def sleep(self)                   -> str:       return "Unsupported."
            def shutdown(self, d=0)           -> str:       return "Unsupported."
            def restart(self, d=0)            -> str:       return "Unsupported."
            def cancel_shutdown(self)         -> str:       return "Unsupported."
            def toggle_dark_mode(self)        -> str:       return "Unsupported."
            def open_application(self, n)     -> str:       return "Unsupported."
            def close_application(self, n)    -> str:       return "Unsupported."
            def maximize_window(self, t=None) -> str:       return "Unsupported."
            def minimize_window(self, t=None) -> str:       return "Unsupported."
            def restore_window(self, t=None)  -> str:       return "Unsupported."
            def snap_left(self)               -> str:       return "Unsupported."
            def snap_right(self)              -> str:       return "Unsupported."
            def list_windows(self)            -> list[str]: return []
            def switch_virtual_desktop(self, d="right") -> str: return "Unsupported."
            def set_wallpaper(self, p)        -> str:       return "Unsupported."
            def register_startup(self, e, n="ROSE") -> str: return "Unsupported."
            def unregister_startup(self, n="ROSE") -> str:  return "Unsupported."
            def is_registered_startup(self, n="ROSE") -> bool: return False
            def get_clipboard(self)           -> str:       return ""
            def set_clipboard(self, t)        -> str:       return "Unsupported."
            def take_screenshot(self, p=None) -> str:       return "Unsupported."
            def type_text(self, t)            -> str:       return "Unsupported."
            def hotkey(self, *k)              -> str:       return "Unsupported."
            def get_wifi_status(self)         -> dict:      return {}
            def toggle_wifi(self)             -> str:       return "Unsupported."
            def capabilities(self)            -> dict:      return {}

        _PLATFORM_INSTANCE = _Fallback()

    return _PLATFORM_INSTANCE


__all__ = ["get_platform", "PlatformBase"]
