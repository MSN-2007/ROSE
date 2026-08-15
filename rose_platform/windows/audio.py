"""
ROSE Platform Abstraction — Windows Adapter
Audio subsystem: volume, mute via pycaw (WASAPI)
"""
from __future__ import annotations


def _get_volume_interface():
    """Lazy-import pycaw; returns the default audio endpoint volume interface."""
    from pycaw.pycaw import AudioUtilities
    device = AudioUtilities.GetSpeakers()
    if hasattr(device, "EndpointVolume"):
        return device.EndpointVolume
    # Fallback for legacy pycaw
    from pycaw.pycaw import IAudioEndpointVolume
    from comtypes import CLSCTX_ALL
    interface = device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return interface.QueryInterface(IAudioEndpointVolume)


def get_volume() -> int:
    """Return current master volume 0-100."""
    try:
        vol = _get_volume_interface()
        return int(vol.GetMasterVolumeLevelScalar() * 100)
    except Exception:
        return -1


def set_volume(level: int) -> str:
    """Set master volume to level (0-100)."""
    level = max(0, min(100, int(level)))
    try:
        vol = _get_volume_interface()
        vol.SetMasterVolumeLevelScalar(level / 100.0, None)
        return f"Volume set to {level}%."
    except Exception as e:
        return f"Volume control failed: {e}"


def volume_up(step: int = 10) -> str:
    current = get_volume()
    if current < 0:
        return "Volume control unavailable."
    return set_volume(current + step)


def volume_down(step: int = 10) -> str:
    current = get_volume()
    if current < 0:
        return "Volume control unavailable."
    return set_volume(current - step)


def mute() -> str:
    """Toggle mute state."""
    try:
        vol = _get_volume_interface()
        muted = vol.GetMute()
        vol.SetMute(not muted, None)
        return "Muted." if not muted else "Unmuted."
    except Exception as e:
        return f"Mute toggle failed: {e}"
