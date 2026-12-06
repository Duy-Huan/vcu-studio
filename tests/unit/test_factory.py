import json
import os
import time
from pathlib import Path
from typing import Any

from vcu_studio.core.duration_policy import DurationPolicy
from vcu_studio.core.runner import CommandError
from vcu_studio.factory import episodes as ep
from vcu_studio.factory import quality
from vcu_studio.factory.config import FactoryConfig
from vcu_studio.factory.engine import Factory
from vcu_studio.factory.scheduler import Task, pick

NOW = 1_000_000.0


def _status(n: int, stage: str, claims: list[str] | None = None, approved: bool = False) -> ep.EpisodeStatus:
    return ep.EpisodeStatus(number=n, season=1, stage=stage, claims=claims or [], approved=approved)  # type: ignore[arg-type]


def test_seasons_have_ten_episodes_up_to_30_then_twelve() -> None:
    assert [ep.season_of(n) for n in (1, 10, 11, 30, 31, 42, 43, 426)] == [1, 1, 2, 3, 4, 4, 5, 36]


def _touch(path: Path, text: str = "x", age: float = 1000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    os.utime(path, (NOW - age, NOW - age))


def test_scan_follows_the_files_of_the_folder(root: Path) -> None:
    folder = ep.episode_dir(root, 12)
    scan = lambda: ep.scan(root, 12, 11, 120, lambda: NOW)  # noqa: E731
    assert scan().stage == "queued"
    _touch(folder / "script.json", json.dumps({"title": "T"}))
    assert (scan().stage, scan().title) == ("scripted", "T")
    _touch(folder / "storyboard" / "storyboard.png")
    assert scan().stage == "boarded"
    (folder / ".render.claim").write_text("1")
    (folder / ".approved").write_text("")
    _touch(folder / "tmp" / "i2v" / "seg_000_ab.mp4")
    status = scan()
    assert (status.stage, status.clips, status.approved, status.claims) == ("rendering", 1, True, ["render"])
    _touch(ep.final_video(root, 12), age=10)
    assert scan().stage == "rendering"  # still being written
    _touch(ep.final_video(root, 12), age=500)
    assert scan().stage == "rendered"
    (folder / ".hold").write_text(json.dumps(["why"]))
    assert (scan().stage, scan().hold) == ("held", ["why"])
    assert ep.scan(root, 12, 12, 120, lambda: NOW).stage == "committed"


def test_committed_count_reads_the_lore_state(root: Path) -> None:
    assert ep.committed_count(root / "nowhere") == 0
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "universe_state.json").write_text(json.dumps({"episode_count": 7}))
    assert ep.committed_count(root) == 7


def _report(path: Path, clips: list[dict[str, object]]) -> Path:
    path.write_text(json.dumps({"clips": clips}))
    return path


def test_quality_gate(tmp_path: Path) -> None:
    cfg, policy = FactoryConfig(qc_max_warning_clips=1), DurationPolicy()
    good = [{"clip": "a", "problems": [], "warnings": []}]
    assert quality.judge(_report(tmp_path / "r.json", good), 80.0, policy, cfg) == []
    assert "outside" in quality.judge(_report(tmp_path / "r.json", good), 40.0, policy, cfg)[0]
    assert "outside" in quality.judge(_report(tmp_path / "r.json", good), None, policy, cfg)[0]
    assert quality.judge(tmp_path / "none.json", 80.0, policy, cfg) == ["no QC report"]
    bad = [{"clip": "b", "problems": ["black"], "warnings": []}, {"clip": "c", "problems": [], "warnings": ["jump"]}]
    assert "1 broken clip(s): b" in quality.judge(_report(tmp_path / "r.json", bad), 80.0, policy, cfg)[0]
    odd = [{"clip": "x", "problems": [], "warnings": ["w"]}, {"clip": "y", "problems": [], "warnings": ["w"]}]
    assert "2 clips to look at" in quality.judge(_report(tmp_path / "r.json", odd), 80.0, policy, cfg)[0]
    assert quality.judge(_report(tmp_path / "r.json", odd), 80.0, policy, cfg, reviewed=True) == []  # somebody looked
    assert quality.judge(tmp_path / "none.json", 80.0, policy, cfg, reviewed=True) == []
    assert "outside" in quality.judge(_report(tmp_path / "r.json", odd), 30.0, policy, cfg, reviewed=True)[0]


def test_scheduler_prefers_by_device() -> None:
    cfg = FactoryConfig(board_ahead=2)
    eps = [_status(1, "boarded"), _status(2, "scripted"), _status(3, "queued")]
    assert pick("colab", eps, cfg, set()) == Task("render", 1)  # the fast card renders first
    assert pick("gpu", eps, cfg, set()) == Task("board", 2)  # the local card keeps storyboards coming
    full = [_status(1, "boarded"), _status(2, "boarded"), _status(3, "queued")]
    assert pick("gpu", full, cfg, set()) == Task("render", 2)  # enough boards wait: the local card takes the later one
    assert pick("gpu", full, cfg, {1}) == Task("board", 3)  # ep1 is in its retry pause, so a board is missing
    assert pick("colab", [_status(1, "queued", ["board"])], cfg, set()) is None
    assert pick("colab", [_status(1, "queued")], cfg, set()) == Task("board", 1)
    wait = FactoryConfig(review_boards=True)
    assert pick("colab", [_status(1, "boarded")], wait, set()) is None
    assert pick("colab", [_status(1, "boarded", approved=True)], wait, set()) == Task("render", 1)


