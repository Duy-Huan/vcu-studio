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
