"""Only the full-body turnaround of each locked character (no expression, face or mouth pictures).

The storyboard video flow composes shots from the master picture, so these angles are references for the director and
for composing hard poses; the rest of the "actor pack" is not needed. Existing pictures are skipped.
"""

import sys
from pathlib import Path

from vcu_studio.config import load_config
from vcu_studio.core.lore_manager import LoreManager
from vcu_studio.engines import character_model as cm
from vcu_studio.engines.image_gen import build_requests, generate_assets, make_backend

# the set the first cast already has; the three newer body poses are not wanted
TURNAROUND = ("back", "profile_left", "profile_right", "three_quarter_left", "three_quarter_right")


def main(argv: list[str]) -> None:
    root = Path(".").resolve()
    cfg = load_config(root)
    bible = LoreManager(root, cfg.duration).load_bible()
    locked = cm.load_locks(root)
    wanted = {f"angle_{name}" for name in TURNAROUND}
    requests = [r for r in build_requests(bible, only="model") if r.shot in wanted and r.id in locked]
    missing = [r for r in requests if not (root / r.out_path).exists()]
    print(
        f"turnarounds: {len(requests)} pictures of {len(locked)} locked characters, {len(missing)} missing", flush=True
    )
    if "--count" in argv:
        return
    if "--one" in argv:
        missing = missing[:1]
    backend = make_backend("comfyui", root, cfg)
    for number, request in enumerate(missing, 1):  # one at a time, so the log shows progress
        for result in generate_assets([request], backend, root):
            print(f"{number}/{len(missing)} {request.out_path} {getattr(result, 'status', '')}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
