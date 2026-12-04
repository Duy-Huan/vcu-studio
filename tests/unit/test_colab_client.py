"""Local side of Colab: the same VideoClient the pipeline already uses, backed by a Colab session."""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from vcu_studio.core.runner import CommandError
from vcu_studio.engines import colab_client as cc
from vcu_studio.engines.image_gen import CameraModels
from vcu_studio.engines.talk_video import ComfyError, TalkModels

ROOT = Path(__file__).parents[2]


class FakeColab:
    """Plays `vcu-colab`: answers status polls from a script and writes downloaded files."""

    def __init__(self, states: list[Any] | None = None, fail: str = "") -> None:
        self.calls: list[list[str]] = []
        self.code: list[str] = []
        self.uploads: dict[str, bytes] = {}
        self.states = states if states is not None else [{"state": "running"}, {"state": "done", "file": "x.out.mp4"}]
        self.fail = fail
        self.listing = ""

    def run(self, cmd: list[str]) -> str:
        assert cmd[:3] == ["timeout", "-k", "10"] and int(cmd[3]) > 0  # every call has a wall-clock limit
        cmd = cmd[4:]
        self.calls.append(cmd[1:])
        verb = cmd[1]
        if verb == self.fail:
            raise CommandError(f"{verb} failed")
        if verb == "sessions":
            return self.listing
        if verb == "upload":
            self.uploads[cmd[-1]] = Path(cmd[-2]).read_bytes()
        if verb == "download":
            Path(cmd[-1]).write_bytes(b"remote-video")
        if verb == "exec":
            code = Path(cmd[cmd.index("-f") + 1]).read_text()
            self.code.append(code)
            if "VCU_STATUS" in code:
                state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
                if isinstance(state, Exception):
                    raise state
                return f"noise\nVCU_STATUS {json.dumps(state)}\n" if state != "garbled" else "kernel busy\n"
        return ""


def _client(colab: FakeColab, **kw: Any) -> cc.ColabVideoClient:
    return cc.ColabVideoClient(colab, session="vcu-1", gpu="T4", sleep=lambda _s: None, **kw)


WORKFLOW = {"1": {"class_type": "UNETLoader", "inputs": {"unet_name": TalkModels().unet}}}


def test_every_weight_the_storyboard_flow_loads_has_the_same_url_as_the_container_script() -> None:
    wanted = {v for m in (CameraModels(), TalkModels()) for v in m.model_dump().values() if str(v).endswith("tensors")}
    wanted -= {CameraModels().angle_lora}  # camera angles are made locally, once
    assert wanted <= set(cc.MODEL_FILES)
    script = (ROOT / "scripts/vcu-container.sh").read_text("utf-8")
    for name, (folder, url) in cc.MODEL_FILES.items():
        assert url.endswith("/" + name), name
        assert f'"{folder} {url.replace("https://huggingface.co", "$hf")}"' in script, name


def test_the_session_starts_on_first_use_and_a_job_comes_back_as_bytes(tmp_path: Path) -> None:
    colab = FakeColab()
    client = _client(colab)
    assert colab.calls == []  # nothing is rented until there is GPU work
    picture = tmp_path / "start.png"
    picture.write_bytes(b"png")
    assert client.upload(picture, "abc_start.png") == "abc_start.png"
    assert client.run(WORKFLOW) == b"remote-video"
    assert colab.calls[0] == ["new", "-s", "vcu-1", "--gpu", "T4"]
    assert colab.uploads["/content/vcu/input/abc_start.png"] == b"png"
    assert "/content/vcu/colab_worker.py" in colab.uploads
    job = next(json.loads(v) for k, v in colab.uploads.items() if k.endswith(".json"))
    assert job["workflow"] == WORKFLOW and job["models"][TalkModels().unet][0] == "unet"
    launch = next(c for c in colab.code if "Popen" in c)
    assert "start_new_session=True" in launch  # a 20 minute job must not hang on one exec call
    assert sum(c[0] == "new" for c in colab.calls) == 1
    client.free()
    client.close()
    assert colab.calls[-1] == ["stop", "-s", "vcu-1"]
    client.close()
    assert sum(c[0] == "stop" for c in colab.calls) == 1


def test_closing_an_unused_client_does_not_call_colab() -> None:
    colab = FakeColab()
    _client(colab).close()
    assert colab.calls == []


def test_a_bad_graph_is_a_comfy_error_so_the_engine_can_retry_with_a_new_seed() -> None:
    colab = FakeColab([{"state": "error", "kind": "workflow", "error": "bad node"}])
    with pytest.raises(ComfyError, match="bad node"):
        _client(colab).run(WORKFLOW)