# ---------------------------------------------------------------- engine
class FakeHandle:
    def __init__(self, code: int | None) -> None:
        self.code = code

    def poll(self) -> int | None:
        return self.code


class FakeLauncher:
    def __init__(self) -> None:
        self.started: list[tuple[list[str], dict[str, str]]] = []
        self.handles: list[FakeHandle] = []

    def start(self, cmd: list[str], env: dict[str, str], log: Path) -> FakeHandle:
        self.started.append((cmd, env))
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("boom: it broke\n")
        handle = FakeHandle(None)
        self.handles.append(handle)
        return handle


class FakeRunner:
    def __init__(self, root: Path) -> None:
        self.root, self.calls, self.fail = root, [], set()
        self.pgrep = ""
        self.head = "aaaaaaa1\n"
        self.sessions = "[vcu-a100] gpu\n"
        self.usage = "Current balance: 375.39 compute units\nUsage rate: 9.59/hr\n"
        self.duration = "80.5\n"

    def run(self, cmd: list[str]) -> str:
        self.calls.append(cmd)
        if cmd[0] in self.fail or " ".join(cmd[:2]) in self.fail:
            raise CommandError("nope")
        if cmd[0] == "git":
            if "rev-parse" in cmd:
                return self.head
            return ""
        if cmd[0] == "pgrep":
            if not self.pgrep:
                raise CommandError("no match")
            return self.pgrep
        if cmd[0] == "ffprobe":
            return self.duration
        if cmd[0] == "vcu-colab" and cmd[1] == "sessions":
            return self.sessions
        if cmd[0] == "vcu-colab" and cmd[1] == "usage":
            return self.usage
        if cmd[:3] == ["vcu", "lore", "commit"]:
            state = self.root / "data" / "universe_state.json"
            state.write_text(json.dumps({"episode_count": json.loads(state.read_text())["episode_count"] + 1}))
        if cmd[:2] == ["vcu", "qc"]:
            folder = self.root / cmd[3]
            (folder / "qc").mkdir(parents=True, exist_ok=True)
            report = getattr(self, "qc_report", {"clips": [{"clip": "a", "problems": [], "warnings": []}]})
            (folder / "qc" / "qc_report.json").write_text(json.dumps(report))
        return ""


def _factory(root: Path, last: int = 14, **cfg: object) -> tuple[Factory, FakeLauncher, FakeRunner]:
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "universe_state.json").write_text(json.dumps({"episode_count": 11}))
    launcher, runner = FakeLauncher(), FakeRunner(root)
    cfg.setdefault("drive_dir", str(root / "drive"))
    config = FactoryConfig(last_episode=last, retry_sec=100, max_tries=2, **cfg)  # type: ignore[arg-type]
    clock = {"t": NOW}
    factory = Factory(
        root,
        config,
        launcher,
        runner,
        DurationPolicy(),
        prepare=lambda n: _make_script(root, n),
        now=lambda: clock["t"],
        comfy_alive=lambda url: True,  # CI has no ComfyUI; the tests that care replace this
    )
    factory.clock = clock  # type: ignore[attr-defined]
    return factory, launcher, runner


def _make_script(root: Path, n: int) -> bool:
    _touch(ep.episode_dir(root, n) / "script.json", json.dumps({"title": f"t{n}"}))
    return True


def test_a_tick_starts_a_storyboard_on_the_local_card_and_a_colab_storyboard(root: Path) -> None:
    factory, launcher, _ = _factory(root)
    factory.tick()
    (gpu_cmd, gpu_env), (colab_cmd, colab_env) = launcher.started
    assert gpu_cmd[:3] == ["vcu", "storyboard", "--script"] and gpu_env == {}
    assert colab_cmd[-2:] == ["--colab-gpu", "A100"] and colab_env == {"VCU_COLAB_KEEP": "vcu-a100"}
    state = json.loads((root / "data" / "factory_state.json").read_text())
    assert state["lanes"]["gpu"] == {"kind": "board", "episode": 12, "since": NOW}
    factory.tick()  # both lanes are busy: nothing new starts
    assert len(launcher.started) == 2


def test_boards_and_renders_flow_and_a_good_episode_is_delivered(root: Path) -> None:
    factory, launcher, runner = _factory(root, local=True, colab=False, board_ahead=1)
    factory.tick()  # storyboard ep12
    _touch(ep.episode_dir(root, 12) / "storyboard" / "storyboard.png")
    launcher.handles[0].code = 0
    factory.tick()  # board done -> render ep12 on the local card (a board is already waiting)
    assert launcher.started[1][0][:3] == ["vcu", "farm", "output/ep_012"]
    _touch(ep.final_video(root, 12), age=500)
    launcher.handles[1].code = 0
    factory.tick()
    assert (root / "drive" / "season_02" / "episode_012.mp4").exists()
    assert json.loads((root / "data" / "universe_state.json").read_text())["episode_count"] == 12
    assert any("delivered" in e for e in factory.events)
    assert ["vcu-colab"] not in [c[:1] for c in runner.calls]


