"""3D pages: the model writes only the scene, and a page with an error is never saved."""
import pytest

from actions import coder, page_3d
from core.llm_client import _options
from core.prompting import build_system_prompt, select_tools, turn_context


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(coder, "workspace", lambda: tmp_path)
    return tmp_path


def test_a_working_page_is_saved_and_a_broken_one_is_not(folder, dispatcher, monkeypatch):
    monkeypatch.setattr(page_3d, "check", lambda page: "foo is not defined")
    assert "Not saved" in dispatcher.run("write_3d_page", {"path": "a", "code": "foo();"}) and not (folder / "a").exists()
    monkeypatch.setattr(page_3d, "check", lambda page: "")
    assert "works" in dispatcher.run("write_3d_page", {"path": "a", "title": "A<b", "code": "scene.add(x);"})
    page = (folder / "a/index.html").read_text()
    assert "scene.add(x);" in page and "A&lt;b" in page and "{{" not in page


def test_replacing_a_page_waits_for_approval(folder, dispatcher, broker):
    (folder / "a.html").write_text("old")
    assert "NOT DONE YET" in dispatcher.run("write_3d_page", {"path": "a.html", "code": "scene.add(x);"})
    assert (folder / "a.html").read_text() == "old" and "scene.add" in broker.get_pending_approvals()[0]["preview"]["diff"]


@pytest.mark.parametrize("code", ["", "<html></html>", "const scene = new THREE.Scene();", "import * as THREE from 'three';"])
def test_what_the_page_already_has_is_refused(code):
    with pytest.raises(ValueError):
        page_3d.render({"code": code})


def test_the_start_of_the_prompt_stays_the_same():
    plain = [t["function"]["name"] for t in select_tools("hello")]
    coding = [t["function"]["name"] for t in select_tools("fix the bug in main.py")]
    assert coding[:len(plain)] == plain and "edit_code" in coding
    assert "edit_code" in [t["function"]["name"] for t in select_tools("thanks", keep=coding)]
    assert build_system_prompt() == build_system_prompt() and "build-3d-scene" in turn_context("make a 3js page")
    assert {**_options(1), "num_predict": 0} == {**_options(), "num_predict": 0}   # a difference would reload the model


def test_the_model_is_unloaded_after_the_chosen_minutes():
    from core.llm_client import _keep_alive
    from memory.config_manager import update_config
    assert _keep_alive() == -1
    for value, sent in ((5, "5m"), ("15", "15m"), (0, -1), ("soon", -1), (-3, -1)):
        update_config({"llm_keep_minutes": value})
        assert _keep_alive() == sent
