"""Playing a song opens the first real video, and no function is called that doesn't exist."""
from types import SimpleNamespace

from actions import youtube_video as yt


def test_play_opens_the_first_video(monkeypatch):
    opened = []
    page = '"videoId":"shortshort1" "/shorts/shortshort1" "videoId":"abcdefghijk"'
    monkeypatch.setattr(yt.requests, "get", lambda *a, **k: SimpleNamespace(text=page))
    monkeypatch.setattr(yt, "_open_url", opened.append)
    assert "Playing" in yt.youtube_video({"action": "play", "query": "lofi"})
    assert opened == ["https://www.youtube.com/watch?v=abcdefghijk"]


def test_the_video_id_is_found_in_every_kind_of_link():
    for link in ("https://youtu.be/abcdefghijk", "https://www.youtube.com/watch?v=abcdefghijk&t=3", "https://youtube.com/shorts/abcdefghijk"):
        assert yt._extract_video_id(link) == "abcdefghijk"