def test_a_failing_job_is_retried_then_the_episode_is_held(root: Path) -> None:
    factory, launcher, _ = _factory(root, last=12, local=True, colab=False)
    factory.tick()
    launcher.handles[0].code = 1  # exits without a storyboard
    factory.tick()
    assert "failed (1/2)" in factory.events[-1] and "boom: it broke" in factory.events[-1]
    assert len(launcher.started) == 1  # ep12 is in its retry pause
    factory.clock["t"] += 200  # type: ignore[attr-defined]
    factory.tick()
    assert len(launcher.started) == 2
    launcher.handles[1].code = 1
    factory.tick()
    assert json.loads((ep.episode_dir(root, 12) / ".hold").read_text())[0].startswith("board failed 2 times")


def test_an_episode_whose_script_cannot_be_built_is_held_after_the_tries(root: Path) -> None:
    factory, launcher, _ = _factory(root, last=12, local=True, colab=False)
    factory.prepare = lambda n: False
    factory.tick()
    assert "could not be built" in factory.events[-1]
    factory.clock["t"] += 200  # type: ignore[attr-defined]
    factory.tick()
    assert (ep.episode_dir(root, 12) / ".hold").exists() and launcher.started == []


def test_a_bad_episode_is_held_and_not_delivered(root: Path) -> None:
    factory, _, runner = _factory(root, local=False, colab=False)
    runner.duration = "30\n"
    _touch(ep.final_video(root, 12), age=500)
    factory.tick()
    assert (ep.episode_dir(root, 12) / ".hold").exists()
    assert not (root / "drive").exists()


def test_delivery_problems_stop_the_pipeline_without_committing(root: Path) -> None:
    factory, _, runner = _factory(root, local=False, colab=False)
    _touch(ep.final_video(root, 12), age=500)
    runner.fail = {"vcu lore"}
    factory.tick()
    assert any("lore commit ep12 failed" in e for e in factory.events)
    runner.fail = {"vcu qc", "ffprobe"}
    factory.tick()
    assert (ep.episode_dir(root, 12) / ".hold").exists()  # no duration, no report: a person decides


def test_pause_and_colab_keepalive(root: Path) -> None:
    factory, launcher, runner = _factory(root, local=True, colab=True)
    (root / "data" / "factory.pause").write_text("")
    factory.tick()
    assert launcher.started == [] and any("colab session vcu-a100 is up" in e for e in factory.events)
    assert ["vcu-colab", "exec", "-s", "vcu-a100", "-f", str(root / "data" / "colab_ping.py")] in runner.calls
    factory.tick()
    assert sum(1 for c in runner.calls if c[:2] == ["vcu-colab", "sessions"]) == 1  # not again before keepalive_sec
    factory.clock["t"] += 300  # type: ignore[attr-defined]
    runner.sessions = ""
    factory.tick()
    assert any("not running" in e for e in factory.events)
    factory.clock["t"] += 300  # type: ignore[attr-defined]
    runner.fail = {"vcu-colab"}
    factory.tick()  # a failing CLI is ignored
    assert factory.colab_up is False
    factory.clock["t"] += 300  # type: ignore[attr-defined]
    runner.fail = set()
    factory.tick()  # still down: nothing new to say
    assert factory.colab_up is False


def test_a_colab_render_uses_the_kept_session_and_nothing_is_copied_without_a_drive_folder(root: Path) -> None:
    factory, launcher, runner = _factory(root, last=12, local=False, colab=True, drive_dir="")
    runner.fail = {"vcu-colab exec"}  # a failing ping is only noted
    _touch(ep.episode_dir(root, 12) / "storyboard" / "storyboard.png")
    _touch(ep.episode_dir(root, 12) / "script.json", "{}")
    factory.tick()
    cmd, env = launcher.started[0]
    assert cmd[:5] == ["vcu", "farm", "output/ep_012", "--mode", "colab"] and cmd[-2:] == ["--colab-gpu", "A100"]
    assert env == {"VCU_COLAB_KEEP": "vcu-a100"}
    _touch(ep.final_video(root, 12), age=500)
    launcher.handles[0].code = 0
    runner.fail = {"vcu-colab exec"}  # a failing ping is only noted
    factory.tick()
    assert (
        not (root / "drive").exists()
        and json.loads((root / "data" / "universe_state.json").read_text())["episode_count"] == 12
    )
    factory.tick()  # nothing left to do
    assert launcher.started == [(cmd, env)]


