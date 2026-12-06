import json
from pathlib import Path

from vcu_studio.factory import publish


def test_caption_comes_from_the_script_or_falls_back_to_its_title() -> None:
    own = {"title": "T", "caption": "Câu chốt nè", "hashtags": ["#a", "b", "#c"]}
    assert publish.caption_for(own) == ("Câu chốt nè", "#a #b #c")
    plain = {"title": "Chiếc Ghế", "summary": "x" * 400}
    caption, tags = publish.caption_for(plain)
    assert caption == "Chiếc Ghế" and tags == " ".join(publish.TAGS)
    assert publish.caption_for(plain, 21)[0] == "[Hồi 03] [Tập 21] Chiếc Ghế"
    assert publish.caption_for(own, 21)[0] == "Câu chốt nè"
    assert publish.caption_for({}) == ("Anh em Vườn Cừa", " ".join(publish.TAGS))
    long = {"caption": "y" * 500}
    assert len(publish.caption_for(long)[0]) == publish.MAX_CAPTION


def test_posted_episodes_are_remembered_and_counted_per_day(root: Path) -> None:
    now = 1_000_000.0
    assert publish.posted(root) == {} and publish.posted_today(root, now) == 0
    publish.record(root, 3, now - 100_000)
    publish.record(root, 4, now - 10)
    assert set(publish.posted(root)) == {3, 4}
    assert publish.posted_today(root, now) == 1
    file = root / "data" / publish.POSTED_FILE
    assert json.loads(file.read_text()) == {"3": now - 100_000, "4": now - 10}
