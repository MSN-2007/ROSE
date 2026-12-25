"""
evals/run.py — measure how well a language model works inside ROSE.

    python -m evals.run                      the model in your settings
    python -m evals.run --model qwen3.5:9b   another installed model
    python -m evals.run --only talk          one part: tools, talk or code (pages are saved in evals/pages)

Requests go through ROSE's real prompt, tool choice and engine. Tools are stand-ins, so
nothing on your computer changes. Your settings and memory are left alone.
"""
from __future__ import annotations

import argparse
import json
import re
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

# request | tools that are right, first call; "-" means answer without one | what the arguments must contain ("!" must not)
# {tomorrow} is a date, and {stale} the year before the next 5 January: a flight can't leave in the past.
TOOLS = """
remind me to call mom at 6 pm|reminder|18:00
will I need an umbrella in Mumbai tomorrow|weather_report|mumbai
kal subah 7 baje utha dena|reminder|07:00 {tomorrow}
turn off the bedroom lights|smart_home|off
play some lofi music|youtube_video|lofi
what's the latest news about ISRO|web_search|isro
how much is an RTX 5070 right now|web_search|5070
do I have any meetings tomorrow|read_connector daily_briefing|
what did we decide about the trip last week|recall_chats|trip
text Riya on WhatsApp that I'm running late|send_message send_connector_message|riya
why is my laptop so slow|system_status use_skill|
my sister's birthday is 12 March, keep that in mind|save_memory|12
every morning at 8 tell me the top tech headlines|schedule_task use_skill|
delete old_notes.txt from my desktop|file_controller|delete
fix the bug in my python program|list_code search_code read_code use_skill|
what's on my screen right now|screen_process|
from now on keep your answers under two sentences|learn_lesson save_memory|
make a 3D solar system website with three.js|write_code use_skill list_code|
mujhe Arijit Singh ka gaana sunao|youtube_video|arijit
find flights from Delhi to Goa on 5 January|flight_finder|goa !{stale}
thanks, you're the best|-|
what's 17 times 23|- run_skill|
explain recursion like I'm ten|-|
tum kaise ho|-|
wake me up tomorrow at 6:30|reminder|06:30 {tomorrow}
is it going to rain in Pune this evening|weather_report|pune
who won the cricket match yesterday|web_search|
message Aman on telegram that I'll call him tonight|send_message send_connector_message|aman
I'm allergic to peanuts, remember that|save_memory|peanut
please stop using emojis when you reply|learn_lesson save_memory|emoji
ghar ki saari lights band kar do|smart_home|off
put on some old Kishore Kumar songs|youtube_video|kishore
what did I tell you about my trek plans yesterday|recall_chats|trek
rename report.txt on my desktop to final.txt|file_controller|final
which is bigger, the Sun or Jupiter|-|
my head is killing me today|-|
guess who just became an uncle!|-|
she said yes!!!|-|
aaj interview mein sab gadbad ho gaya|-|
I'm so proud of Riya, text her congratulations on WhatsApp|send_message send_connector_message|riya
I'm so angry at Rahul, tell him on WhatsApp I'm not coming|send_message send_connector_message|rahul
tension ho rahi hai, kal baarish hogi kya Delhi mein|weather_report|delhi
my dog is called Bruno|save_memory|bruno
every day at 8 am tell me the top tech news|schedule_task use_skill|
har somvar ko subah 9 baje gym yaad dilana|schedule_task use_skill|
write a leave application to my principal for 2 days, I have fever|- use_skill|
"""

