#!/usr/bin/env bash
# Runs OUTSIDE the container (that is where the GitHub login is). Pushes new asset pictures to the `assets-review`
# branch every 90 minutes until the render log says DONE or STOPPED. It builds commits with a private git index, so the
# checked-out branch, the real index and the working tree are never touched. `--once` publishes a single checkpoint.
set -uo pipefail
cd "$(dirname "$0")/.."
BRANCH=assets-review
LOG=output/review/assets_publish.log
RENDER_LOG=output/review/assets_unattended.log
EVERY=5400
export GIT_TERMINAL_PROMPT=0
say() { echo "[$(date '+%d/%m %H:%M')] $*" >>"$LOG"; }

publish() {
  local parent tree commit index list
  git fetch -q origin "$BRANCH" 2>/dev/null && parent=$(git rev-parse FETCH_HEAD) || {
    git fetch -q origin dev || return 1
    parent=$(git rev-parse origin/dev)
  }
  index=$(mktemp -u) list=$(mktemp)
  GIT_INDEX_FILE=$index git read-tree "$parent" || return 1
  # .gitignore applies (third-party reference photos stay out); pictures still being written and the rejected
  # bo_cap_tin_dung master are skipped
  GIT_INDEX_FILE=$index git ls-files -o -m --exclude-standard -- assets/characters assets/scenes assets/review assets/wardrobe/outfits |
    grep -v "^assets/characters/bo_cap_tin_dung/" |
    while read -r f; do [[ -f $f && $(($(date +%s) - $(stat -c %Y "$f"))) -gt 120 ]] && echo "$f"; done >"$list"
  [[ -s $list ]] && GIT_INDEX_FILE=$index git add --pathspec-from-file="$list"
  tree=$(GIT_INDEX_FILE=$index git write-tree)
  rm -f "$index" "$list"
  if [[ $tree == "$(git rev-parse "$parent^{tree}")" ]]; then say "nothing new"; return 0; fi
  commit=$(git -c user.name=Claude -c user.email=noreply@anthropic.com commit-tree "$tree" -p "$parent" -m "chore(assets): unreviewed render checkpoint $(date '+%d/%m %H:%M')

Waiting for the director's review before merging into dev.

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_012yMeQN7TaAN1CsegyxoWRD") || return 1
  git push -q origin "$commit:refs/heads/$BRANCH" || return 1
  say "pushed ${commit:0:7}: $(git diff --name-only "$parent" "$commit" | wc -l) files"
}

if [[ ${1:-} == --once ]]; then publish; exit; fi
say "publisher started"
while true; do
  if grep -qE "\] (DONE|STOPPED)" "$RENDER_LOG" 2>/dev/null; then
    sleep 150 # let the last pictures pass the age filter
    until publish; do say "final push failed, retrying"; sleep 600; done
    say "publisher finished"
    exit 0
  fi
  sleep "$EVERY"
  publish || say "push failed, will try again at the next checkpoint"
done