def test_the_loop_ticks_and_sleeps(root: Path) -> None:
    factory, _, _ = _factory(root, last=11, local=True, colab=True)
    naps: list[float] = []
    factory.run(rounds=2, sleep=naps.append)
    assert naps == [15.0, 15.0] and (root / "data" / "factory_state.json").exists()


def test_the_popen_launcher_runs_a_command_with_its_own_environment(tmp_path: Path) -> None:
    from vcu_studio.factory.engine import PopenLauncher

    log = tmp_path / "logs" / "j.log"
    handle = PopenLauncher().start(["sh", "-c", "echo $FACTORY_X"], {"FACTORY_X": "hi"}, log)
    for _ in range(100):
        if handle.poll() is not None:
            break
        time.sleep(0.05)
    assert handle.poll() == 0 and log.read_text().strip() == "hi"


def test_colab_units_are_read_and_a_released_hold_forgets_its_failures(root: Path) -> None:
    factory, launcher, _ = _factory(root, last=12, local=True, colab=True)
    factory.tick()
    assert factory.colab_units == {"balance": 375.39, "rate": 9.59}
    assert json.loads((root / "data" / "factory_state.json").read_text())["colab_units"]["rate"] == 9.59
    factory.tries = {"board:12": 2, "render:12": 1}
    factory.tick()  # no .hold on ep12: the exhausted counter is cleared, the other one stays
    assert factory.tries == {"render:12": 1}


def test_unreadable_colab_usage_and_a_hold_that_stays(root: Path) -> None:
    factory, _, runner = _factory(root, last=12, local=False, colab=True)
    runner.usage = "no numbers here"
    factory.read_units()
    assert factory.colab_units == {}
    runner.fail = {"vcu-colab usage"}
    factory.read_units()
    assert factory.colab_units == {}
    (ep.episode_dir(root, 12)).mkdir(parents=True)
    (ep.episode_dir(root, 12) / ".hold").write_text('["x"]')
    factory.tries = {"board:12": 2}
    factory.forgive()
    assert factory.tries == {"board:12": 2}


def test_running_jobs_are_taken_over_and_stale_claims_dropped(root: Path) -> None:
    factory, launcher, runner = _factory(root, last=14, local=True, colab=True)
    runner.pgrep = (
        "11 /opt/vcu-venv/bin/vcu farm output/ep_012 --mode gpu\n"
        "12 /opt/vcu-venv/bin/vcu farm output/ep_014 --mode colab --colab-gpu A100\n"
        "13 /opt/vcu-venv/bin/vcu storyboard --script output/ep_013/script.json --out-dir output/ep_013\n"
        "14 something unrelated\n"
    )
    (ep.episode_dir(root, 13)).mkdir(parents=True)
    (ep.episode_dir(root, 13) / ".render.claim").write_text("old")  # nobody renders ep13
    factory.adopt()
    assert {d: (j.task.kind, j.task.episode) for d, j in factory.jobs.items() if j} == {
        "gpu": ("render", 12),
        "colab": ("render", 14),
    }
    assert (
        not (ep.episode_dir(root, 13) / ".render.claim").exists()
        and (ep.episode_dir(root, 12) / ".render.claim").exists()
    )
    factory.tick()  # both lanes taken: nothing is started
    assert launcher.started == []
    runner.pgrep = "12 /opt/vcu-venv/bin/vcu farm output/ep_014 --mode colab\n"  # the ep12 process ended
    _touch(ep.final_video(root, 12), age=500)
    factory.tick()
    assert factory.jobs["gpu"] is None or factory.jobs["gpu"].task.episode != 12
    runner.pgrep = ""
    factory.tick()
    assert factory.jobs["colab"] is None  # its process is gone: the lane is free again


def test_orders_settings_and_the_balance_guard(root: Path) -> None:
    from vcu_studio.factory import orders, settings

    factory, launcher, runner = _factory(root, last=12, local=True, colab=True)
    for n in (13, 14, 15):
        _touch(ep.episode_dir(root, n) / "script.json", "{}")
    orders.add(root, [14, 13], "test", "gpu", now=NOW)
    settings.set_value(root, factory.cfg, "last_episode", 12)  # the order reaches past it
    factory.tick()
    assert launcher.started[0][0][:5] == [
        "vcu",
        "storyboard",
        "--script",
        "output/ep_014/script.json",
        "--out-dir",
    ]  # first ordered, pinned to the local card
    assert factory.cfg.last_episode == 12
    factory.jobs["colab"] = None  # a running Colab job would be left to finish before the session is closed
    settings.set_value(root, factory.cfg, "colab_min_balance", 400)  # balance is 375.39: under the minimum
    factory.tick()
    assert factory.colab_paused is True and ["vcu-colab", "stop", "-s", "vcu-a100"] in runner.calls
    assert any("Colab lane stopped" in e for e in factory.events) and factory.colab_up is False
    settings.set_value(root, factory.cfg, "colab_min_balance", 10)
    factory.clock["t"] += 300  # type: ignore[attr-defined]
    factory.tick()
    assert factory.colab_paused is False


