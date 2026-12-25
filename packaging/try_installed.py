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


def get(path: str) -> dict:
    request = urllib.request.Request(f"http://localhost:8000/api/{path}", headers={"Authorization": f"Bearer {token()}"})
    with urllib.request.urlopen(request, timeout=30) as r:
        return json.load(r)


def post(path: str, timeout: int = 30, data: dict | None = None) -> dict:
    request = urllib.request.Request(f"http://localhost:8000/api/{path}", json.dumps(data or {}).encode(), {"Authorization": f"Bearer {token()}"})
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
# Bring the chats of another ROSE folder over
old = Path.home() / "ROSE-old"
for name in ("main.py", "memory/db.py"):
    (old / name).parent.mkdir(parents=True, exist_ok=True)
    (old / name).write_bytes((APP / name).read_bytes())
fill = ("import sys; from pathlib import Path; from memory.db import Database; db = Database(Path(sys.argv[1]))\n"
        "import time; now = time.time()\nwith db.write() as c:\n"
        " c.execute(\"INSERT INTO conversations(id, started, updated, title) VALUES (1, ?, ?, 'from the old folder')\", (now, now))\n"
        " c.execute(\"INSERT INTO messages(conversation_id, event) VALUES (1, ?)\", ('{\\\"type\\\": \\\"log\\\", \\\"speaker\\\": \\\"user\\\", \\\"text\\\": \\\"hello\\\"}',))\ndb.close()")
subprocess.run([str(APP / "python" / "python.exe"), "-c", fill, str(old / "memory" / "rose.db")], cwd=APP, check=True)
found = [f for f in get("app/move")["found"] if Path(f["folder"]).name == "ROSE-old"]
assert found and found[0]["chats"] == 1, get("app/move")
second = token()
post("app/move", data={"folder": found[0]["folder"]})
wait(lambda: token() != second, 60, "started again after the move")
print("move:", get("app/move")["result"])
assert get("app/move")["result"]["ok"] and "from the old folder" in json.dumps(get("conversations"))
post("app/close")
wait(closed, 40, "closed")
