import json
from pathlib import Path

import pytest

from vcu_studio.core.runner import CommandError
from vcu_studio.factory import episodes as ep
from vcu_studio.factory.service import FactoryService, ServiceError
from vcu_studio.factory.stories import StoryError


class Catalog:
    def __init__(self, numbers: list[int]) -> None:
        self.numbers, self.broken = numbers, False

    def episodes(self) -> list[int]:
        if self.broken:
            raise StoryError("no stories")
        return self.numbers

    def paths(self) -> dict[int, str]:
        return {n: f"stories/ep_{n:03d}.json" for n in self.numbers}

    def load(self, episode: int) -> dict:  # type: ignore[type-arg]
        return {"title": f"Story {episode}", "hook": []}


class Runner:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.fail = False

    def run(self, cmd: list[str]) -> str:
        self.calls.append(cmd)
        if self.fail:
            raise CommandError("no session")
        return ""


@pytest.fixture
def svc(root: Path) -> FactoryService:
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "universe_state.json").write_text(json.dumps({"episode_count": 12}))
    return FactoryService(root, Catalog(list(range(1, 31))), Runner(), now=lambda: 100.0)  # type: ignore[arg-type]


def test_produce_orders_a_list_a_season_or_everything_up_to_an_episode(svc: FactoryService, root: Path) -> None:
    assert svc.produce("web", episodes=[14, 13, 5])["episodes"] == [14, 13]  # committed ones are left out
    assert svc.produce("ai", season=3)["episodes"] == list(range(21, 31))
    assert svc.produce("cli", until=15)["episodes"] == [13, 14, 15]
    assert [r["action"] for r in svc.audit_log()] == ["produce"] * 3
    assert svc.audit_log(1)[0]["by"] == "cli" and svc.audit_log(episode=21)[0]["args"]["episodes"][0] == 21


def test_produce_refuses_what_cannot_be_made(svc: FactoryService) -> None:
    with pytest.raises(ServiceError, match=r"no script .* \[40\]"):
        svc.produce("web", episodes=[40])
    with pytest.raises(ServiceError, match="at least one"):
        svc.produce("web", episodes=[1, 2])  # all committed: nothing left to order
    with pytest.raises(ServiceError, match="at most 12"):
        svc.produce("web", episodes=list(range(13, 26)))
    svc.catalog.broken = True  # type: ignore[attr-defined]
    with pytest.raises(ServiceError, match="no stories"):
        svc.produce("web", episodes=[13])


def test_production_for_a_season_with_no_catalog(root: Path) -> None:
    svc = FactoryService(root, Catalog([]), Runner())  # type: ignore[arg-type]
    with pytest.raises(ServiceError, match="at least one"):
        svc.produce("web", season=2)


def test_control_actions_are_audited(svc: FactoryService, root: Path) -> None:
    svc.pause("web", True)
    svc.pause("web", False)
    svc.approve("ai", 13)
    svc.hold("ai", 13, "odd")
    assert svc.release("ai", 13) is True and svc.release("ai", 13) is False
    assert svc.cancel("web", 13) is False
    assert [r["action"] for r in svc.audit_log(10)] == [
        "pause",
        "resume",
        "approve",
        "hold",
        "release",
        "release",
        "cancel",
    ]
    assert svc.set_setting("web", "colab_gpu", "l4") == {"colab_gpu": "L4"}
    with pytest.raises(ServiceError, match="cannot be changed"):
        svc.set_setting("ai", "drive_dir", "/")
    assert svc.settings_view()["colab_gpu"] == "L4" and svc.settings_view()["colab_session"] == "vcu-a100"


def test_retake_and_colab_stop(svc: FactoryService, root: Path) -> None:
    with pytest.raises(ServiceError, match="no script"):
        svc.retake("ai", 13, 0)
    folder = ep.episode_dir(root, 13)
    folder.mkdir(parents=True)
    (folder / "script.json").write_text(json.dumps({"hook": [{"shot": {"take": 1}}]}))
    assert svc.retake("ai", 13, 0)["take"] == 2
    assert svc.audit_log(1)[0]["args"]["take"] == 2
    assert svc.colab_stop("web") is True and svc.runner.calls == [["vcu-colab", "stop", "-s", "vcu-a100"]]  # type: ignore[attr-defined]
    svc.runner.fail = True  # type: ignore[attr-defined]
    assert svc.colab_stop("web") is False


