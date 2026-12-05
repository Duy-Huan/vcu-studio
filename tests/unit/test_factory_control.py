import json
from pathlib import Path

from vcu_studio.factory import control
from vcu_studio.factory import episodes as ep
from vcu_studio.factory.config import FactoryConfig
from vcu_studio.factory.stories import StoryCatalog

NOW = 5_000.0


class Git:
    def run(self, cmd: list[str]) -> str:
        if "ls-tree" in cmd:
            return "stories/season_02/ep_011.json\n"
        return json.dumps(
            {"title": "From stories", "hook": [{"character_id": "be_na", "text": "Xin chao", "action": "waves"}]}
        )


def _state(root: Path, committed: int = 10) -> None:
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "universe_state.json").write_text(json.dumps({"episode_count": committed}))


def test_pause_approve_hold_and_release(root: Path) -> None:
    control.set_paused(root, True)
    assert (root / "data" / "factory.pause").exists()
    control.set_paused(root, False)
    assert not (root / "data" / "factory.pause").exists()
    control.approve(root, 12)
    assert (ep.episode_dir(root, 12) / ".approved").exists()
    control.put_hold(root, 12, "look at shot 3")
    assert ep.read_hold(root, 12) == ["look at shot 3"]
    assert control.release(root, 12) is True and control.release(root, 12) is False


def test_season_progress_counts_committed_episodes() -> None:
    table = control.seasons(11, 42)
    assert table[0] == {"season": 1, "total": 10, "committed": 10}
    assert table[1] == {"season": 2, "total": 10, "committed": 1}
    assert [row["season"] for row in table] == [1, 2, 3, 4]


def test_snapshot_shows_queue_lanes_and_whether_the_factory_is_alive(root: Path) -> None:
    _state(root)
    cfg = FactoryConfig(last_episode=14)
    idle = control.snapshot(root, cfg, lambda: NOW)
    assert idle["factory_running"] is False and idle["lanes"] == {} and idle["committed"] == 10
    assert [q["number"] for q in idle["queue"]] == [11, 12, 13, 14]
    (root / "data" / "factory_state.json").write_text(
        json.dumps(
            {
                "updated": NOW - 5,
                "lanes": {"gpu": None},
                "colab_up": True,
                "colab_units": {"balance": 3},
                "events": ["e"],
            }
        )
    )
    folder = ep.episode_dir(root, 12)
    (folder / "storyboard").mkdir(parents=True)
    (folder / "storyboard" / "storyboard.png").write_text("x")
    control.put_hold(root, 13, "why")
    snap = control.snapshot(root, cfg, lambda: NOW)
    assert snap["factory_running"] is True and snap["colab_up"] is True and snap["events"] == ["e"]
    assert [q["board"] for q in snap["queue"]] == [False, True, False, False]
    assert snap["held"] == [13] and snap["paused"] is False and snap["review_boards"] is False


def test_story_preview_reads_the_built_script_first_then_the_stories_branch(root: Path) -> None:
    catalog = StoryCatalog(Git())
    from_branch = control.story_preview(root, 11, catalog)
    assert from_branch["source"] == "stories" and from_branch["title"] == "From stories"
    assert from_branch["lines"] == [
        {
            "index": 0,
            "section": "hook",
            "speaker": "be_na",
            "text": "Xin chao",
            "action": "waves",
            "beat": "",
            "shot": False,
        }
    ]
    folder = ep.episode_dir(root, 11)
    folder.mkdir(parents=True)
    (folder / "script.json").write_text(
        json.dumps({"title": "Built", "caption": "c", "location_id": "l", "new_setup": "n"})
    )
    built = control.story_preview(root, 11, catalog)
    assert (built["source"], built["title"], built["location"], built["season"]) == ("output", "Built", "l", 2)
    assert built["lines"] == [] and built["pays_off"] is None


def test_the_snapshot_carries_a_short_preflight(root: Path) -> None:
    _state(root)
    cfg = FactoryConfig(last_episode=14)
    assert control.snapshot(root, cfg, lambda: NOW)["preflight"] == {}
    errors = {str(n): [{"code": "X", "message": "m"}] for n in range(20, 40)}
    (root / "data" / "factory_preflight.json").write_text(
        json.dumps({"updated": 5.0, "from": 11, "to": 50, "errors": errors, "warnings": {"21": []}})
    )
    short = control.snapshot(root, cfg, lambda: NOW)["preflight"]
    assert (short["error_episodes"], short["warning_episodes"], short["from"]) == (20, 1, 11)
    assert list(short["errors"]) == [str(n) for n in range(20, 32)]  # only the first twelve


def test_the_snapshot_lists_the_latest_alerts(root: Path) -> None:
    from vcu_studio.factory.alerts import Alerts

    _state(root)
    Alerts(root).send("hold", "episode 12 is held", "12")
    assert [a["kind"] for a in control.snapshot(root, FactoryConfig(last_episode=14), lambda: NOW)["alerts"]] == [
        "hold"
    ]


def test_throughput_projects_the_end_of_the_season_and_of_the_run(root: Path) -> None:
    from vcu_studio.factory import colab

    assert (
        control.throughput(root, 10, 30, NOW)["per_day"] == 0.0
        and control.throughput(root, 10, 30, NOW)["days_to_last"] is None
    )
    colab.record(root, 300.0, 9.6, 10, NOW - 7200)
    colab.record(root, 290.0, 9.6, 12, NOW)  # 2 episodes in 2 hours = 24 a day
    got = control.throughput(root, 12, 30, NOW)
    assert got["episodes_24h"] == 2 and got["per_day"] == 24.0 and got["season"] == 2
    assert got["to_end_of_season"] == 8 and got["hours_to_end_of_season"] == 8.0 and got["days_to_last"] == 0.8
    assert control.throughput(root, 30, 30, NOW)["to_end_of_season"] == 0  # the run is over


def test_drive_status_reports_the_host_copy_and_when_it_is_late(root: Path) -> None:
    from vcu_studio.factory.drive import drive_status

    assert drive_status(root, NOW) == {"known": False}
    (root / "data").mkdir(exist_ok=True)
    report = {"updated": NOW - 60, "delivered_to": 9, "missing": [], "committed": 9}
    (root / "data" / "drive_sync.json").write_text(json.dumps(report))
    assert drive_status(root, NOW)["late"] is False
    (root / "data" / "drive_sync.json").write_text(json.dumps({**report, "missing": [8]}))
    assert drive_status(root, NOW)["late"] is True
    (root / "data" / "drive_sync.json").write_text(json.dumps({**report, "updated": NOW - 4000}))
    assert (
        drive_status(root, NOW)["late"] is True
        and control.snapshot(root, FactoryConfig(last_episode=14), lambda: NOW)["drive"]["known"]
    )