def test_a_session_that_cannot_be_closed_is_reported(root: Path) -> None:
    factory, _, runner = _factory(root, last=12, local=False, colab=True, colab_min_balance=400)
    runner.fail = {"vcu-colab stop"}
    factory.tick()
    assert any("could not close colab session" in e for e in factory.events)


def test_a_dead_comfyui_is_started_again_and_holds_the_gpu_lane(root: Path) -> None:
    factory, launcher, _ = _factory(root, last=12, local=True, colab=False)
    spawned: list[tuple[list[str], Path]] = []
    up = {"yes": False}
    factory.comfy_alive = lambda url: up["yes"]
    factory.comfy_spawn = lambda argv, cwd: spawned.append((argv, cwd))
    factory.tick()
    factory.tick()
    assert launcher.started == [] and spawned == []  # a busy server can miss an answer: wait for the third miss
    factory.tick()
    assert launcher.started == [] and len(spawned) == 1  # nothing is started while ComfyUI is down
    assert spawned[0][0][:5] == ["python", "main.py", "--listen", "0.0.0.0", "--port"] and "8188" in spawned[0][0]
    assert any("started it again" in e for e in factory.events)
    factory.clock["t"] += 60  # type: ignore[attr-defined]
    factory.tick()
    assert len(spawned) == 1  # not again within 5 minutes
    up["yes"] = True
    factory.tick()
    assert len(launcher.started) == 1  # answering again: the GPU job goes


def test_a_remote_comfyui_is_never_restarted(root: Path) -> None:
    factory, launcher, _ = _factory(root, last=12, local=True, colab=False, comfyui_url="http://gpu-box:8188")
    spawned: list[Path] = []
    factory.comfy_alive = lambda url: False
    factory.comfy_spawn = lambda argv, cwd: spawned.append(cwd)
    factory.tick()
    assert spawned == [] and launcher.started == []


def test_the_local_card_takes_the_latest_ready_episode_and_leaves_the_earliest_to_colab() -> None:
    cfg = FactoryConfig(board_ahead=1)
    ready = [_status(1, "boarded"), _status(2, "boarded"), _status(3, "boarded")]
    assert pick("gpu", ready, cfg, set()) == Task("render", 3)
    assert pick("colab", ready, cfg, set()) == Task("render", 1)
    one = [_status(5, "boarded")]
    assert pick("gpu", one, cfg, set(), colab_free=True) is None  # the free Colab takes it
    assert pick("gpu", one, cfg, set(), colab_free=False) == Task("render", 5)


def test_a_released_episode_is_not_held_again_for_the_clips_somebody_looked_at(root: Path) -> None:
    from vcu_studio.factory import control

    factory, _, runner = _factory(root, last=12, local=False, colab=False, qc_max_warning_clips=0)
    folder = ep.episode_dir(root, 12)
    _touch(ep.final_video(root, 12), age=500)
    runner.qc_report = {"clips": [{"clip": "a", "problems": [], "warnings": ["hard jump"]}]}
    factory.tick()
    assert ep.read_hold(root, 12) and "1 clips to look at" in ep.read_hold(root, 12)[0]
    assert control.release(root, 12) is True and (folder / ".reviewed").exists()
    factory.tick()
    assert (
        not ep.read_hold(root, 12)
        and json.loads((root / "data" / "universe_state.json").read_text())["episode_count"] == 12
    )
    control.put_hold(root, 12, "again")
    assert not (folder / ".reviewed").exists()


def test_a_raw_story_copy_without_shots_is_built_before_its_storyboard(root: Path) -> None:
    factory, launcher, _ = _factory(root, last=12, local=True, colab=False)
    folder = ep.episode_dir(root, 12)
    built: list[int] = []
    factory.prepare = lambda n: built.append(n) or True
    _touch(folder / "script.json", json.dumps({"hook": [{"text": "t"}], "banter": [], "twist": [], "post_credit": []}))
    assert ep.has_shots(root, 12) is False
    factory.tick()
    assert built == [12] and len(launcher.started) == 1  # no shots yet: built first, then drawn
    _touch(folder / "script.json", json.dumps({"hook": [{"text": "t", "shot": {"take": 2}}]}))
    assert ep.has_shots(root, 12) is True
    assert ep.has_shots(root, 99) is False
    _touch(ep.episode_dir(root, 13) / "script.json", "{}")
    assert ep.has_shots(root, 13) is False  # an empty script is not a built one


def test_a_crash_while_building_a_script_is_a_failed_try_not_a_dead_factory(root: Path) -> None:
    factory, launcher, _ = _factory(root, last=12, local=True, colab=False)

    def boom(n: int) -> bool:
        raise AttributeError("'NoneType' object has no attribute 'replace'")

    factory.prepare = boom
    factory.tick()
    assert "building the script crashed: AttributeError" in factory.events[-1] and launcher.started == []
    factory.clock["t"] += 200  # type: ignore[attr-defined]
    factory.tick()
    assert (ep.episode_dir(root, 12) / ".hold").exists()  # held after the tries, the factory keeps running


