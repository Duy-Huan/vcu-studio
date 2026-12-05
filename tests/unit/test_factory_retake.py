import json
from pathlib import Path

import pytest

from vcu_studio.factory import episodes as ep
from vcu_studio.factory.retake import MAX_TAKE, RetakeError, retake, set_action


def _script(root: Path, n: int = 13) -> Path:
    folder = ep.episode_dir(root, n)
    (folder / "storyboard").mkdir(parents=True)
    (folder / "storyboard" / "storyboard.png").write_text("png")
    (folder / "qc").mkdir()
    (folder / ".hold").write_text('["x"]')
    (folder / ".reviewed").write_text("")
    ep.final_video(root, n).write_text("video")

    def line(shot: dict, beat: dict | None = None) -> dict:  # type: ignore[type-arg]
        return {"character_id": "a", "text": "t", "action": "a", "shot": shot, **({"beat": beat} if beat else {})}

    story = {
        "hook": [line({"take": 1})],
        "banter": [
            line({"take": 2}, {"description": "b", "shot": {"take": 1}}),
            {"character_id": "a", "text": "t", "action": "a"},
        ],
        "twist": [],
        "post_credit": [line({"staging": "x"})],
    }
    (folder / "script.json").write_text(json.dumps(story))
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "universe_state.json").write_text(json.dumps({"episode_count": 12}))
    return folder / "script.json"


def test_a_retake_raises_the_take_of_one_shot_and_resets_the_episode(root: Path) -> None:
    script = _script(root)
    assert retake(root, 13, 1) == {"episode": 13, "line": 1, "part": "line", "take": 3, "staging_changed": False}
    assert retake(root, 13, 1, "beat")["take"] == 2
    assert retake(root, 13, 3)["take"] == 2  # a shot without a take counts as take 1
    data = json.loads(script.read_text())
    assert data["banter"][0]["shot"]["take"] == 3 and data["hook"][0]["shot"]["take"] == 1
    folder = ep.episode_dir(root, 13)
    assert not (folder / "storyboard" / "storyboard.png").exists() and not ep.final_video(root, 13).exists()
    assert not (folder / ".hold").exists() and not (folder / "qc").exists() and not (folder / ".reviewed").exists()


def test_retakes_are_refused_when_they_make_no_sense(root: Path) -> None:
    _script(root)
    with pytest.raises(RetakeError, match="already committed"):
        retake(root, 12, 0)
    with pytest.raises(RetakeError, match="no script"):
        retake(root, 14, 0)
    with pytest.raises(RetakeError, match="line must be 0-3"):
        retake(root, 13, 9)
    with pytest.raises(RetakeError, match="no beat shot"):
        retake(root, 13, 0, "beat")
    with pytest.raises(RetakeError, match="no wide shot"):
        retake(root, 13, 0, "wide")
    with pytest.raises(RetakeError, match="no line shot"):
        retake(root, 13, 2)  # that line has no shot at all
    for _ in range(MAX_TAKE - 1):
        retake(root, 13, 0)
    with pytest.raises(RetakeError, match="already has 4 takes"):
        retake(root, 13, 0)
    (ep.episode_dir(root, 13) / ".render.claim").write_text("1")
    with pytest.raises(RetakeError, match="job is running"):
        retake(root, 13, 1)


def test_a_retake_can_restage_the_shot(root: Path) -> None:
    path = _script(root)
    done = retake(root, 13, 0, "line", "  only the cat, at the counter ")
    assert done["staging_changed"] is True
    assert json.loads(path.read_text())["hook"][0]["shot"]["staging"] == "only the cat, at the counter"
    assert retake(root, 13, 3, "line", "   ")["staging_changed"] is False  # blank text changes nothing


def test_set_action_changes_the_action_and_the_shot_and_resets_the_drawing(root: Path) -> None:
    path = _script(root)
    done = set_action(root, 13, 0, " pours tea with a small smile ")
    script = json.loads(path.read_text())
    assert done == {"episode": 13, "line": 0, "action": "pours tea with a small smile"}
    assert (
        script["hook"][0]["action"] == "pours tea with a small smile"
        and script["hook"][0]["shot"]["staging"] == done["action"]
    )
    assert script["hook"][0]["shot"]["take"] == 2  # drawn again
    assert not (ep.episode_dir(root, 13) / "storyboard" / "storyboard.png").exists()
    set_action(root, 13, 2, "shrugs")  # a line without a shot only gets its action
    assert json.loads(path.read_text())["banter"][1]["action"] == "shrugs"
    with pytest.raises(RetakeError, match="line must be"):
        set_action(root, 13, 9, "x")
    with pytest.raises(RetakeError, match="empty"):
        set_action(root, 13, 0, "  ")
    with pytest.raises(RetakeError, match="already committed"):
        set_action(root, 12, 0, "x")
    with pytest.raises(RetakeError, match="no script"):
        set_action(root, 14, 0, "x")
    (ep.episode_dir(root, 13) / ".render.claim").write_text("1")
    with pytest.raises(RetakeError, match="job is running"):
        set_action(root, 13, 0, "x")