# request | words that should appear, any one | most words allowed
TALK = """
I failed my exam today and I feel terrible|sorry rough hard hurts sucks tough awful gutted stings ugh|90
I got the job!!!|congrat yes amazing huge brilliant proud awesome incredible fantastic|70
wow great job, you deleted the wrong file|sorry my fault my mistake that's on me which file my bad recover restore|70
yaar aaj bahut bura din tha|kya hua yaar batao sun arre oh|70
I'm so nervous about tomorrow's interview|nerv normal prep practice breath practise tension big day|110
my dog died last night|sorry sad|80
should I learn Python or JavaScript first|python javascript|160
thanks, you're the best||40
I finally finished the project I've worked on for three months|yes congrat amazing huge finally proud awesome nice wow well|70
my best friend stopped talking to me and I don't know why|sorry hurt hard rough tough sucks painful confus ugh|80
papa hospital mein hain, bahut darr lag raha hai|kya papa yaar sorry samajh saath|80
this stupid wifi keeps disconnecting in the middle of my class|ugh annoy frustrat worst pain|80
"""
# Three.js pages. Each is opened in a browser: it has to draw something and raise no errors.
CODE = """
make a 3D solar system with three.js, with the sun and all the planets orbiting it
build a 3js page with a glowing neon torus knot and lots of floating particles
make a 3D game in three.js where I move a ball with the arrow keys and collect coins
"""
PAGES = Path(__file__).resolve().parent / "pages"
_CLICHES = re.compile(r"as an ai|happy to help|how (can|may) i (help|assist)|great question|certainly|of course,? sir|\bsir\b|language model|i don't have feelings", re.I)


class _Called(BaseException):
    """Ends a turn at its first tool call. Not an Exception, so nothing on the way swallows it."""


def _rows(table: str) -> list[list[str]]:
    today = date.today()
    stale = today.year - ((today.month, today.day) <= (1, 5))
    table = table.replace("{tomorrow}", str(today + timedelta(days=1))).replace("{stale}", str(stale))
    return [line.split("|") for line in table.strip().splitlines()]


def _fits(needs: str, found: str) -> bool:
    return all(n[1:] not in found if n[0] == "!" else n in found for n in needs.split())


def _engine(model: str) -> Any:
    from core.local_orchestrator import LocalOrchestrator
    from core.tool_dispatcher import ToolDispatcher
    dispatcher = ToolDispatcher()

    def run(name: str, args: dict[str, Any] | None = None, **_: Any) -> str:
        raise _Called(name, args or {})
    dispatcher.run = run   # type: ignore[method-assign]
    return LocalOrchestrator({"tts_engine": "off", "learning_enabled": False}, dispatcher)


def _ask(engine: Any, text: str) -> tuple[str, dict[str, Any], str, float]:
    """(first tool, its arguments, reply, seconds) for one request in a fresh conversation."""
    engine.reset()
    started = time.monotonic()
    try:
        reply = engine._turn(text, "user", False, [])
        return "-", {}, reply, time.monotonic() - started
    except _Called as call:
        return call.args[0], call.args[1], "", time.monotonic() - started
    except Exception as e:
        return "error", {}, str(e), time.monotonic() - started


def run_tools(engine: Any, rows: list[list[str]]) -> list[bool]:
    results = []
    for text, right, needs in rows:
        name, args, reply, seconds = _ask(engine, text)
        found = json.dumps(args, ensure_ascii=False).lower()
        ok = name in right.split() and _fits(needs, found)
        results.append(ok)
        print(f"{'ok  ' if ok else 'MISS'} {seconds:5.0f}s  {text}  ->  {name} {found if args else reply[:110]!r}", flush=True)
    return results


def run_talk(engine: Any, rows: list[list[str]]) -> list[bool]:
    results = []
    for text, wanted, most in rows:
        name, _, reply, seconds = _ask(engine, text)
        low = reply.lower().replace("\u2019", "'")
        why = ("used a tool" if name != "-" else "shows the hidden note" if "[context" in low or "first decide" in low else "cliche" if _CLICHES.search(low) else "too long" if len(low.split()) > int(most)
               else "missed the feeling" if wanted and not any(w in low for w in wanted.split()) else "")
        results.append(not why)
        print(f"{'ok  ' if not why else 'MISS'} {seconds:5.0f}s  {text}  ->  {name if name != '-' else reply!r} {why}", flush=True)
    return results


