#!/usr/bin/env bash
# Runs where `gh` is logged in (the ai-agents toolbox, not the render container). Every 90 minutes it commits the new
# asset pictures to `dev`, merges `dev` into `main` and pushes both, until the render log says DONE or STOPPED.
# Commits are built with a private git index (no branch is checked out), so a running render is never disturbed; the
# local `dev` branch is fast-forwarded when it was in step with the remote. `--once` publishes a single checkpoint.
set -uo pipefail
cd "$(dirname "$0")/.."
LOG=output/review/assets_publish.log
RENDER_LOG=output/review/assets_unattended.log
EVERY=5400
export GIT_TERMINAL_PROMPT=0
say() { echo "[$(date '+%d/%m %H:%M')] $*" >>"$LOG"; }
as_claude() { git -c user.name=Claude -c user.email=noreply@anthropic.com "$@"; }
TRAILER="Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_012yMeQN7TaAN1CsegyxoWRD"

commit_to_dev() {
  local parent tree commit index list
  parent=$(git rev-parse origin/dev)
  index=$(mktemp -u) list=$(mktemp)
  GIT_INDEX_FILE=$index git read-tree "$parent" || return 1
  # .gitignore applies (third-party reference photos stay out); pictures still being written and the unapproved
  # bo_cap_tin_dung master are skipped
  GIT_INDEX_FILE=$index git ls-files -o -m --exclude-standard -- assets/characters assets/scenes assets/review assets/wardrobe/outfits |
    grep -v "^assets/characters/bo_cap_tin_dung/" |
    while read -r f; do [[ -f $f && $(($(date +%s) - $(stat -c %Y "$f"))) -gt 120 ]] && echo "$f"; done >"$list"
  [[ -s $list ]] && GIT_INDEX_FILE=$index git add --pathspec-from-file="$list"
  tree=$(GIT_INDEX_FILE=$index git write-tree)
  rm -f "$index"
  if [[ $tree == "$(git rev-parse "$parent^{tree}")" ]]; then rm -f "$list"; say "no new pictures"; return 0; fi
  commit=$(as_claude commit-tree "$tree" -p "$parent" -m "chore(assets): render checkpoint $(date '+%d/%m %H:%M') (not yet reviewed)

$TRAILER") || return 1
  git push -q origin "$commit:refs/heads/dev" || return 1
  git update-ref refs/remotes/origin/dev "$commit"
  if [[ $(git symbolic-ref -q HEAD) == refs/heads/dev && $(git rev-parse HEAD) == "$parent" ]]; then
    git update-ref refs/heads/dev "$commit" "$parent" && git reset -q HEAD --pathspec-from-file="$list"
  fi
  say "dev ${commit:0:7}: $(wc -l <"$list") files"
  rm -f "$list"
}

merge_into_main() {
  local main dev tree commit
  main=$(git rev-parse origin/main) dev=$(git rev-parse origin/dev)
  git merge-base --is-ancestor "$dev" "$main" && return 0
  tree=$(git merge-tree --write-tree "$main" "$dev") || { say "main NOT merged: conflict, resolve by hand"; return 1; }
  commit=$(as_claude commit-tree "$tree" -p "$main" -p "$dev" -m "Merge branch 'dev': asset checkpoint $(date '+%d/%m %H:%M')

$TRAILER") || return 1
  git push -q origin "$commit:refs/heads/main" || return 1
  git update-ref refs/remotes/origin/main "$commit"
  say "main ${commit:0:7} <- dev ${dev:0:7}"
}

publish() {
  git fetch -q origin dev main || return 1
  commit_to_dev && merge_into_main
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
