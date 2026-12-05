#!/usr/bin/env python3
"""AI storyboard reviewer: looks at each new storyboard before the GPU renders it and fixes what is plainly wrong.

Runs on the host (Claude Code or Antigravity live there, not in the container), talks to the dashboard's MCP endpoint with the
factory token, and does what the owner would: factory_storyboard (the picture), factory_storyboard_map (which script line draws
which picture), then factory_retake for a defective picture or factory_approve. It costs model usage, so it is opt-in:
  - turn on `review_boards` in the dashboard (renders wait for a review, at most `review_wait_sec`, then go on anyway);
  - run:  scripts/factory-reviewer.py [--client claude|agy] [--max-per-day 40] [--once] [--dry]
stdlib only; every action shows in the factory audit log under the MCP client's name."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DASH = "http://127.0.0.1:8765"
TOOLS = ["factory_storyboard", "factory_storyboard_map", "factory_retake", "factory_approve", "factory_episode"]
PROMPT = """You review the storyboard of episode {n} of an animated animal-village comedy before it is rendered (GPU time is expensive).
1. Call factory_storyboard(episode={n}) and LOOK at the contact sheet. Every character must be an anthropomorphic ANIMAL. Defects:
   a human person, a duplicated character in one picture, a wrong species or clothes, fire, text or watermark, a broken body.
2. If a picture is defective, call factory_storyboard_map(episode={n}) to get its script line and part, then factory_retake(episode={n}, line=..., part=..., staging=<one English sentence that states the picture correctly, e.g. which animals are in it and where>).
   Retake at most 4 pictures. Do not retake a picture only because the background repeats.
3. If you retook any picture, do NOT approve: the sheet is drawn again and you will be asked to look at it again (unless a picture already has take 3 or more: then approve).
   If the sheet is fine, call factory_approve(episode={n}).
Finish with two short lines: what you saw, what you did."""


def call(path, data=None):
    request = urllib.request.Request(DASH + path, data=data, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(request, timeout=30) as reply:
        return json.loads(reply.read())


def candidates(status):
    seen = {}
    for q in status["queue"]:
        sheet = ROOT / "output" / f"ep_{q['number']:03d}" / "storyboard" / "storyboard.png"
        marker = sheet.parent.parent / ".reviewed_board"
        if q["stage"] == "boarded" and not q["approved"] and sheet.exists():
            if not marker.exists() or marker.read_text().strip() != str(int(sheet.stat().st_mtime)):
                seen[q["number"]] = (sheet, marker)
    return seen


def review(n, sheet, marker, client):
    token = (ROOT / "data" / "mcp_token").read_text().strip()
    out = ROOT / "output" / f"ep_{n:03d}" / "review.txt"
    if client == "claude":
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as cfg:
            json.dump(
                {
                    "mcpServers": {
                        "vcu-factory": {
                            "type": "http",
                            "url": DASH + "/mcp",
                            "headers": {"Authorization": "Bearer " + token},
                        }
                    }
                },
                cfg,
            )
        os.chmod(cfg.name, 0o600)
        allow = ",".join(f"mcp__vcu-factory__{t}" for t in TOOLS)
        cmd = [
            "claude",
            "-p",
            PROMPT.format(n=n),
            "--mcp-config",
            cfg.name,
            "--strict-mcp-config",
            "--allowedTools",
            allow,
        ]
    else:  # Antigravity: the server was added with `agy mcp add`; allow just the tools this review needs
        rules = [f"mcp(vcu-factory/{t})" for t in TOOLS]
        cmd = [
            "agy",
            "-p",
            PROMPT.format(n=n),
            "--model",
            "gemini-4-neon-low",
            "--settings",
            json.dumps({"permissions": {"allow": rules}}),
        ]
        cfg = None
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=420, stdin=subprocess.DEVNULL, cwd=ROOT)
        out.write_text(done.stdout[-3000:] + done.stderr[-500:], encoding="utf-8")
        ok = done.returncode == 0
    except subprocess.TimeoutExpired:
        out.write_text("review timed out", encoding="utf-8")
        ok = False
    finally:
        if cfg:
            os.unlink(cfg.name)
    marker.write_text(str(int(sheet.stat().st_mtime)) if sheet.exists() else "x")
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--client", choices=("claude", "agy"), default="claude")
    ap.add_argument("--max-per-day", type=int, default=40)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--dry", action="store_true", help="only list the storyboards that would be reviewed")
    args = ap.parse_args()
    ledger = ROOT / "data" / "factory_reviewer.json"
    while True:
        status = call("/api/factory")
        today = time.strftime("%Y-%m-%d")
        used = json.loads(ledger.read_text()) if ledger.exists() else {}
        if used.get("day") != today:
            used = {"day": today, "count": 0}
        waiting = candidates(status)
        if waiting and not status["review_boards"]:
            print("review_boards is off: renders do not wait for a review. Turn it on in the dashboard.", flush=True)
        for n, (sheet, marker) in sorted(waiting.items()):
            if args.dry:
                print(f"would review ep{n}")
                continue
            if used["count"] >= args.max_per_day:
                print("daily review limit reached", flush=True)
                break
            print(f"{time.strftime('%H:%M')} reviewing ep{n} with {args.client}...", flush=True)
            ok = review(n, sheet, marker, args.client)
            used["count"] += 1
            ledger.write_text(json.dumps(used))
            print(
                f"{time.strftime('%H:%M')} ep{n} review {'done' if ok else 'failed'} (see output/ep_{n:03d}/review.txt)",
                flush=True,
            )
        if args.once or args.dry:
            return 0
        time.sleep(120)


if __name__ == "__main__":
    sys.exit(main())