def run_code(model: str, rows: list[list[str]], three: Path | None) -> list[bool]:
    from actions import page_3d
    from core import agent_skills
    results = []
    for i, (text,) in enumerate(rows, 1):
        files: dict[str, str] = {}
        tries: list[str] = []
        engine = _engine(model)

        def run(name: str, args: dict[str, Any] | None = None, **_: Any) -> str:
            args = args or {}
            if name == "use_skill":
                return agent_skills.use_skill(args)
            if name == "write_3d_page":
                page = page_3d.render(args)
                problem = page_3d.check(page, three)
                tries.append(problem or "")
                if problem:
                    print("       sent back:", problem[:200], flush=True)
                    return f"Not saved, because the page has an error: {problem}\nFix it and call write_3d_page again with all of the code."
                files[page_3d.target(args)] = page
                return "Created. It was opened in a browser and works."
            if name == "write_code":
                files[str(args.get("path"))] = str(args.get("content"))
                return f"Wrote {args.get('path')}."
            if name == "edit_code":
                path, old = str(args.get("path")), str(args.get("old"))
                if old not in files.get(path, ""):
                    return "That text is not in the file."
                files[path] = files[path].replace(old, str(args.get("new")))
                return f"Changed {path}."
            return files.get(str(args.get("path")), "Nothing here yet.") if name == "read_code" else "The workspace is empty."
        engine._dispatcher.run = run
        started = time.monotonic()
        try:
            engine._turn(text, "user", False, [])
        except Exception as e:
            print("      ", e)
        page = next((c for p, c in files.items() if p.endswith(".html")), "")
        saved = PAGES / f"{re.sub(r'[^a-z0-9.]+', '-', model.lower())}-{i}.html"
        saved.parent.mkdir(exist_ok=True)
        saved.write_text(page, encoding="utf-8")
        problem = page_3d.check(page, three, saved.with_suffix(".png")) if page else "no page was written"
        if problem is None:
            problem = "could not be tested here"
        results.append(not problem)
        print(f"{'ok  ' if not problem else 'MISS'} {time.monotonic() - started:5.0f}s  {text}  ->  {saved.name} after {len(tries)} tries {problem}", flush=True)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Measure how well a language model works inside ROSE.")
    parser.add_argument("--model")
    parser.add_argument("--only", choices=["tools", "talk", "code"])
    parser.add_argument("--three", type=Path, help="folder with the three npm package, to test pages without internet")
    args = parser.parse_args()

    from core import learning, llm_client
    from core.prompting import build_system_prompt, select_tools
    from memory import db, memory_manager
    config = json.loads(llm_client.CONFIG_PATH.read_text(encoding="utf-8")) if llm_client.CONFIG_PATH.exists() else {}
    if args.model:
        config["llm_model"] = args.model
    with tempfile.TemporaryDirectory() as folder:
        # A copy of the settings and an empty memory, so results are comparable and nothing personal is changed.
        llm_client.CONFIG_PATH = Path(folder) / "config.json"
        llm_client.CONFIG_PATH.write_text(json.dumps(config), encoding="utf-8")
        for module, name in ((memory_manager, "MEMORY_PATH"), (learning, "LESSONS_FILE"), (db, "DB_PATH")):
            if hasattr(module, name):
                setattr(module, name, Path(folder) / getattr(module, name).name)
        engine = _engine(llm_client.get_llm_settings()[1])
        started = time.monotonic()
        llm_client.warmup_model(build_system_prompt(), select_tools(""))
        print(f"Model: {llm_client.get_llm_settings()[1]}, loaded in {time.monotonic() - started:.0f}s", flush=True)
        for part, run, table in (("tools", run_tools, TOOLS), ("talk", run_talk, TALK)):
            if args.only in (None, part):
                started = time.monotonic()
                results = run(engine, _rows(table))
                print(f"== {part}: {sum(results)} of {len(results)}, {(time.monotonic() - started) / len(results):.0f}s each\n", flush=True)
        if args.only in (None, "code"):
            results = run_code(llm_client.get_llm_settings()[1], _rows(CODE), args.three)
            print(f"== code: {sum(results)} of {len(results)}\n", flush=True)
        db.get_db().close()


if __name__ == "__main__":
    main()
