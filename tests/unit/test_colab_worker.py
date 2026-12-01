"""The script that runs ON the Colab VM: set up ComfyUI once, fetch only the weights a job needs, run it."""

import ast
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from vcu_studio.engines import colab_worker as cw


class FakeVm:
    """Stands in for the VM: records shell commands and plays a ComfyUI server."""

    def __init__(self, root: Path, history: dict[str, Any] | None = None, boots_after: int = 1) -> None:
        self.root, self.commands, self.spawned, self.posted = root, [], [], []
        self.pings, self.boots_after = 0, boots_after
        self.history = history if history is not None else {
            "outputs": {"9": {"images": [{"filename": "clip.mp4", "subfolder": "", "type": "output"}]}}
        }  # fmt: skip

    def shell(self, cmd: list[str]) -> None:
        self.commands.append(cmd)
        if cmd[:2] == ["git", "clone"]:
            comfy = Path(cmd[-1])
            comfy.mkdir(parents=True)
            (comfy / "main.py").write_text("")
            (comfy / "requirements.txt").write_text("torch\ntorchvision\ntorchaudio\ntorchsde\npillow\n")
        if cmd[0] == "curl":
            Path(cmd[cmd.index("-o") + 1]).write_bytes(b"weights")

    def spawn(self, cmd: list[str], log: Path) -> None:
        self.spawned.append(cmd)

    def fetch(self, url: str, payload: dict[str, Any] | None = None) -> bytes:
        if url.endswith("/system_stats"):
            self.pings += 1
            if self.pings <= self.boots_after:
                raise OSError("connection refused")
            return b"{}"
        if url.endswith("/prompt"):
            self.posted.append(payload)
            out = self.root / "output"
            out.mkdir(parents=True, exist_ok=True)
            (out / "clip.mp4").write_bytes(b"video-bytes")
            return json.dumps({"prompt_id": "p1"}).encode()
        assert url.endswith("/history/p1")
        return json.dumps({"p1": self.history} if self.history else {}).encode()


def _job(root: Path, job_id: str = "j1") -> None:
    (root / "jobs").mkdir(parents=True, exist_ok=True)
    job = {
        "workflow": {"1": {"class_type": "UNETLoader", "inputs": {"unet_name": "a.safetensors", "x": ["2", 0]}}},
        "models": {"a.safetensors": ["unet", "https://h/a.safetensors"], "unused.safetensors": ["vae", "https://h/u"]},
    }
    (root / "jobs" / f"{job_id}.json").write_text(json.dumps(job))


def _status(root: Path) -> dict[str, Any]:
    return json.loads((root / "jobs" / "j1.status.json").read_text())


def _run(root: Path, vm: FakeVm, **kw: Any) -> dict[str, Any]:
    cw.run_job(root, "j1", cw.Deps(vm.shell, vm.spawn, vm.fetch, lambda _s: None), **kw)
    return _status(root)


def test_first_job_installs_comfyui_fetches_only_needed_weights_and_returns_the_file(tmp_path: Path) -> None:
    _job(tmp_path)
    vm = FakeVm(tmp_path)
    status = _run(tmp_path, vm)
    assert status["state"] == "done" and (tmp_path / "jobs" / status["file"]).read_bytes() == b"video-bytes"
    assert ["git", "-C", str(tmp_path / "comfy"), "checkout", "-q", cw.COMFY_COMMIT] in vm.commands
    kept = (tmp_path / "requirements.vcu.txt").read_text().split()
    assert kept == ["torchsde", "pillow"]  # Colab's own CUDA build of torch must not be replaced
    downloads = [c for c in vm.commands if c[0] == "curl"]
    assert len(downloads) == 1 and downloads[0][-1] == "https://h/a.safetensors"
    assert (tmp_path / "comfy/models/unet/a.safetensors").exists()
    server = vm.spawned[0]
    assert "--input-directory" in server and str(tmp_path / "input") in server and "127.0.0.1" in server


def test_second_job_reuses_the_running_server_and_weights(tmp_path: Path) -> None:
    _job(tmp_path)
    _run(tmp_path, FakeVm(tmp_path))
    again = FakeVm(tmp_path, boots_after=0)
    assert _run(tmp_path, again)["state"] == "done"
    assert again.commands == [] and again.spawned == []


def test_a_failing_graph_is_reported_as_a_workflow_error(tmp_path: Path) -> None:
    _job(tmp_path)
    vm = FakeVm(tmp_path, history={"status": {"status_str": "error", "messages": ["boom"]}, "outputs": {}})
    status = _run(tmp_path, vm)
    assert (status["state"], status["kind"]) == ("error", "workflow") and "boom" in status["error"]


def test_a_graph_without_output_is_a_workflow_error(tmp_path: Path) -> None:
    _job(tmp_path)
    status = _run(tmp_path, FakeVm(tmp_path, history={"outputs": {}}))
    assert status["kind"] == "workflow" and "no output" in status["error"]


@pytest.mark.parametrize(("vm_kw", "word"), [({"boots_after": 10**9}, "did not start"), ({"history": {}}, "timeout")])
def test_machine_problems_are_setup_errors(tmp_path: Path, vm_kw: dict[str, Any], word: str) -> None:
    _job(tmp_path)
    status = _run(tmp_path, FakeVm(tmp_path, **vm_kw), boot_polls=3, job_polls=3)
    assert status["kind"] == "setup" and word in status["error"]


def test_default_dependencies_run_real_commands(tmp_path: Path) -> None:
    deps = cw.default_deps()
    marker = tmp_path / "m"
    deps.shell([sys.executable, "-c", f"open({str(marker)!r}, 'w').write('x')"])
    assert marker.exists()
    log = tmp_path / "log"
    deps.spawn([sys.executable, "-c", "print('hi')"], log)
    source = tmp_path / "f.txt"
    source.write_text("data")
    assert deps.fetch(source.as_uri()) == b"data"


def test_main_runs_the_named_job(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[Path, str]] = []
    monkeypatch.setattr(cw, "run_job", lambda root, job_id, deps: seen.append((root, job_id)))
    cw.main([str(tmp_path), "j9"])
    assert seen == [(tmp_path, "j9")]


def test_the_worker_uses_only_the_standard_library() -> None:
    """It is uploaded alone to the VM: it cannot import this package."""
    tree = ast.parse(Path(cw.__file__).read_text("utf-8"))
    names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert names <= set(sys.stdlib_module_names) | {"__future__"}


def test_an_interrupted_install_is_finished_without_cloning_again(tmp_path: Path) -> None:
    _job(tmp_path)
    (tmp_path / "comfy").mkdir()
    (tmp_path / "comfy" / "main.py").write_text("")
    (tmp_path / "comfy" / "requirements.txt").write_text("pillow\n")
    vm = FakeVm(tmp_path)
    assert _run(tmp_path, vm)["state"] == "done"
    assert not any(c[:2] == ["git", "clone"] for c in vm.commands) and any("pip" in c for c in vm.commands)