def test_a_new_commit_on_the_stories_branch_rebuilds_the_scripts_not_yet_drawn(root: Path) -> None:
    factory, _, runner = _factory(root, last=14, local=False, colab=False, story_refresh_sec=60)
    for n, board in ((12, False), (13, True)):
        _touch(ep.episode_dir(root, n) / "script.json", "{}")
        if board:
            _touch(ep.episode_dir(root, n) / "storyboard" / "storyboard.png")
    factory.tick()  # first fetch: just remembers the head
    assert factory.stories_head == "aaaaaaa1" and (ep.episode_dir(root, 12) / "script.json").exists()
    factory.clock["t"] += 30  # type: ignore[attr-defined]
    runner.head = "bbbbbbb2\n"
    factory.tick()  # too early to fetch again
    assert factory.stories_head == "aaaaaaa1"
    factory.clock["t"] += 60  # type: ignore[attr-defined]
    factory.tick()  # the branch moved
    assert not (ep.episode_dir(root, 12) / "script.json").exists()
    assert not (ep.episode_dir(root, 13) / "script.json").exists()  # drawn from the old dialogue: drawn again
    assert not (ep.episode_dir(root, 13) / "storyboard" / "storyboard.png").exists()
    assert any("stories branch updated (bbbbbbb)" in e and "2 built script" in e for e in factory.events)
    updates = sum("stories branch updated" in e for e in factory.events)
    factory.clock["t"] += 100  # type: ignore[attr-defined]
    factory.tick()  # unchanged head: nothing is dropped
    assert sum("stories branch updated" in e for e in factory.events) == updates
    runner.fail = {"git"}
    factory.clock["t"] += 100  # type: ignore[attr-defined]
    factory.tick()  # a failing fetch is ignored
    assert factory.stories_head == "bbbbbbb2"


def test_preflight_holds_an_episode_close_to_its_turn_and_lifts_its_own_hold_when_the_story_is_fixed(
    root: Path,
) -> None:
    factory, _, _ = _factory(root, last=14, local=False, colab=False, preflight_every_sec=600, preflight_hold_ahead=3)
    finding = [{"code": "SPEAKER_NOT_IN_CAST", "message": "ghost"}]
    answers: dict[str, Any] = {"errors": {"12": finding, "13": finding, "14": finding}}
    calls: list[tuple[int, int]] = []
    factory.check = lambda first, count: (calls.append((first, count)), answers)[1]
    _touch(ep.episode_dir(root, 13) / "storyboard" / "storyboard.png")  # already drawn: left alone
    ep.episode_dir(root, 14).mkdir(parents=True)
    (ep.episode_dir(root, 14) / ".hold").write_text('["by a person"]')  # a person's hold stays
    factory.tick()
    assert calls == [(12, 40)] and ep.read_hold(root, 12) == ["preflight: SPEAKER_NOT_IN_CAST: ghost"]
    assert ep.read_hold(root, 13) == [] and ep.read_hold(root, 14) == ["by a person"]
    answers["errors"] = {}
    factory.tick()  # the next check is not due yet
    assert ep.read_hold(root, 12) and len(calls) == 1
    factory.clock["t"] += 700  # type: ignore[attr-defined]
    factory.tick()
    assert ep.read_hold(root, 12) == [] and ep.read_hold(root, 14) == ["by a person"] and len(calls) == 2
    assert any("ep12 released" in e for e in factory.events)
    factory.check = lambda first, count: 1 / 0  # type: ignore[assignment,return-value]
    factory.clock["t"] += 700  # type: ignore[attr-defined]
    factory.tick()  # a failing check is reported, not fatal
    assert any("preflight could not run: ZeroDivisionError" in e for e in factory.events)


def test_holds_low_units_and_comfyui_restarts_raise_alerts(root: Path) -> None:
    from vcu_studio.factory.alerts import Alerts, recent

    factory, _, _ = _factory(root, last=12, local=True, colab=True, colab_min_balance=400)
    factory.alerts = Alerts(root, now=lambda: 1.0)
    factory.hold(12, ["looks wrong"])
    factory.tick()  # the balance (375) is under the 400 minimum
    factory.comfy_alive = lambda url: False
    factory.comfy_spawn = lambda argv, cwd: None
    for _ in range(3):
        factory.tick()
    kinds = {row["kind"] for row in recent(root)}
    assert {"hold", "units", "comfyui"} <= kinds


def test_a_storyboard_nobody_reviewed_is_rendered_after_the_wait(root: Path) -> None:
    cfg = FactoryConfig(review_boards=True, review_wait_sec=900)
    fresh = _status(1, "boarded")
    old = _status(2, "boarded")
    old.board_age = 1000.0
    assert pick("colab", [fresh], cfg, set()) is None  # still waiting for its review
    assert pick("colab", [fresh, old], cfg, set()) == Task("render", 2)  # the unreviewed one went through
    folder = ep.episode_dir(root, 5)
    _touch(folder / "storyboard" / "storyboard.png", age=300)
    assert (
        ep.scan(root, 5, 4, 120, lambda: NOW).board_age == 300
        and ep.scan(root, 6, 4, 120, lambda: NOW).board_age == 0.0
    )


