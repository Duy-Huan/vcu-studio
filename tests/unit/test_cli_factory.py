import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from vcu_studio.cli import app
from vcu_studio.factory import control
from vcu_studio.factory import episodes as ep
from vcu_studio.factory.engine import Factory

runner = CliRunner()


def _state(root: Path, committed: int = 11) -> None:
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "universe_state.json").write_text(json.dumps({"episode_count": committed}))


def test_status_before_the_factory_ever_ran(root: Path) -> None:
    _state(root)
    r = runner.invoke(app, ["factory", "status", "--rows", "2"])
    assert r.exit_code == 0 and "NOT running" in r.output and "committed 11/426" in r.output
    assert "S1:10/10" in r.output and "ep012 queued" in r.output


def test_status_of_a_running_factory(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _state(root)
    control.put_hold(root, 13, "odd clips")
    now = 1_000.0
    (root / "data" / "factory_state.json").write_text(
        json.dumps(
            {
                "updated": now,
                "lanes": {"gpu": {"kind": "render", "episode": 12, "since": 1}, "colab": None},
                "colab_up": True,
                "colab_units": {"balance": 300.5, "rate": 9.59},
                "events": ["01-01 00:00 something happened"],
            }
        )
    )
    monkeypatch.setattr(control.time, "time", lambda: now)
    r = runner.invoke(app, ["factory", "status", "--rows", "3"])
    assert "factory running" in r.output and "gpu: render ep12" in r.output
    assert "colab: up, 300.5 units, 9.59/h" in r.output
    assert "HOLD: odd clips" in r.output and "something happened" in r.output
    control.set_paused(root, True)
    assert "(paused)" in runner.invoke(app, ["factory", "status"]).output


def test_the_control_commands(root: Path) -> None:
    assert "paused" in runner.invoke(app, ["factory", "pause"]).output
    assert (root / "data" / "factory.pause").exists()
    assert "resumed" in runner.invoke(app, ["factory", "resume"]).output
    assert "ep012 approved" in runner.invoke(app, ["factory", "approve", "12"]).output
    assert "ep012 held" in runner.invoke(app, ["factory", "hold", "12", "see shot 2"]).output
    assert ep.read_hold(root, 12) == ["see shot 2"]
    assert "ep012 released" in runner.invoke(app, ["factory", "release", "12"]).output
    assert "was not held" in runner.invoke(app, ["factory", "release", "12"]).output
    assert ep.read_hold(root, 12) == []
    runner.invoke(app, ["factory", "hold", "12"])
    assert ep.read_hold(root, 12) == ["held by hand"]


def test_run_builds_the_factory_from_config_and_options(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _state(root)
    (root / "data" / "world_bible.json").write_text(json.dumps({"characters": []}))
    seen: dict[str, object] = {}

    def fake_run(self: Factory, rounds: int | None = None, sleep: object = None) -> None:
        seen["cfg"] = self.cfg
        seen["built"] = self.prepare(99)  # no stories branch in the sandbox: cannot be built, and does not crash

    monkeypatch.setattr(Factory, "run", fake_run)
    r = runner.invoke(
        app, ["factory", "run", "--last", "30", "--no-colab", "--drive", str(root / "d"), "--colab-gpu", "L4"]
    )
    assert r.exit_code == 0 and "up to 30, local=True, colab=False (L4)" in r.output
    cfg = seen["cfg"]
    assert (cfg.last_episode, cfg.drive_dir, cfg.colab) == (30, str(root / "d"), False)  # type: ignore[attr-defined]


class FakeStories:
    def episodes(self) -> list[int]:
        return list(range(1, 31))


def _fake_service(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from vcu_studio import cli
    from vcu_studio.factory.service import FactoryService

    monkeypatch.setattr(
        cli, "_factory_service", lambda: FactoryService(root, FakeStories(), cli.make_runner(), now=lambda: 60.0)
    )  # type: ignore[arg-type]


def test_produce_cancel_set_and_audit(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _state(root, 12)
    _fake_service(root, monkeypatch)
    r = runner.invoke(app, ["factory", "produce", "--episodes", "13,14", "--device", "gpu"])
    assert r.exit_code == 0 and "order #1: episodes [13, 14] (gpu)" in r.output
    assert "episodes [13, 14, 15]" in runner.invoke(app, ["factory", "produce", "--until", "15"]).output
    assert "episodes [21" in runner.invoke(app, ["factory", "produce", "--season", "3"]).output
    bad = runner.invoke(app, ["factory", "produce", "--episodes", "99"])
    assert bad.exit_code == 1 and "ERROR: no script" in bad.output
    assert "removed from the orders" in runner.invoke(app, ["factory", "cancel", "13"]).output
    assert "was not ordered" in runner.invoke(app, ["factory", "cancel", "88"]).output
    assert "colab_min_balance = 55.0" in runner.invoke(app, ["factory", "set", "colab_min_balance", "55"]).output
    assert runner.invoke(app, ["factory", "set", "drive_dir", "/x"]).exit_code == 1
    log = runner.invoke(app, ["factory", "audit", "--limit", "3"]).output
    assert "cli" in log and "cancel" in log


def test_retake_and_token(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _state(root, 12)
    _fake_service(root, monkeypatch)
    folder = ep.episode_dir(root, 13)
    folder.mkdir(parents=True)
    (folder / "script.json").write_text(json.dumps({"hook": [{"shot": {"take": 1}}]}))
    assert "line 0 (line) is now take 2" in runner.invoke(app, ["factory", "retake", "13", "0"]).output
    assert runner.invoke(app, ["factory", "retake", "13", "7"]).exit_code == 1
    shown = runner.invoke(app, ["factory", "token"]).output
    token = (root / "data" / "mcp_token").read_text().strip()
    assert token in shown and "claude mcp add --transport http" in shown and "serverUrl" in shown
    rotated = runner.invoke(app, ["factory", "token", "--rotate"]).output
    assert token not in rotated and (root / "data" / "mcp_token").read_text().strip() in rotated
    assert "rotate_token" in runner.invoke(app, ["factory", "audit"]).output


def test_preflight_command_lists_the_episodes_with_findings(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from vcu_studio.factory import preflight

    seen: dict[str, object] = {}

    def fake(root_: Path, catalog: object, cfg: object, start: int | None, count: int) -> dict[str, object]:
        seen["args"] = (start, count)
        return {
            "from": 80,
            "to": 82,
            "errors": {"81": [{"code": "BAD_SETUP", "message": "setup-080 is not open"}]},
            "warnings": {"80": []},
        }

    monkeypatch.setattr(preflight, "run", fake)
    r = runner.invoke(app, ["factory", "preflight", "--from", "80", "--count", "3"])
    assert r.exit_code == 0 and seen["args"] == (80, 3)
    assert (
        "checked episodes 80-82: 1 with errors, 1 with warnings" in r.output
        and "ep081 BAD_SETUP (setup-080 is not open)" in r.output
    )


def test_preflight_command_runs_on_a_project_without_stories(lore: object, root: Path) -> None:
    r = runner.invoke(app, ["factory", "preflight", "--count", "2"])
    assert r.exit_code == 0 and "0 with errors" in r.output
