"""
actions/idle.py — is anyone using this computer?

Heavy jobs queued with schedule type "idle" wait for computer_is_idle(). It reads
how long ago a key or the mouse was used, never what was typed.
"""
from __future__ import annotations

import ctypes
import os
import sys

import psutil

IDLE_MINUTES = 10
MAX_CPU = 50.0


def _windows() -> float:
    class LastInput(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    info = LastInput(ctypes.sizeof(LastInput), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        raise OSError("GetLastInputInfo failed")
    return ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000   # the counter wraps after 49 days


def _macos() -> float:
    lib = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
    since = lib.CGEventSourceSecondsSinceLastEventType
    since.restype, since.argtypes = ctypes.c_double, [ctypes.c_int32, ctypes.c_uint32]
    return since(1, 0xFFFFFFFF)   # hardware input, any kind


def _x11() -> float:
    class ScreenSaver(ctypes.Structure):
        _fields_ = [("window", ctypes.c_ulong), ("state", ctypes.c_int), ("kind", ctypes.c_int),
                    ("til_or_since", ctypes.c_ulong), ("idle", ctypes.c_ulong), ("event_mask", ctypes.c_ulong)]
    x, xss = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXss.so.1")
    x.XOpenDisplay.restype, x.XOpenDisplay.argtypes = ctypes.c_void_p, [ctypes.c_char_p]
    x.XDefaultRootWindow.restype, x.XDefaultRootWindow.argtypes = ctypes.c_ulong, [ctypes.c_void_p]
    x.XCloseDisplay.argtypes = [ctypes.c_void_p]
    xss.XScreenSaverQueryInfo.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ScreenSaver)]
    display = x.XOpenDisplay(None)
    if not display:
        raise OSError("no X display")
    try:
        info = ScreenSaver()
        if not xss.XScreenSaverQueryInfo(display, x.XDefaultRootWindow(display), ctypes.byref(info)):
            raise OSError("the display can't tell")
        return info.idle / 1000
    finally:
        x.XCloseDisplay(display)


def seconds_since_input() -> float | None:
    """Seconds since the keyboard or mouse was used. None when this computer can't say (a server, or Wayland)."""
    try:
        if sys.platform == "win32":
            return _windows()
        if sys.platform == "darwin":
            return _macos()
        if os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
            return _x11()
    except Exception:
        pass
    return None


def computer_is_idle() -> bool:
    """True when nobody has touched the computer for a while, it isn't busy, and it isn't on battery.

    Where the last input is unknown, the caller's own check that ROSE has been quiet has to do."""
    away = seconds_since_input()
    if away is not None and away < IDLE_MINUTES * 60:
        return False
    try:
        battery = psutil.sensors_battery()
    except Exception:
        battery = None
    if battery is not None and battery.power_plugged is False:
        return False
    return psutil.cpu_percent(interval=0.5) < MAX_CPU
