#!/usr/bin/env python3
"""Adopt a Colab runtime that was opened in the web UI so `vcu-colab exec/upload/download/stop -s NAME` can drive it.

`colab new` is refused with HTTP 503 for strong GPUs (googlecolab/google-colab-cli #273/#282/#292) while the web UI still
allocates them. The CLI only knows sessions written in its local state file; the server lists every assignment of the
account with a proxy token, so this script copies one of them into that state.

usage (inside the container): colab_adopt.py [--name NAME] [--gpu A100]    (without --name it only lists)
"""

import argparse
import sys

from colab_cli.common import State
from colab_cli.state import SessionState


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", help="local session name to give the runtime")
    ap.add_argument("--gpu", help="adopt the first unknown runtime with this accelerator (e.g. A100)")
    args = ap.parse_args()
    state = State()
    known = {s.endpoint for s in state.store.list().values()}
    found = state.client.list_assignments()
    for a in found:
        mark = "known" if a.endpoint in known else "NEW (not in the CLI state)"
        print(f"{a.endpoint} | {a.accelerator.name} | {a.machine_shape.name} | {mark}")
    if not args.name:
        return 0
    wanted = [a for a in found if a.endpoint not in known and (not args.gpu or a.accelerator.name == args.gpu.upper())]
    if not wanted:
        print("nothing to adopt", file=sys.stderr)
        return 1
    a = wanted[0]
    info = a.runtime_proxy_info
    state.store.add(
        SessionState(
            name=args.name,
            token=info.token,
            url=info.url,
            endpoint=a.endpoint,
            token_expires_at=info.expires_at(),
            variant=a.variant.name,
            accelerator=a.accelerator.name,
            machine_shape=a.machine_shape.name,
        )
    )
    print(f"adopted {a.endpoint} ({a.accelerator.name}) as session '{args.name}'")
    return 0


if __name__ == "__main__":
    sys.exit(main())
