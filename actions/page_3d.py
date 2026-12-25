"""
actions/page_3d.py — 3D web pages with Three.js, tested before they are saved.

The model writes only what is special about the scene. The page around it is a tested
file, so a small model has less to get wrong and answers sooner. The result is opened in a
hidden browser that can reach nothing but the Three.js files, and errors go back to the model.
"""
from __future__ import annotations

import html
import os
import re
import tempfile
from pathlib import Path
from typing import Any

PAGE = Path(__file__).resolve().parent.parent / "skills" / "library" / "build-3d-scene" / "page.html"
_CDN = "https://cdn.jsdelivr.net/npm/three@"
_FENCE = re.compile(r"^\s*```\w*\n(.*?)\n?```\s*$", re.S)


def target(args: dict[str, Any]) -> str:
    name = str(args.get("path") or "").strip() or "scene/index.html"
    return name if name.lower().endswith((".html", ".htm")) else f"{name.rstrip('/')}/index.html"


def render(args: dict[str, Any]) -> str:
    code = str(args.get("code") or "")
    code = (_FENCE.match(code) or [code, code])[1].strip()
    if not code:
        raise ValueError("Give the code that builds the scene.")
    if re.search(r"<!doctype|<html|<script", code, re.I):
        raise ValueError("Give only the JavaScript that adds things to the scene. The page, imports and loop are already there.")
    if again := re.search(r"\b(?:const|let|var)\s+(THREE|scene|camera|renderer|controls|updates|keys)\s*=", code):
        raise ValueError(f"'{again[1]}' already exists. Remove the line that declares it and use the existing one.")
    if re.search(r"^\s*import\b", code, re.M):
        raise ValueError("Remove the import lines. THREE is already there.")
    title = html.escape(str(args.get("title") or "3D scene"))
    page = PAGE.read_text(encoding="utf-8").replace("{{title}}", title)
    return page.replace("{{text}}", html.escape(str(args.get("text") or "Drag to look around"))).replace("{{code}}", code)


def check(page: str, three: Path | None = None, picture: Path | None = None) -> str | None:
    """What is wrong with a page, '' if it works, or None if it could not be tested here.

    three: a folder holding the three npm package, for a computer without internet.
    """
    errors: list[str] = []
    offline: list[str] = []

    def serve(route: Any) -> None:
        url = route.request.url
        if url.startswith("file:"):
            route.continue_()
        elif not url.startswith(_CDN):
            route.abort()
        elif three:
            route.fulfill(path=three / url[len(_CDN):].split("/", 1)[1], content_type="text/javascript",
                          headers={"Access-Control-Allow-Origin": "*"})
        else:
            route.continue_()

    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "page.html"
        file.write_text(page, encoding="utf-8")
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                browser = _open_browser(p)
                tab = browser.new_page(viewport={"width": 640, "height": 400})
                tab.route("**/*", serve)
                tab.on("pageerror", lambda e: errors.append(_where(e, page)))
                tab.on("requestfailed", lambda r: offline.append(r.url) if r.url.startswith(_CDN) else None)
                tab.goto(file.as_uri())
                tab.wait_for_timeout(3000)
                shot = tab.locator("canvas").first.screenshot(path=picture, timeout=3000) if tab.locator("canvas").count() else b""
                browser.close()
        except Exception as e:
            print(f"[3D] Could not test the page: {str(e).splitlines()[0]}")
            return errors[0] if errors else None
    if errors:
        return errors[0]
    if offline:
        return None
    return "" if _has_content(shot) else "The scene is empty. Check scene.add, and that the camera is far enough away and not inside an object."


def _open_browser(p: Any) -> Any:
    """Playwright's own Chromium when it is there, otherwise the Edge or Chrome on this computer."""
    path, last = os.environ.get("CHROME_PATH"), None
    for choice in [{"executable_path": path}] if path else [{}, {"channel": "msedge"}, {"channel": "chrome"}]:
        try:
            return p.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"], **choice)
        except Exception as e:
            last = e
    raise RuntimeError(f"no browser could be opened ({last})")


def _where(error: Any, page: str) -> str:
    """The error with the line of code it came from."""
    line = re.search(r"page\.html:(\d+)", str(error.stack or ""))
    lines = page.splitlines()
    source = lines[int(line[1]) - 1].strip()[:200] if line and int(line[1]) <= len(lines) else ""
    return str(error.message)[:300] + (f"  In this line: {source}" if source else "")


def _has_content(picture: bytes) -> bool:
    import io

    from PIL import Image
    if not picture:
        return False
    # The words in the corner are not part of the scene, so only the upper part counts.
    image = Image.open(io.BytesIO(picture)).convert("L")
    low, high = image.crop((0, 0, image.width, int(image.height * 0.8))).getextrema()
    return high - low > 12


def write_3d_page(parameters: dict, player: Any = None) -> str:
    """Save a tested page in the code workspace. A page with an error is not saved: the model gets the error instead."""
    from actions import coder
    page = render(parameters)
    problem = check(page)
    if problem:
        return f"Not saved, because the page has an error: {problem}\nFix it and call write_3d_page again with all of the code."
    result = coder.write_code({"path": target(parameters), "content": page})
    folder = coder.resolve(target(parameters))
    return f"{result} The file is {folder}. " + ("It was opened in a browser and works." if problem == "" else
                                                 "It could not be tested here, so say that it is untested.")
