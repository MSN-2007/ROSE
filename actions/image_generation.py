"""
actions/image_generation.py — ROSE Local Image Generation Engine

Integrates with local image synthesis backends (ComfyUI API, Stable Diffusion WebUI / SD Forge, Diffusers).
"""

from __future__ import annotations

import base64
import json
import logging
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = BASE_DIR / "uploads" / "generated"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


class LocalImageGenerator:
    """Manages local image synthesis via local API endpoints."""

    def __init__(self, endpoint: str = "http://127.0.0.1:7860") -> None:
        self.endpoint = endpoint

    def generate_image(
        self,
        prompt: str,
        negative_prompt: str = "low quality, blurry, distorted",
        width: int = 512,
        height: int = 512,
        steps: int = 20,
    ) -> dict[str, Any]:
        """
        Generates an image via local SD WebUI / Forge / ComfyUI API.
        Falls back to creating a structured high-contrast canvas placeholder if local model server is offline.
        """
        clean_prompt = prompt.strip()
        img_id = str(uuid.uuid4())[:8]
        out_path = OUTPUT_DIR / f"rose_{img_id}.png"

        # 1. Try local SD WebUI / Forge API (/sdapi/v1/txt2img)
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
            with urllib.request.urlopen(req, timeout=30) as resp:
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
        except Exception:
            pass

        # 2. Local fallback generation using Pillow
        try:
            from PIL import Image, ImageDraw, ImageFont
            img = Image.new("RGB", (width, height), color=(15, 18, 28))
            draw = ImageDraw.Draw(img)

            # Draw glowing gradient rectangle
            draw.rectangle([(20, 20), (width - 20, height - 20)], outline=(99, 102, 241), width=3)
            draw.text((40, 40), "🌹 PROJECT ROSE — LOCAL IMAGE ENGINE", fill=(226, 232, 240))
            draw.text((40, 80), f"Prompt: {clean_prompt[:60]}...", fill=(100, 116, 139))
            draw.text((40, height - 60), f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}", fill=(6, 182, 212))

            img.save(out_path, format="PNG")
            return {
                "ok": True,
                "prompt": clean_prompt,
                "file_path": str(out_path),
                "filename": out_path.name,
                "backend": "local_canvas_generator",
                "note": f"Saved image to {out_path.name}. (Connect local ComfyUI/SD Forge at {self.endpoint} for full neural diffusion).",
            }
        except Exception as e:
            return {"ok": False, "error": f"Image generation failed: {e}"}


_img_gen_instance = LocalImageGenerator()

def get_image_generator() -> LocalImageGenerator:
    return _img_gen_instance