@pytest.mark.parametrize(
    ("states", "word"),
    [
        ([{"state": "error", "kind": "setup", "error": "no disk"}], "no disk"),
        ([{"state": "dead"}], "worker stopped"),
        ([CommandError("gone")], "lost contact"),
        (["garbled"], "lost contact"),
        ([{"state": "running"}], "timeout"),
    ],
)
def test_session_problems_retire_the_colab_worker(states: list[Any], word: str) -> None:
    with pytest.raises(cc.ColabError, match=word) as info:
        _client(FakeColab(states), max_polls=8).run(WORKFLOW)
    assert info.value.code == "COLAB_FAILED"


def test_one_missed_poll_is_tolerated() -> None:
    colab = FakeColab([CommandError("blip"), "garbled", {"state": "done", "file": "x.out.mp4"}])
    assert _client(colab).run(WORKFLOW) == b"remote-video"


@pytest.mark.parametrize("verb", ["new", "upload", "download"])
def test_command_failures_become_colab_errors(verb: str, tmp_path: Path) -> None:
    client = _client(FakeColab([{"state": "done", "file": "f"}], fail=verb))
    with pytest.raises(cc.ColabError):
        client.run(WORKFLOW)


def test_a_session_that_failed_to_set_up_is_still_released() -> None:
    colab = FakeColab(fail="upload")
    client = _client(colab)
    with pytest.raises(cc.ColabError):
        client.run(WORKFLOW)
    client.close()
    assert colab.calls[-1] == ["stop", "-s", "vcu-1"]


def test_a_failed_stop_warns_about_burning_compute_units(capsys: pytest.CaptureFixture[str]) -> None:
    colab = FakeColab(fail="stop")
    client = _client(colab)
    client.run(WORKFLOW)
    client.close()
    assert "vcu-colab sessions" in capsys.readouterr().err


def test_the_cells_sent_to_the_vm_really_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Execute the generated Python for real, against a temporary folder instead of /content."""
    monkeypatch.setattr(cc, "REMOTE", str(tmp_path / "vm"))
    client = _client(FakeColab())

    def run_cell(code: str) -> dict[str, Any]:
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
        return json.loads(done.stdout.split(cc.MARKER)[1])

    jobs = tmp_path / "vm" / "jobs"
    jobs.mkdir(parents=True)
    assert run_cell(client._poll_code("j1")) == {"state": "running"}  # not started yet
    status = jobs / "j1.status.json"
    status.write_text(json.dumps({"state": "running", "pid": os.getpid()}))
    assert run_cell(client._poll_code("j1"))["state"] == "running"  # alive
    finished = subprocess.Popen([sys.executable, "-c", "pass"])
    finished.wait()
    status.write_text(json.dumps({"state": "running", "pid": finished.pid}))
    assert run_cell(client._poll_code("j1")) == {"state": "dead"}
    status.write_text(json.dumps({"state": "done", "file": "j1.out.mp4", "pid": finished.pid}))
    assert run_cell(client._poll_code("j1"))["file"] == "j1.out.mp4"
    colab = FakeColab([{"state": "done", "file": "f"}])
    _client(colab).run(WORKFLOW)
    for code in colab.code:
        compile(code, "cell", "exec")


def test_retrying_after_a_failed_setup_does_not_rent_a_second_machine() -> None:
    colab = FakeColab([{"state": "done", "file": "f"}], fail="upload")
    client = _client(colab)
    with pytest.raises(cc.ColabError):
        client.run(WORKFLOW)
    colab.fail = ""
    assert client.run(WORKFLOW) == b"remote-video"
    assert sum(c[0] == "new" for c in colab.calls) == 1


def test_a_kept_session_is_reused_when_up_and_is_not_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VCU_COLAB_KEEP", "vcu-keep")
    colab = FakeColab()
    colab.listing = "[vcu-keep] gpu-a100 | Hardware: A100\n"
    client = _client(colab)
    assert client.run(WORKFLOW) == b"remote-video"
    client.close()
    verbs = [c[0] for c in colab.calls]
    assert "new" not in verbs and "stop" not in verbs
    assert ["exec", "-s", "vcu-keep"] == colab.calls[verbs.index("exec")][:3]


def test_a_kept_session_that_died_is_rented_again_under_the_same_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VCU_COLAB_KEEP", "vcu-keep")
    colab = FakeColab()
    _client(colab).upload(Path(__file__), "x.png")
    assert ["new", "-s", "vcu-keep", "--gpu", "T4"] in colab.calls
