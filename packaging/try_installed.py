"""Use an installed ROSE the way a person would: open, add a part, look for updates, start again, close. For the workflow."""
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

APP = Path(sys.argv[1])
PYTHON = APP / "python" / "pythonw.exe"   # what the icon uses


def token() -> str:
    with urllib.request.urlopen("http://localhost:8000/", timeout=3) as r:
        return re.search(r'rose-token" content="([^"]+)', r.read().decode())[1]


def post(path: str, timeout: int = 30) -> dict:
    request = urllib.request.Request(f"http://localhost:8000/api/{path}", b"{}", {"Authorization": f"Bearer {token()}"})
    with urllib.request.urlopen(request, timeout=timeout) as r:
        answer = json.load(r)
    print(path, answer)
    assert answer["ok"], answer
    return answer


def wait(done, seconds: int, what: str) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if done():
                print(what)
                return
        except OSError:
            pass
        time.sleep(1)
    log = APP / "logs" / "rose.log"
    sys.exit(f"Timed out: {what}\n{log.read_text(encoding='utf-8')[-3000:] if log.exists() else 'no log'}")


def closed() -> bool:
    try:
        token()
    except OSError:
        return True
    return False


began = time.monotonic()
subprocess.Popen([str(PYTHON), str(APP / "main.py"), "--headless"], cwd=APP)
wait(token, 60, "open")
print(f"first start took {time.monotonic() - began:.0f} s")
post("app/check")
post("extras/speech", 300)
first = token()
post("app/restart")
wait(lambda: token() != first, 60, "started again")
speak = ("from core.tts import KokoroTTSEngine as K, for_voice; k = K(); "
         "print(len(k.synthesise('Kitchen ki light band kar di hai.', True)), len(k.synthesise('All done.')))")
made = subprocess.run([str(APP / "python" / "python.exe"), "-c", speak], cwd=APP, capture_output=True, text=True)
print("samples of speech:", made.stdout, made.stderr[-1500:])
assert min(int(n) for n in made.stdout.split()) > 10_000
post("app/close")
wait(closed, 40, "closed")