def test_an_idle_colab_session_is_closed_and_a_503_asks_for_the_next_gpu(root: Path) -> None:
    factory, launcher, runner = _factory(
        root, last=11, local=False, colab=True, colab_idle_close_sec=600, colab_fallback=["L4", "T4"]
    )
    factory.tick()  # the session is up and nothing is left to make
    assert ["vcu-colab", "stop", "-s", "vcu-a100"] not in runner.calls and factory.colab_idle_since is not None
    factory.clock["t"] += 700  # type: ignore[attr-defined]
    factory.tick()
    assert ["vcu-colab", "stop", "-s", "vcu-a100"] in runner.calls and factory.colab_up is False
    assert any("closed: nothing to do on it for 10 minutes" in e for e in factory.events)
    runner.fail = {"vcu-colab stop"}
    factory.colab_up = True
    factory.clock["t"] += 700  # type: ignore[attr-defined]
    factory.tick()  # a failing stop is reported
    assert any("could not close the idle colab session" in e for e in factory.events)
    # a 503 on the Colab lane moves to the next GPU of the chain, and the first one is tried again after 30 minutes
    work, _, _ = _factory(root, last=12, local=False, colab=True, colab_fallback=["L4", "T4"])
    task = Task("render", 12)
    assert "A100" in work.command(task, "colab")[0]
    work.fail(task, "colab new failed: Service Unavailable", "colab")
    assert "L4" in work.command(task, "colab")[0] and any("another GPU" in e for e in work.events)
    work.fail(task, "colab new failed: Allocation refused", "colab")
    work.fail(task, "colab new failed: Allocation refused", "colab")
    assert "T4" in work.command(Task("board", 12), "colab")[0]  # the last of the chain stays
    work.clock["t"] += 1900  # type: ignore[attr-defined]
    assert "A100" in work.command(task, "colab")[0]
    work.fail(task, "the render crashed", "colab")  # another kind of failure: the GPU is kept
    assert "A100" in work.command(task, "colab")[0]


def test_the_daily_budget_stops_the_colab_lane_until_tomorrow(root: Path) -> None:
    from vcu_studio.factory import colab as colab_ledger

    factory, _, runner = _factory(root, last=12, local=False, colab=True, colab_daily_budget=10, colab_idle_close_sec=0)
    colab_ledger.record(root, 400.0, 9.6, 11, NOW - 100)
    colab_ledger.record(root, 385.0, 9.6, 11, NOW - 50)  # 15 units today
    factory.tick()
    assert (
        factory.colab_paused is True
        and factory.over_budget is True
        and ["vcu-colab", "stop", "-s", "vcu-a100"] in runner.calls
    )
    assert any("daily Colab budget of 10" in e for e in factory.events)
    assert factory.spent_today() == 15.0 or factory.spent_today() >= 15.0


def test_failed_tries_and_retry_pauses_survive_a_restart(root: Path) -> None:
    factory, _, _ = _factory(root, last=12, local=False, colab=False)
    assert factory.tries == {}
    factory.tries, factory.retry_at = {"board:12": 2}, {12: NOW + 500, 13: NOW - 5}
    factory.save()
    again, _, _ = _factory(root, last=12, local=False, colab=False)
    again.restore()
    assert again.tries == {"board:12": 2} and again.retry_at == {12: NOW + 500}  # the pause that ended is dropped
    (root / "data" / "factory_state.json").unlink()
    fresh, _, _ = _factory(root, last=12, local=False, colab=False)
    fresh.restore()
    assert fresh.tries == {}


def test_a_late_drive_copy_raises_an_alert(root: Path) -> None:
    from vcu_studio.factory.alerts import Alerts, recent

    factory, _, _ = _factory(root, last=12, local=False, colab=False)
    factory.alerts = Alerts(root, now=lambda: 1.0)
    factory.tick()
    assert recent(root) == []  # no report yet: nothing to say
    (root / "data" / "drive_sync.json").write_text(
        json.dumps({"updated": NOW, "delivered_to": 9, "missing": [10], "committed": 11})
    )
    factory.tick()
    assert "Drive is behind" in recent(root)[-1]["text"]


def test_a_colab_session_near_its_24_hour_limit_is_renewed_between_jobs(root: Path) -> None:
    factory, _, runner = _factory(
        root, last=12, local=False, colab=True, colab_idle_close_sec=0, colab_max_session_hours=22
    )
    factory.tick()
    assert factory.colab_opened is not None and ["vcu-colab", "stop", "-s", "vcu-a100"] not in runner.calls
    factory.clock["t"] += 23 * 3600  # type: ignore[attr-defined]
    factory.jobs["colab"] = None
    factory.tick()
    assert ["vcu-colab", "stop", "-s", "vcu-a100"] in runner.calls and any(
        "older than 22 hours" in e for e in factory.events
    )
    runner.fail = {"vcu-colab stop"}
    factory.colab_up, factory.colab_opened = True, 0.0
    factory.renew_old_session()
    assert any("could not renew" in e for e in factory.events)
    factory.cfg.colab_max_session_hours = 0  # never
    factory.renew_old_session()


