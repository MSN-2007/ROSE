"""
actions/image_generation.py — ROSE Local Image Generation Engine

Integrates with local image synthesis backends (Stable Diffusion WebUI / SD Forge).
"""

from __future__ import annotations

import base64
import json
import logging
import urllib.request
import uuid
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = BASE_DIR / "uploads" / "generated"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


class LocalImageGenerator:
    """Manages local image synthesis via local API endpoints."""

    def __init__(self, endpoint: str | None = None) -> None:
        self._endpoint = endpoint

    @property
    def endpoint(self) -> str:
        from memory.config_manager import load_api_keys
        return (self._endpoint or load_api_keys().get("image_url") or "http://127.0.0.1:7860").rstrip("/")

    def generate_image(
        self,
        prompt: str,
        negative_prompt: str = "low quality, blurry, distorted",
        width: int = 512,
        height: int = 512,
        steps: int = 20,
    ) -> dict[str, Any]:
        """
        Generates an image via a local SD WebUI / Forge server.
        """
        clean_prompt = prompt.strip()
        img_id = str(uuid.uuid4())[:8]
        out_path = OUTPUT_DIR / f"rose_{img_id}.png"

        # Local SD WebUI / Forge API (/sdapi/v1/txt2img)
        try:
            payload = {
                "prompt": clean_prompt,
                "negative_prompt": negative_prompt,
                "width": width,
                "height": height,
                "steps": steps,
            }
            req = urllib.request.Request(
                f"{self.endpoint}/sdapi/v1/txt2img",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=300) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                images = data.get("images", [])
                if images:
                    img_data = base64.b64decode(images[0])
                    out_path.write_bytes(img_data)
                    return {
                        "ok": True,
                        "prompt": clean_prompt,
                        "file_path": str(out_path),
                        "filename": out_path.name,
                        "backend": "local_sd_forge",
                    }
        except Exception as e:
            logger.info(f"Image backend unavailable: {e}")

        return {
            "ok": False,
            "error": f"No image model is running at {self.endpoint}. Start Stable Diffusion WebUI or "
                     "Forge with --api, or set its address in Settings.",
        }


_img_gen_instance = LocalImageGenerator()

def get_image_generator() -> LocalImageGenerator:
    return _img_gen_instance
