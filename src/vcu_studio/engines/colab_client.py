"""A Colab GPU behind the same `VideoClient` interface as the local ComfyUI.

Only GPU graphs travel: inputs are uploaded, `colab_worker.py` runs them on the VM in the background, we poll and
download the result, so every output and cache file still lands in the local episode folder. The session is rented on
first use and must be released with `close()`: an idle Colab session keeps burning compute units.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from vcu_studio.core.runner import CommandError, Runner
from vcu_studio.engines import colab_worker
from vcu_studio.engines.talk_video import ComfyError

REMOTE = "/content/vcu"
BINARY = "vcu-colab"
POLL_SEC = 30.0
MAX_POLLS = 360  # 3 h: the first job also installs ComfyUI and downloads tens of GB of weights
MAX_MISSED = 5
# Google's assign call answers 503 when a strong GPU takes longer than a short request deadline to find: give the CLI a
# long request timeout and a few retries (its own knobs, read by `colab`; anything set by the user wins)
for _name, _value in (
    ("COLAB_CLI_REQUEST_TIMEOUT", "300"),
    ("COLAB_CLI_ASSIGN_RETRIES", "5"),
    ("COLAB_CLI_RETRY_BACKOFF", "15"),
):
    os.environ.setdefault(_name, _value)
WALL_SEC = {"new": 2400, "exec": 300, "upload": 1800, "download": 1800, "stop": 120}  # hard limit per colab call
EXEC_TIMEOUT = "120"  # seconds without output; long work runs in the background, never inside one exec
MARKER = "VCU_STATUS "

_HF = "https://huggingface.co"
_WAN21 = f"{_HF}/Comfy-Org/Wan-2.1/resolve/main/split_files"
_WAN_PACK = f"{_HF}/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files"
_QWEN = f"{_HF}/Comfy-Org/Qwen-Image_ComfyUI/resolve/main/split_files"

# Weights the storyboard flow loads: file name -> (ComfyUI models folder, URL). A test keeps these URLs equal to the
# ones `scripts/vcu-container.sh models` downloads for the local GPU.
MODEL_FILES: dict[str, tuple[str, str]] = {
    url.rsplit("/", 1)[1]: (folder, url)
    for folder, url in (
        ("unet", f"{_WAN21}/diffusion_models/wan2.1_i2v_480p_14B_fp8_scaled.safetensors"),
        ("model_patches", f"{_WAN21}/model_patches/wan2.1_infiniteTalk_multi_fp16.safetensors"),
        ("clip_vision", f"{_WAN21}/clip_vision/clip_vision_h.safetensors"),
        ("loras", f"{_HF}/Kijai/WanVideo_comfy/resolve/main/Lightx2v/"
                  "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors"),
        ("audio_encoders", f"{_HF}/Kijai/wav2vec2_safetensors/resolve/main/wav2vec2-chinese-base_fp16.safetensors"),
        ("clip", f"{_WAN_PACK}/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors"),
        ("vae", f"{_WAN_PACK}/vae/wan_2.1_vae.safetensors"),
        ("unet", f"{_HF}/Comfy-Org/Qwen-Image-Edit_ComfyUI/resolve/main/split_files/diffusion_models/"
                 "qwen_image_edit_2511_fp8mixed.safetensors"),
        ("clip", f"{_QWEN}/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors"),
        ("vae", f"{_QWEN}/vae/qwen_image_vae.safetensors"),
        ("loras", f"{_HF}/lightx2v/Qwen-Image-Edit-2511-Lightning/resolve/main/"
                  "Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors"),
    )
}  # fmt: skip


class ColabError(Exception):
    """The session is unusable (quota, disconnect, setup failure): stop giving it work."""

    code = "COLAB_FAILED"


class ColabVideoClient:
    def __init__(
        self,
        runner: Runner,
        session: str,
        gpu: str = "T4",
        sleep: Callable[[float], None] = time.sleep,
        max_polls: int = MAX_POLLS,
        binary: str = BINARY,
    ) -> None:
        self.runner, self.session, self.gpu = runner, session, gpu
        self.sleep, self.max_polls, self.binary = sleep, max_polls, binary
        self._rented = False
        self._ready = False
        # a long-lived session shared by many episodes: reused when it is still up, never stopped by close()
        self.keep = os.environ.get("VCU_COLAB_KEEP", "")
        if self.keep:
            self.session = self.keep

    # ------------------------------------------------------------ CLI plumbing
    def _cli(self, *args: str) -> str:
        try:
            # `colab --timeout` only counts silence and a stuck call never returns (one hung 2 h 15 min): cap the wall clock
            limit = str(WALL_SEC.get(args[0], 600))
            return self.runner.run(["timeout", "-k", "10", limit, self.binary, *args])
        except CommandError as exc:
            raise ColabError(f"colab {args[0]} failed: {exc}") from exc

    def _exec(self, code: str) -> str:
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "cell.py"
            script.write_text(code, encoding="utf-8")
            return self._cli("exec", "-s", self.session, "-f", str(script), "--timeout", EXEC_TIMEOUT)

    def _put(self, local: Path, remote: str) -> None:
        self._cli("upload", "-s", self.session, str(local), remote)

    def _start(self) -> None:
        if self._ready:
            return
        if not self._rented:
            if not (self.keep and f"[{self.session}]" in self._cli("sessions")):
                self._cli("new", "-s", self.session, "--gpu", self.gpu)
            self._rented = True
        folders = [f"{REMOTE}/{name}" for name in ("jobs", "input", "output")]
        self._exec(f"import os\nfor d in {folders!r}:\n    os.makedirs(d, exist_ok=True)\n")
        self._put(Path(colab_worker.__file__), f"{REMOTE}/colab_worker.py")
        self._ready = True

    # ------------------------------------------------------------ VideoClient
    def upload(self, path: Path, name: str) -> str:
        self._start()
        self._put(path, f"{REMOTE}/input/{name}")
        return name

    def run(self, workflow: dict[str, Any]) -> bytes:
        self._start()
        job_id = uuid.uuid4().hex[:12]
        with tempfile.TemporaryDirectory() as folder:
            job = Path(folder) / f"{job_id}.json"
            job.write_text(json.dumps({"workflow": workflow, "models": MODEL_FILES}), encoding="utf-8")
            self._put(job, f"{REMOTE}/jobs/{job_id}.json")
        command = ["python3", f"{REMOTE}/colab_worker.py", REMOTE, job_id]
        self._exec(
            "import subprocess\n"
            f"subprocess.Popen({command!r}, stdout=open('{REMOTE}/jobs/{job_id}.log', 'ab'), "
            "stderr=subprocess.STDOUT, start_new_session=True)\n"
        )
        status = self._wait(job_id)
        if status["state"] == "error":
            if status.get("kind") == "workflow":
                raise ComfyError(str(status.get("error")))
            raise ColabError(f"colab VM failed: {status.get('error')}")
        with tempfile.TemporaryDirectory() as folder:
            local = Path(folder) / str(status["file"])
            self._cli("download", "-s", self.session, f"{REMOTE}/jobs/{status['file']}", str(local))
            return local.read_bytes()

    def _poll_code(self, job_id: str) -> str:
        return (
            "import json, os\n"
            f"p = '{REMOTE}/jobs/{job_id}.status.json'\n"
            "s = json.load(open(p)) if os.path.exists(p) else {'state': 'running'}\n"
            "if s['state'] == 'running' and 'pid' in s:\n"
            "    try:\n"
            "        with open(f\"/proc/{s['pid']}/stat\") as f:\n"
            "            gone = f.read().split()[2] == 'Z'\n"
            "    except OSError:\n"
            "        gone = True\n"
            "    s = {'state': 'dead'} if gone else s\n"
            f"print('{MARKER}' + json.dumps(s))\n"
        )

    def _wait(self, job_id: str) -> dict[str, Any]:
        missed = 0
        for _ in range(self.max_polls):
            self.sleep(POLL_SEC)
            try:
                output = self._exec(self._poll_code(job_id))
                line = next(x for x in output.splitlines() if x.startswith(MARKER))
            except (ColabError, StopIteration) as exc:
                missed += 1
                if missed >= MAX_MISSED:
                    raise ColabError(f"lost contact with colab session {self.session}: {exc}") from exc
                continue
            missed = 0
            status: dict[str, Any] = json.loads(line[len(MARKER) :])
            if status["state"] == "dead":
                raise ColabError("the render worker stopped on the colab VM without a result")
            if status["state"] != "running":
                return status
        raise ColabError(f"timeout waiting for colab job {job_id}")

    def free(self) -> None:
        """Nothing to hand back: the remote card has no other local user."""

    def close(self) -> None:
        if not self._rented:
            return
        self._rented = self._ready = False
        if self.keep:
            return  # the session outlives this episode; lanes.py keeps it alive and a person stops it
        try:
            self._cli("stop", "-s", self.session)
        except ColabError as exc:
            print(
                f"WARNING: could not stop colab session {self.session} ({exc}). It may keep burning compute units: "
                f"check `{self.binary} sessions` and stop it.",
                file=sys.stderr,
                flush=True,
            )
