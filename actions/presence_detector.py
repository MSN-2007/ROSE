"""
actions/presence_detector.py — ROSE Presence-Aware Context Detector

Uses local OpenCV to detect user presence at the desk via webcam.
100% offline, privacy-first: frames are never saved or uploaded.
"""

from __future__ import annotations

import logging
import time
from typing import Any

logger = logging.getLogger(__name__)

try:
    import cv2
    _CV2 = True
except ImportError:
    _CV2 = False


class PresenceDetector:
    def __init__(self, cooldown_sec: int = 120) -> None:
        self.cooldown = cooldown_sec
        self._last_detected = 0.0
        self._face_cascade = None
        if _CV2:
            try:
                cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
                self._face_cascade = cv2.CascadeClassifier(cascade_path)
            except Exception:
                pass

    def check_presence(self, camera_index: int = 0) -> dict[str, Any]:
        """
        Grabs a single webcam frame and checks for user presence.
        Returns presence state and time delta.
        """
        if not _CV2 or self._face_cascade is None:
            return {"present": False, "reason": "OpenCV not available", "confidence": 0.0}

        now = time.time()
        cap = cv2.VideoCapture(camera_index)
        if not cap.isOpened():
            return {"present": False, "reason": "Camera inaccessible", "confidence": 0.0}

        try:
            # Warm up camera briefly
            for _ in range(3):
                cap.grab()
            ret, frame = cap.read()
            if not ret or frame is None:
                return {"present": False, "reason": "Frame capture failed", "confidence": 0.0}

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = self._face_cascade.detectMultiScale(
                gray,
                scaleFactor=1.1,
                minNeighbors=4,
                minSize=(60, 60),
            )

            is_present = len(faces) > 0
            if is_present:
                self._last_detected = now

            return {
                "present": is_present,
                "faces_detected": len(faces),
                "last_seen_secs_ago": round(now - self._last_detected, 1) if self._last_detected > 0 else None,
                "timestamp": now,
            }
        except Exception as e:
            logger.error(f"Presence detection error: {e}")
            return {"present": False, "error": str(e)}
        finally:
            cap.release()


_presence_instance = PresenceDetector()

def get_presence_detector() -> PresenceDetector:
    return _presence_instance
