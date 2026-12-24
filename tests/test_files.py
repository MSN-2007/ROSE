"""The file tool, on real files. Only the language model and the speech model are stand-ins."""
from __future__ import annotations

import shutil
import subprocess
import wave
from pathlib import Path

import pytest

from actions import file_processor as fp

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")


def run(path: Path, action: str = "", **params: object) -> str:
    return fp.file_processor({"file_path": str(path), "action": action, **params})


@pytest.fixture
def asked(monkeypatch):
    """Every prompt sent to the model."""
    from types import SimpleNamespace
    prompts: list = []

    class Model:
        def generate_content(self, contents):
            prompts.append(contents)
            return SimpleNamespace(text="model reply")
    monkeypatch.setattr(fp, "_gemini_client", Model)
    return prompts


@pytest.fixture
def table(tmp_path):
    path = tmp_path / "people.csv"
    path.write_text("name,age\nZoë,30\nAdam,4\nMia,30\n", encoding="utf-8")
    return path


def make_pdf(path: Path, text: str) -> None:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
               b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
               b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
               b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (n, body)
    start = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    path.write_bytes(out + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % start)


def test_pdf_text_and_page_count(tmp_path, asked):
    pdf = tmp_path / "letter.pdf"
    make_pdf(pdf, "Dear reader")
    assert "1 page" in run(pdf, "info")
    run(pdf, "extract_text")
    assert "Dear reader" in (tmp_path / "letter_text.txt").read_text(encoding="utf-8")
    run(pdf, "summarize")
    assert "Dear reader" in asked[-1]
    run(pdf, "", instruction="Who is it for?")
    assert "Who is it for?" in asked[-1] and "Dear reader" in asked[-1]


def test_csv_reads_filters_and_sorts(table, tmp_path):
    assert "Rows: 3" in run(table, "info")
    assert "2 rows match" in run(table, "filter", column="age", value="30")
    assert "1 row matches" in run(table, "filter", column="name", value="Adam")
    run(table, "sort", column="age")
    assert (tmp_path / "people_sorted.csv").read_text(encoding="utf-8").splitlines()[1] == "Adam,4"
    assert "not found" in run(table, "sort", column="height")


def test_a_sorted_spreadsheet_is_still_a_spreadsheet(table, tmp_path):
    import pandas as pd
    run(table, "convert", format="xlsx")
    book = tmp_path / "people_converted.xlsx"
    run(book, "sort", column="age")
    assert list(pd.read_excel(tmp_path / "people_converted_sorted.xlsx")["age"]) == [4, 30, 30]


def test_tab_separated_files_have_columns(tmp_path):
    path = tmp_path / "t.tsv"
    path.write_text("a\tb\n1\t2\n", encoding="utf-8")
    assert "Columns: 2" in run(path, "info")


def test_own_instructions_reach_the_model(tmp_path, table, asked):
    note = tmp_path / "note.txt"
    note.write_text("mail bob@example.com", encoding="utf-8")
    for path, action in ((note, "find_emails"), (note, "summarize"), (note, ""), (table, ""), (table, "analyze")):
        run(path, action, instruction="Find every email address")
        assert "Find every email address" in asked[-1], (path.name, action)
    run(note, "count the vowels")
    assert "count the vowels" in asked[-1]


def test_text_info_needs_no_model(tmp_path, asked):
    note = tmp_path / "note.txt"
    note.write_text("one two\nthree", encoding="utf-8")
    assert "3 words" in run(note, "info") and "2 lines" in run(note, "info")
    assert not asked


def test_xml_is_not_treated_as_json(tmp_path, asked):
    path = tmp_path / "a.xml"
    path.write_text("<list><item>tea</item></list>", encoding="utf-8")
    assert run(path, "validate").startswith("Valid XML")
    run(path, "analyze")
    assert "<item>tea</item>" in asked[-1]
    path.write_text("<list>", encoding="utf-8")
    assert run(path, "validate").startswith("Invalid XML")


def test_an_existing_file_is_never_overwritten(table, tmp_path):
    kept = tmp_path / "people_sorted.csv"
    kept.write_text("mine", encoding="utf-8")
    assert "people_sorted (2).csv" in run(table, "sort", column="age")
    assert kept.read_text(encoding="utf-8") == "mine"


def test_see_through_picture_converts_to_jpeg(tmp_path):
    from PIL import Image
    path = tmp_path / "logo.png"
    Image.new("RGBA", (4, 4), (255, 0, 0, 100)).save(path)
    for fmt in ("jpg", "jpeg"):
        assert "Saved" in run(path, "convert", format=fmt)


def test_failed_conversion_is_not_reported_as_saved(tmp_path, monkeypatch):
    broken = tmp_path / "film.mp4"
    broken.write_bytes(b"not a film")
    monkeypatch.setattr(fp.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(fp.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "Invalid data found"))
    for action in ("extract_audio", "trim", "extract_frame", "compress", "convert", "transcribe"):
        result = run(broken, action)
        assert "Saved" not in result and "Invalid data" in result, action


@needs_ffmpeg
def test_real_video_steps(tmp_path):
    film = tmp_path / "film.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=2:size=64x64:rate=5",
                    "-f", "lavfi", "-i", "sine=duration=2", str(film)], check=True, timeout=60)
    for action, name in (("extract_audio", "film_audio.mp3"), ("extract_frame", "film_frame_000001.jpg"),
                         ("compress", "film_compressed_crf28.mp4"), ("trim", "film_trim.mp4")):
        assert "Saved" in run(film, action, start="0", end="1")
        assert (tmp_path / name).stat().st_size > 0, action


def test_transcript_comes_from_the_speech_model_not_a_guess(tmp_path, monkeypatch, asked):
    path = tmp_path / "talk.wav"
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(b"\0\0" * 16000)
    heard = []
    monkeypatch.setattr("core.stt.transcribe_file", lambda p: heard.append(Path(p)) or "hello there")
    assert "hello there" in run(path, "transcribe")
    assert (tmp_path / "talk_transcript.txt").read_text(encoding="utf-8") == "hello there"
    assert heard == [path] and not asked
    monkeypatch.setattr("core.stt.transcribe_file", lambda p: "")
    assert "no speech" in run(path, "transcribe").lower()


def test_recordings_are_read_at_the_rate_the_speech_model_needs(tmp_path):
    from core.stt import read_audio
    path = tmp_path / "beep.wav"
    with wave.open(str(path), "wb") as w:
        w.setparams((2, 2, 8000, 0, "NONE", ""))
        w.writeframes(b"\0\x40" * 2 * 8000)   # one second, stereo, half volume
    audio = read_audio(path)
    assert audio.dtype.name == "float32" and abs(audio.size - 16000) < 200 and 0.4 < audio.max() < 0.6


def test_archive_cannot_write_outside_its_folder(tmp_path):
    import io
    import tarfile
    bad = tmp_path / "in" / "bad.tar"
    bad.parent.mkdir()
    with tarfile.open(bad, "w") as t:
        info = tarfile.TarInfo("../../escaped.txt")
        info.size = 1
        t.addfile(info, io.BytesIO(b"x"))
    assert "failed" in run(bad, "extract").lower()
    assert not (tmp_path / "escaped.txt").exists()
