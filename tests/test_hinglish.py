"""Hindi and Hinglish: finding the right tool, instant commands, the voice and speech recognition."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from core.fast_intents import match_fast_intent
from core.hinglish import for_voice, is_hindi, reply_rule
from core.prompting import build_system_prompt, select_tools

REQUESTS = [
    ("kal subah 7 baje utha dena", "reminder"),
    ("मुझे कल सुबह सात बजे जगा देना", "reminder"),
    ("doctor ke appointment ki yaad dila dena shaam ko", "reminder"),
    ("har din subah news suna diya karo", "schedule_task"),
    ("हर सोमवार को रिपोर्ट भेजना", "schedule_task"),
    ("bahar kitni garmi hai", "weather_report"),
    ("क्या आज बारिश होगी", "weather_report"),
    ("chhata le jaun kya aaj", "weather_report"),
    ("Riya ko bol do main late ho jaunga", "send_message"),
    ("mummy ko message bhej do ki pahunch gaya", "send_message"),
    ("पापा को व्हाट्सएप करो", "send_message"),
    ("arijit ke gaane laga do", "youtube_video"),
    ("कोई अच्छा गाना बजाओ", "youtube_video"),
    ("hall ki light band kar do", "smart_home"),
    ("पंखा चालू करो", "smart_home"),
    ("AC ka temperature 24 karo", "smart_home"),
    ("mera inbox check karo", "read_connector"),
    ("aaj koi meeting hai kya", "read_connector"),
    ("कल का कैलेंडर दिखाओ", "read_connector"),
    ("goa ki sasti flight dhundo", "flight_finder"),
    ("दिल्ली की फ्लाइट कितने की है", "flight_finder"),
    ("ek todo app bana do", "write_code"),
    ("एक टिप कैलकुलेटर बनाओ", "write_code"),
    ("is code mein kya galti hai", "read_code"),
    ("mera program crash ho raha hai theek karo", "read_code"),
    ("test chala ke dekho", "run_command"),
    ("is pdf ka saar batao", "file_processor"),
    ("इस दस्तावेज़ को संक्षेप में बताओ", "file_processor"),
    ("mere contract mein kutte ke baare mein kya likha hai", "knowledge_search"),
    ("pichli baar humne kya baat ki thi", "recall_chats"),
    ("पिछले हफ्ते हमने क्या तय किया था", "recall_chats"),
    ("laptop slow kyun chal raha hai", "system_status"),
    ("battery kitni bachi hai", "system_status"),
    ("screen pe kya likha hai", "screen_process"),
    ("is photo mein kya likha hai padho", "ocr"),
    ("ek billi ki tasveer banao", "generate_image"),
    ("achhe phones compare karke batao", "deep_research"),
    ("purana address bhool jao", "forget_memory"),
    ("yaad rakhna mujhe mungfali se allergy hai", "save_memory"),
    ("aaj ka briefing do", "daily_briefing"),
]


@pytest.mark.parametrize("text,tool", REQUESTS)
def test_the_right_tool_is_offered(text, tool):
    assert tool in [t["function"]["name"] for t in select_tools(text)]


@pytest.mark.parametrize("text", [
    "play kal ho naa ho", "do you have the time", "play tum hi ho", "I am the main man in Maine",
    "where is the main gate to the car park", "open the menu and set the time to 10", "", "123",
    "he has a mere two apps to use on the bus", "put the band on the desktop"])
def test_english_stays_english(text):
    assert not is_hindi(text) and for_voice(text) == text and reply_rule(text) == ""


@pytest.mark.parametrize("text,tool,args", [
    ("volume 40 kar do", "computer_settings", {"action": "volume_set", "value": 40}),
    ("वॉल्यूम ३० परसेंट कर दो", "computer_settings", {"action": "volume_set", "value": 30}),
    ("awaaz thodi kam karo", "computer_settings", {"action": "volume_down"}),
    ("आवाज़ बढ़ा दो", "computer_settings", {"action": "volume_up"}),
    ("mute karo", "computer_settings", {"action": "mute"}),
    ("chrome kholo please", "open_app", {"app_name": "chrome"}),
    ("यूट्यूब खोलो", "open_app", {"app_name": "youtube"}),
    ("kitne baje hain?", "", {}), ("समय क्या है", "", {}), ("aaj kya date hai", "", {})])
def test_instant_commands(text, tool, args):
    assert match_fast_intent(text)[:2] == (tool, args)


@pytest.mark.parametrize("text", ["darwaza kholo", "garage kholo", "gate kholo", "meri file kholo", "light band karo",
                                  "computer band karo", "kholo", "chrome & calc kholo"])
def test_other_requests_go_to_the_model(text):
    assert match_fast_intent(text) is None


def test_replies_use_the_same_script():
    assert "बजे" in match_fast_intent("कितने बजे हैं")[2] and "baje" in match_fast_intent("kitne baje hain")[2]
    assert "Devanagari script" in build_system_prompt("कल बारिश होगी क्या") and "No Devanagari" in build_system_prompt("kal barish hogi kya")
    assert "LANGUAGE FOR THIS REPLY" not in build_system_prompt("will it rain tomorrow")


def test_the_voice_gets_devanagari_for_hindi_words_only():
    assert for_voice("Maine file save kar di hai.") == "मैंने file save कर दी है."
    assert for_voice("Kal subah 7 baje yaad dila dunga.") == "कल सुबह 7 बजे याद दिला दूंगा."


@pytest.mark.parametrize("said,answer", [
    ("approve karo", "approve"), ("haan approve kar do", "approve"), ("अप्रूव करो", "approve"),
    ("reject karo", "reject"), ("mat karo", "reject"), ("कैंसल करो", "reject"),
    ("haan", None), ("approve mat karo", None), ("nahi approve karo", None), ("sab approve karo aur bhejo", None)])
def test_only_a_clear_answer_approves(broker, said, answer):
    assert broker.match_reply(said) == answer


def test_hinglish_taken_for_urdu_is_heard_again_as_hindi():
    from core.stt import MIXED, WhisperSTT
    asked: list[Any] = []

    class Model:
        def __init__(self, first: str, odds: list[tuple[str, float]]) -> None:
            self.first, self.odds = first, odds

        def transcribe(self, audio: Any, language: str | None = None, **_: Any) -> Any:
            asked.append(language)
            return [SimpleNamespace(text=language or "first")], SimpleNamespace(language=language or self.first, all_language_probs=self.odds)

    engine = WhisperSTT.__new__(WhisperSTT)
    engine._mixed, engine._language = True, MIXED
    for first, odds, heard in [("ur", [("ur", .6), ("hi", .3), ("en", .1)], "hi"), ("cy", [("cy", .5), ("en", .3), ("hi", .1)], "en"), ("hi", [], "first")]:
        engine._model = Model(first, odds)
        assert engine.transcribe(np.zeros(16000, np.float32)) == heard
    assert asked == [None, "hi", None, "en", None]


def test_the_whole_reply_uses_one_voice():
    from core.local_orchestrator import Speaker
    speaker = Speaker({"tts_engine": "off"}, lambda on: None)
    speaker.enabled = True
    speaker.say("All done.")
    speaker.hindi = True
    speaker.say("Done.")
    assert [speaker._queue.get()[1] for _ in range(2)] == [False, True]