def test_a_finished_season_without_posters_raises_one_alert(root: Path) -> None:
    from vcu_studio.factory.alerts import Alerts, recent

    factory, _, _ = _factory(root, last=15, local=False, colab=False)
    factory.alerts = Alerts(root, now=lambda: 1.0)
    (root / "data" / "universe_state.json").write_text(json.dumps({"episode_count": 10}))  # season 1 just ended
    factory.tick()
    assert "write data/posters/season_01.json" in recent(root)[-1]["text"]
    (root / "data" / "posters").mkdir()
    (root / "data" / "posters" / "season_01.json").write_text("{}")
    factory.alerts.last.clear()
    factory.tick()
    assert "run `vcu poster --season season_01`" in recent(root)[-1]["text"]
    (root / "output" / "posters" / "season_01").mkdir(parents=True)
    count = len(recent(root, 99))
    factory.alerts.last.clear()
    factory.tick()
    assert len(recent(root, 99)) == count  # the posters exist: nothing to say
    (root / "data" / "universe_state.json").write_text(json.dumps({"episode_count": 5}))  # mid-season: nothing either
    factory.tick()
    assert len(recent(root, 99)) == count
    (root / "data" / "universe_state.json").write_text(json.dumps({"episode_count": 0}))
    factory.tick()


# ---------------------------------------------------------------- TikTok posting
def _post_ready(root: Path, **cfg: object) -> tuple[Factory, FakeRunner]:
    factory, _, runner = _factory(root, local=False, colab=False, tiktok_auto=True, **cfg)
    state = root / "data" / "universe_state.json"
    state.write_text(json.dumps({"episode_count": 13}))
    for n in (12, 13):
        _touch(ep.final_video(root, n), age=500)
        _touch(ep.episode_dir(root, n) / "script.json", json.dumps({"title": f"t{n}", "caption": f"cap{n}"}))
    return factory, runner


def test_committed_episodes_are_posted_in_story_order_privately(root: Path) -> None:
    factory, runner = _post_ready(root, tiktok_from=12, tiktok_daily_max=5)
    factory.post_pending()
    factory.post_pending()  # one episode per tick
    uploads = [c for c in runner.calls if c[:3] == ["vcu", "tiktok", "upload"]]
    assert [c[c.index("--caption") + 1] for c in uploads] == ["cap12", "cap13"]
    assert all("--public" not in c for c in uploads)  # never public by itself
    assert any("posted ep12" in e for e in factory.events)
    runner.calls.clear()
    factory.post_pending()
    assert runner.calls == []  # nothing is posted twice


def test_public_posting_only_when_switched_on(root: Path) -> None:
    factory, runner = _post_ready(root, tiktok_from=12, tiktok_public=True)
    factory.post_pending()
    uploads = [c for c in runner.calls if c[:3] == ["vcu", "tiktok", "upload"]]
    assert uploads and all("--public" in c for c in uploads)
    assert any("(public)" in e for e in factory.events)


def test_posting_is_off_by_default_and_respects_the_daily_limit(root: Path) -> None:
    factory, _, runner = _factory(root, local=False, colab=False)
    factory.post_pending()
    assert runner.calls == []
    factory, runner = _post_ready(root, tiktok_from=12, tiktok_daily_max=1)
    factory.post_pending()
    factory.post_pending()
    assert len([c for c in runner.calls if c[:3] == ["vcu", "tiktok", "upload"]]) == 1


def test_a_failed_post_is_alerted_and_retried_later(root: Path) -> None:
    factory, runner = _post_ready(root, tiktok_from=12, tiktok_daily_max=5)
    runner.fail = {"vcu tiktok"}
    factory.post_pending()
    assert any("post ep12 failed" in e for e in factory.events)
    runner.calls.clear()
    factory.post_pending()
    assert runner.calls == []  # waits before trying again
    runner.fail = set()
    factory.clock["t"] += 4000  # type: ignore[attr-defined]
    factory.post_pending()
    factory.post_pending()
    assert [c[:3] for c in runner.calls] == [["vcu", "tiktok", "upload"]] * 2


def test_an_episode_without_a_video_is_not_posted(root: Path) -> None:
    factory, runner = _post_ready(root, tiktok_from=12, tiktok_daily_max=5)
    ep.final_video(root, 12).unlink()
    factory.post_pending()
    assert [c[c.index("--caption") + 1] for c in runner.calls if c[:3] == ["vcu", "tiktok", "upload"]] == ["cap13"]


def test_a_script_that_already_has_its_shots_is_not_built_again(root: Path) -> None:
    factory, launcher, _ = _factory(root, last=12, local=True, colab=False)
    built: list[int] = []
    factory.prepare = lambda n: built.append(n) or True  # type: ignore[assignment,func-returns-value]
    line = {"shot": {"characters": ["a"]}}
    _touch(ep.episode_dir(root, 12) / "script.json", json.dumps({"hook": [line], "banter": [line]}))
    factory.tick()
    assert built == [] and launcher.started
