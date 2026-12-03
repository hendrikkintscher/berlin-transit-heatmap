#!/usr/bin/env bash
# Remembers which trees passed scripts/check.sh in this clone, so pre-push need not run the same check again (T-027).
#   check_ok.sh run <check.sh> [args]  run the check; on a pass record the working tree (if it did not change meanwhile)
#   check_ok.sh tree                   hash of the working tree as `git add -A` would commit it (tracked + untracked, not ignored)
#   check_ok.sh passed <tree>...       exit 0 when every tree is recorded
# Record: $(git rev-parse --git-path check-ok), newest last, the last 50 trees. Never committed, never shared.
# Synced from project-templates (sync_template.py): edit only between the local markers below.
# >>> local
# <<< local
set -u
cd "$(dirname "$0")/.." || exit 1

tree() {   # a throwaway copy of the index, so the real staging area is untouched
  local idx t
  idx=$(mktemp) || return 1
  cp "$(git rev-parse --git-path index)" "$idx" 2>/dev/null || : > "$idx"
  t=$(GIT_INDEX_FILE="$idx" git add -A . >/dev/null 2>&1 && GIT_INDEX_FILE="$idx" git write-tree 2>/dev/null)
  rm -f "$idx"
  [ -n "$t" ] && echo "$t"
}

case "${1:-}" in
  run)
    shift
    check=$1; shift
    before=$(tree)
    CHECK_OK_INNER=1 bash "$check" "$@"
    rc=$?
    if [ $rc -eq 0 ] && [ -n "$before" ] && [ "$(tree)" = "$before" ]; then
      rec=$(git rev-parse --git-path check-ok)
      { [ -f "$rec" ] && grep -vx "$before" "$rec"; echo "$before"; } | tail -n 50 > "$rec.tmp" && mv "$rec.tmp" "$rec"
    fi
    exit $rc ;;
  tree)
    tree ;;
  passed)
    shift
    rec=$(git rev-parse --git-path check-ok)
    [ -f "$rec" ] && [ $# -gt 0 ] || exit 1
    for t in "$@"; do grep -qx "$t" "$rec" || exit 1; done ;;
  *)
    echo "usage: check_ok.sh run <check.sh> [args] | tree | passed <tree>..." >&2
    exit 2 ;;
esac
