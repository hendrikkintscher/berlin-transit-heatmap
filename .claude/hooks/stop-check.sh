#!/usr/bin/env bash
# Stop hook: when Claude tries to finish a turn with uncommitted code changes, run scripts/check.sh,
# unless this exact working tree already passed it.
# If it fails, exit 2 sends Claude back to fix it (stderr = the failing output).
# Turns that only talked, or only touched docs/bookkeeping files (SKIP_RE), are not checked.
# Synced from project-templates (sync_template.py): edit only between the local markers below.
SKIP_RE='^(docs/|feature_list\.json$|PROGRESS\.md$|CHANGELOG\.md$|VERSION$|\.claude/|\.github/|CLAUDE(\.local)?\.md$|README\.md$|TEMPLATE-README\.md$)'
# >>> local: override SKIP_RE here
# <<< local
IFS= read -r -d '' input || true   # the hook's JSON; a builtin, no process: every process costs ~0.1-0.2 s on Windows
ROOT="${CLAUDE_PROJECT_DIR:-.}"
cd "$ROOT" || exit 0
if [ -d .git ]; then gd=.git; else gd=$(git rev-parse --git-dir 2>/dev/null) || exit 0; fi

# T-012: a working tree that already passed is not checked again (turn end in <= 1 s). Same tree hash and record as
# scripts/check_ok.sh (T-027: `tree` = the tree `git add -A` would commit, never touching the real index), inlined to
# save processes (each git start costs ~0.3 s here, each subshell fork ~0.1 s): the copy of the index stays in .git and
# is copied again only when the real index changed, the hash goes through a file instead of $( ), and `git status`
# runs only when the tree has not passed. Running the check through check_ok.sh records this tree when it passes.
ok=0 tree=""
if [ -f scripts/check_ok.sh ]; then
  ok=1
  idx="$gd/check-ok-index"
  if [ ! -f "$idx" ] || [ "$gd/index" -nt "$idx" ]; then cp "$gd/index" "$idx" 2>/dev/null || : > "$idx"; fi
  if GIT_INDEX_FILE="$idx" git add -A . >/dev/null 2>&1 && GIT_INDEX_FILE="$idx" git write-tree > "$idx.tree" 2>/dev/null; then
    IFS= read -r tree < "$idx.tree" || tree=""
  fi
  if [ -n "$tree" ] && [ -f "$gd/check-ok" ]; then
    while IFS= read -r t; do [ "$t" = "$tree" ] && exit 0; done < "$gd/check-ok"
  fi
fi

changed=0
while IFS= read -r line; do
  [[ "${line##* }" =~ $SKIP_RE ]] || { changed=1; break; }
done < <(git status --porcelain 2>/dev/null)
[ $changed -eq 0 ] && exit 0

if [ $ok -eq 1 ]; then
  out=$(bash scripts/check_ok.sh run scripts/check.sh 2>&1); rc=$?
else
  out=$(bash scripts/check.sh 2>&1); rc=$?
fi
if [ $rc -ne 0 ]; then
  # Claude already went back once for this stop (stop_hook_active): don't loop, tell the person instead.
  if printf '%s' "$input" | grep -qE '"stop_hook_active"[[:space:]]*:[[:space:]]*true'; then
    printf '{"systemMessage": "scripts/check.sh still fails after one fix attempt; the turn ends unchecked. Run it before committing."}\n'
    exit 0
  fi
  { echo "scripts/check.sh failed — fix this before finishing:"; printf '%s\n' "$out" | tail -40; } >&2
  exit 2
fi
exit 0
