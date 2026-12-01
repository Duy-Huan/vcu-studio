"""Runs ON the Colab VM (uploaded as a single file, standard library only).

`python colab_worker.py <root> <job_id>`: reads `<root>/jobs/<job_id>.json` ({"workflow", "models"}), installs ComfyUI
on first use, downloads only the weights this workflow loads, runs it on a ComfyUI server that listens on localhost
only, and writes `<job_id>.status.json` plus the output file next to the job. Status `kind` tells the caller what to do:
"workflow" = the graph failed (retry with another seed), "setup" = this machine is unusable.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

COMFY_REPO = "https://github.com/comfyanonymous/ComfyUI.git"
COMFY_COMMIT = "026ed501e0acf92f3066cfe5075ca3b85629e31e"  # the build the local renders are verified with
SERVER = "http://127.0.0.1:8188"
TORCH_PACKAGES = ("torch", "torchvision", "torchaudio")
BOOT_POLLS = 120  # x 5 s
JOB_POLLS = 2400  # x 5 s


class Deps(NamedTuple):
    shell: Callable[[list[str]], None]
    spawn: Callable[[list[str], Path], None]
    fetch: Callable[..., bytes]
    sleep: Callable[[float], None]


class WorkflowError(Exception):
    pass


def _shell(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def _spawn(cmd: list[str], log: Path) -> None:
    with log.open("ab") as out:
        subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)


def _fetch(url: str, payload: dict[str, Any] | None = None) -> bytes:
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return bytes(response.read())


def default_deps() -> Deps:
    return Deps(_shell, _spawn, _fetch, time.sleep)


def _write_status(root: Path, job_id: str, **status: Any) -> None:
    path = root / "jobs" / f"{job_id}.status.json"
    partial = path.with_suffix(".tmp")
    partial.write_text(json.dumps({**status, "pid": os.getpid()}))
    partial.replace(path)


def _install(root: Path, deps: Deps) -> None:
    comfy = root / "comfy"
    ready = root / "comfy.ready"
    if ready.exists():
        return
    if not (comfy / "main.py").exists():
        deps.shell(["git", "clone", "-q", COMFY_REPO, str(comfy)])
    deps.shell(["git", "-C", str(comfy), "checkout", "-q", COMFY_COMMIT])
    lines = (comfy / "requirements.txt").read_text().splitlines()
    kept = [line for line in lines if line.split("=")[0].split(">")[0].strip() not in TORCH_PACKAGES]
    requirements = root / "requirements.vcu.txt"  # Colab ships a CUDA build of torch: never replace it
    requirements.write_text("\n".join(kept) + "\n")
    deps.shell([sys.executable, "-m", "pip", "install", "-q", "-r", str(requirements)])
    ready.write_text("ok")


def _weights(root: Path, job: dict[str, Any], deps: Deps) -> None:
    loaded = {v for node in job["workflow"].values() for v in node["inputs"].values() if isinstance(v, str)}
    for name in sorted(loaded & set(job["models"])):
        folder, url = job["models"][name]
        target = root / "comfy" / "models" / folder / name
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(name + ".part")
        deps.shell(["curl", "-fsSL", "--retry", "5", "-C", "-", "-o", str(partial), url])
        shutil.move(partial, target)


def _alive(deps: Deps) -> bool:
    try:
        deps.fetch(f"{SERVER}/system_stats")
    except OSError:
        return False
    return True


def _serve(root: Path, deps: Deps, boot_polls: int) -> None:
    if _alive(deps):
        return
    for folder in ("input", "output"):
        (root / folder).mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable, str(root / "comfy" / "main.py"), "--listen", "127.0.0.1", "--port", "8188",
        "--input-directory", str(root / "input"), "--output-directory", str(root / "output"),
    ]  # fmt: skip
    deps.spawn(cmd, root / "comfy.log")
    for _ in range(boot_polls):
        deps.sleep(5)
        if _alive(deps):
            return
    raise RuntimeError(f"ComfyUI did not start (see {root / 'comfy.log'})")


def _execute(root: Path, workflow: dict[str, Any], deps: Deps, job_polls: int) -> Path:
    prompt_id = json.loads(deps.fetch(f"{SERVER}/prompt", {"prompt": workflow}))["prompt_id"]
    for _ in range(job_polls):
        history = json.loads(deps.fetch(f"{SERVER}/history/{prompt_id}"))
        if prompt_id in history:
            break
        deps.sleep(5)
    else:
        raise RuntimeError("timeout waiting for ComfyUI")
    entry = history[prompt_id]
    if entry.get("status", {}).get("status_str") == "error":
        raise WorkflowError(f"ComfyUI failed: {str(entry['status'].get('messages'))[-500:]}")
    files = [f for node in entry["outputs"].values() for group in node.values() for f in group if isinstance(f, dict)]
    videos = [f for f in files if str(f.get("filename", "")).endswith((".mp4", ".webm", ".mov"))]
    chosen = videos or [f for f in files if str(f.get("filename", "")).endswith((".png", ".jpg", ".webp"))]
    if not chosen:
        raise WorkflowError("ComfyUI produced no output file")
    return root / "output" / str(chosen[0].get("subfolder", "")) / str(chosen[0]["filename"])


def run_job(root: Path, job_id: str, deps: Deps, boot_polls: int = BOOT_POLLS, job_polls: int = JOB_POLLS) -> None:
    try:
        job = json.loads((root / "jobs" / f"{job_id}.json").read_text())
        _write_status(root, job_id, state="running", step="install")
        _install(root, deps)
        _write_status(root, job_id, state="running", step="weights")
        _weights(root, job, deps)
        _serve(root, deps, boot_polls)
        _write_status(root, job_id, state="running", step="render")
        made = _execute(root, job["workflow"], deps, job_polls)
        out = root / "jobs" / f"{job_id}.out{made.suffix}"
        shutil.copy(made, out)
        _write_status(root, job_id, state="done", file=out.name)
    except WorkflowError as exc:
        _write_status(root, job_id, state="error", kind="workflow", error=str(exc))
    except Exception as exc:  # anything else means this machine cannot be trusted with more work
        _write_status(root, job_id, state="error", kind="setup", error=f"{type(exc).__name__}: {exc}")


def main(argv: list[str]) -> None:
    run_job(Path(argv[0]), argv[1], default_deps())


if __name__ == "__main__":  # pragma: no cover
    main(sys.argv[1:])