def test_reading_an_episode(svc: FactoryService, root: Path) -> None:
    folder = ep.episode_dir(root, 13)
    assert svc.storyboard_path(13) is None and svc.frames(13) == []
    (folder / "storyboard").mkdir(parents=True)
    (folder / "storyboard" / "storyboard.png").write_text("x")
    (folder / "qc").mkdir()
    (folder / "qc" / "qc_report.json").write_text('{"clips": []}')
    for name in ("seg_000_a_f1.png", "seg_000_a_f2.png", "seg_001_b_f1.png"):
        (folder / "qc" / name).write_text("x")
    info = svc.episode(13)
    assert (info["stage"], info["storyboard"], info["video"], info["qc"]) == (
        "scripted" if False else "boarded",
        True,
        False,
        {"clips": []},
    )
    assert [p.name for p in svc.frames(13)] == ["seg_000_a_f1.png", "seg_000_a_f2.png", "seg_001_b_f1.png"]
    assert [p.name for p in svc.frames(13, "seg_000_a.mp4")] == ["seg_000_a_f1.png", "seg_000_a_f2.png"]
    assert svc.storyboard_path(13) == folder / "storyboard" / "storyboard.png"
    assert svc.story(13)["title"] == "Story 13" and svc.status()["committed"] == 12
    assert svc.episode(14)["qc"] is None


def test_the_preflight_report_is_all_of_it_or_one_episode(svc: FactoryService, root: Path) -> None:
    assert svc.preflight_report() == {} and svc.preflight_report(13) == {}
    (root / "data" / "factory_preflight.json").write_text(
        json.dumps(
            {
                "errors": {"13": [{"code": "BAD_SETUP", "message": "m"}]},
                "warnings": {"14": [{"code": "ACTION_REPLACED", "message": "w"}]},
            }
        )
    )
    assert "errors" in svc.preflight_report()
    assert svc.preflight_report(13) == {
        "episode": 13,
        "errors": [{"code": "BAD_SETUP", "message": "m"}],
        "warnings": [],
    }
    assert (
        svc.preflight_report(14)["warnings"][0]["code"] == "ACTION_REPLACED"
        and svc.preflight_report(15)["errors"] == []
    )


def test_the_storyboard_map_tells_which_line_draws_which_picture(svc: FactoryService, root: Path) -> None:
    from vcu_studio.engines.tts_engine import TimelineEntry  # noqa: F401

    assert svc.storyboard_map(13) == []  # nothing drawn yet
    folder = ep.episode_dir(root, 13)
    shot = {"characters": ["cau_vang"], "staging": "x", "framing": "medium"}
    lines = [{"character_id": "cau_vang", "text": "một hai ba", "shot": dict(shot)} for _ in range(8)]
    lines[2]["beat"] = {"description": "a chair breaks", "seconds": 3.0, "shot": dict(shot)}
    del lines[6]["shot"]  # a line without a shot has no picture
    script = {
        "title": "t",
        "topic": "t",
        "summary": "s",
        "location_id": "quan_tra_da_dau_ngo",
        "characters": ["cau_vang"],
        "hook": lines[:1],
        "banter": lines[1:5],
        "twist": lines[5:7],
        "post_credit": lines[7:],
        "new_setup": "n",
    }
    folder.mkdir(parents=True)
    (folder / "script.json").write_text(json.dumps(script))
    timeline = [
        {
            "index": i,
            "layer": ("hook" if i == 0 else "banter" if i < 5 else "twist" if i < 7 else "post_credit"),
            "character_id": "cau_vang",
            "text": "x",
            "start": i * 8.0,
            "end": i * 8.0 + 7.0,
            "wav": "w.wav",
        }
        for i in range(8)
    ]
    (folder / "tmp").mkdir()
    (folder / "tmp" / "tts.json").write_text(
        json.dumps({"timeline": timeline, "dialogue_wav": "d.wav", "total_sec": 64.0})
    )
    pictures = svc.storyboard_map(13)
    assert [p["line"] for p in pictures][:5] == [0, 1, 2, 2, 3] and pictures[3][
        "part"
    ] == "beat"  # the beat of line 2 is its own picture
    assert {p["speaker"] for p in pictures} <= {"cau_vang", None} and pictures[0]["picture"] == 0


def test_job_logs_list_and_read_only_known_names(svc: FactoryService, root: Path) -> None:
    assert svc.job_logs() == []
    folder = root / "output" / "factory_logs"
    folder.mkdir(parents=True)
    (folder / "render_012_colab.log").write_text("\n".join(f"line {i}" for i in range(200)))
    (folder / "notes.txt").write_text("x")
    assert svc.job_logs() == ["render_012_colab.log"]
    assert svc.job_log("render_012_colab.log", 3) == "line 197\nline 198\nline 199"
    for bad in ("notes.txt", "../../etc/passwd", "board_001_gpu.log"):
        with pytest.raises(ServiceError):
            svc.job_log(bad)


def test_set_action_is_audited_and_refused_without_a_script(svc: FactoryService, root: Path) -> None:
    with pytest.raises(ServiceError, match="no script"):
        svc.set_action("mcp", 13, 0, "waves")
    folder = ep.episode_dir(root, 13)
    folder.mkdir(parents=True)
    (folder / "script.json").write_text(
        json.dumps({"hook": [{"character_id": "a", "text": "t"}], "banter": [], "twist": [], "post_credit": []})
    )
    assert svc.set_action("mcp", 13, 0, "waves")["action"] == "waves"
    assert svc.audit_log(5)[-1]["action"] == "set_action"
