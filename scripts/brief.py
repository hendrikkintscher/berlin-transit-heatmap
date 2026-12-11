# ruff: noqa
# fmt: off
# (vendored into repos with their own lint rules: kept out of their ruff check and ruff format)
"""A session's start state, printed in one run (brain S-144, 2026-12-07). Stdlib only, never raises.

    py C:/Claude/project-templates/kit/ckit/brief.py [--no-pull] [--repo DIR]
    py scripts/brief.py [--no-pull]         # a repo's synced copy (sync_template.py), same file, runs without the kit

Runs in the working directory (`--repo DIR` for another one). Sections, in this order, each only when it has content:
  Left by an earlier session:   uncommitted files (`git status --porcelain`, at most 15, then "… N more") and commits
                not pushed (against the upstream; no upstream: against every remote; no remote: none), at most 10
                (T-025: with the handover stamps gone, this is how a dead session's leftovers show)
  Pull          `git pull --rebase` result (`--no-pull` skips it and prints nothing for it). A dirty tree is never
                pulled (no --autostash: it would stash another session's files): one line "Pull: skipped, ..."
  Decisions waiting   open `kind: decision` tasks without `decided`: id, title, `shown`
  In work       `started` set, no `waits`, not passed: id, title, last sentence of the notes
  Waiting       `waits` set: id, on what
  Next          up to 7 open tasks whose deps all passed, by priority (high, normal, low)
  Last commits  the last five
  Hook failures the lines of <git dir>/claude/hook-failures.log (written by the brain's hooks; emptied once printed)
Both list shapes work (`[...]` and `{"features": [...]}`). Needs no ~/.claude. An unreadable part is one line saying so.
Next leaves out tasks already shown above (decisions, in work, waiting) and `kind: dropped`.
"""
import argparse
import json
import pathlib
import re
import sys

try:
    from ckit.git import git
except ImportError:  # run as a script: kit/ is not on the path yet
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
    try:
        from ckit.git import git
    except ImportError:  # a repo's synced copy (scripts/brief.py): no kit beside it, so its own small git()
        import subprocess

        def git(*args, cwd=None, timeout=60):
            """(ok, out) like ckit.git.git: never raises."""
            try:
                r = subprocess.run(["git", *[str(a) for a in args]], cwd=cwd, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=timeout)
            except (subprocess.TimeoutExpired, OSError) as e:
                return False, str(e)
            return (True, r.stdout.rstrip("\n")) if r.returncode == 0 else (False, (r.stderr or r.stdout).strip())

TITLE_MAX = 110
LEFT_FILES = 15
LEFT_COMMITS = 10
NEXT_MAX = 7
COMMITS = 5
RANK = {"high": 0, 1: 0, "medium": 1, "normal": 1, 2: 1, 3: 1, "low": 2, 4: 2, 5: 2}


def one_line(text, limit=TITLE_MAX):
    s = " ".join(str(text if text is not None else "").split())
    return s if len(s) <= limit else s[:limit - 1].rstrip() + "…"


def last_sentence(notes):
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", str(notes or "").strip()) if p.strip()]
    return parts[-1] if parts else ""


def load_tasks(repo):
    """(tasks, error): error is a one-line text or '' ; (None, '') when the repo has no feature_list.json."""
    path = pathlib.Path(repo) / "feature_list.json"
    if not path.is_file():
        return None, ""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        return None, f"feature_list.json could not be read: {one_line(e)}"
    if isinstance(data, dict):
        data = data.get("features", data.get("tasks"))
        if not isinstance(data, list):
            data = next((v for v in data.values() if isinstance(v, list)), None) if isinstance(data, dict) else None
    if not isinstance(data, list):
        return None, "feature_list.json could not be read: no task list found"
    return [t for t in data if isinstance(t, dict)], ""


def uncommitted(repo):
    """Lines of `git status --porcelain` ([] when clean or not a repo); same as end.py's (no import between them)."""
    ok, out = git("status", "--porcelain", "-uall", cwd=repo)
    return [ln for ln in out.splitlines() if ln.strip()] if ok else []


def unpushed(repo):
    """Commits not pushed: against the upstream, else against every remote; none when the repo has no remote."""
    ok, out = git("log", "@{u}..HEAD", "--oneline", cwd=repo)
    if ok:
        return [ln for ln in out.splitlines() if ln]
    ok, remotes = git("remote", cwd=repo)
    if not ok or not remotes.strip():
        return []
    ok, out = git("log", "HEAD", "--not", "--remotes", "--oneline", cwd=repo)
    return [ln for ln in out.splitlines() if ln] if ok else []


def left_section(repo):
    files, commits = uncommitted(repo), unpushed(repo)
    if not files and not commits:
        return []
    out = ["Left by an earlier session:"]
    if files:
        out.append(f"- uncommitted files: {len(files)}")
        out += [f"  {one_line(ln, 140)}" for ln in files[:LEFT_FILES]]
        if len(files) > LEFT_FILES:
            out.append(f"  … {len(files) - LEFT_FILES} more")
    if commits:
        out.append(f"- commits not pushed: {len(commits)}")
        out += [f"  {one_line(ln, 140)}" for ln in commits[:LEFT_COMMITS]]
        if len(commits) > LEFT_COMMITS:
            out.append(f"  … {len(commits) - LEFT_COMMITS} more")
    return out


def pull_section(repo):
    if uncommitted(repo):  # T-025: never --autostash another session's files; leave the tree as it is
        return ["Pull: skipped, uncommitted files (see above)"]
    ok, out = git("pull", "--rebase", "-q", cwd=repo)
    if ok:
        return [f"Pull: ok{(' - ' + one_line(out)) if out else ''}"]
    return [f"Pull failed: {one_line(out) or 'no output'}"]


def task_sections(tasks):
    done = {t.get("id") for t in tasks if t.get("passes")}
    open_ = [t for t in tasks if not t.get("passes") and t.get("kind") != "dropped"]
    seen_ids = set()
    out = []

    dec = [t for t in open_ if t.get("kind") == "decision" and not t.get("decided")]  # decided: work left, not his call
    if dec:
        out.append("Decisions waiting:")
        for t in dec:
            shown = t.get("shown")
            out.append(f"- {t.get('id')} {one_line(t.get('title'))}" + (f" | shown: {one_line(shown)}" if shown else ""))
            seen_ids.add(t.get("id"))

    work = [t for t in open_ if t.get("started") and not t.get("waits") and t.get("id") not in seen_ids]  # T-022: a waiting task is not in work
    if work:
        out.append("In work:")
        for t in work:
            note = last_sentence(t.get("notes"))
            out.append(f"- {t.get('id')} {one_line(t.get('title'))}" + (f" | {one_line(note)}" if note else ""))
            seen_ids.add(t.get("id"))

    wait = [t for t in open_ if t.get("waits")]
    if wait:
        out.append("Waiting:")
        for t in wait:
            out.append(f"- {t.get('id')} waits on: {one_line(t.get('waits'))}")
            seen_ids.add(t.get("id"))

    def ready(t):
        deps = t.get("deps") or []
        return t.get("id") not in seen_ids and all(d in done for d in (deps if isinstance(deps, list) else [deps]))

    nxt = sorted((t for t in open_ if ready(t)), key=lambda t: RANK.get(t.get("priority"), 1))
    if nxt:
        out.append("Next:")
        for t in nxt[:NEXT_MAX]:
            out.append(f"- {t.get('id')} {t.get('priority') or 'normal'} | {one_line(t.get('title'))}")
        if len(nxt) > NEXT_MAX:
            out.append(f"  ({len(nxt) - NEXT_MAX} more open in feature_list.json)")
    return out


def commits_section(repo):
    ok, out = git("log", f"-{COMMITS}", "--format=%h %s", cwd=repo)
    if not ok:
        return [f"Last commits: could not be read: {one_line(out)}"]
    return ["Last commits:"] + [f"- {one_line(ln, 140)}" for ln in out.splitlines()] if out else []


def failures_section(repo):
    ok, gd = git("rev-parse", "--absolute-git-dir", cwd=repo)
    if not ok:
        return []
    log = pathlib.Path(gd) / "claude" / "hook-failures.log"
    if not log.is_file():
        return []
    try:
        lines = [ln.strip() for ln in log.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
    except OSError as e:
        return [f"Hook failures: log could not be read: {one_line(e)}"]
    try:  # printed once: empty the log (only after reading it; a failed clear is not worth a failure)
        log.write_text("", encoding="utf-8")
    except OSError:
        pass
    return ["Hook failures:"] + [f"- {one_line(ln, 200)}" for ln in lines] if lines else []


def brief(repo, pull=True):
    out = []
    parts = [lambda: left_section(repo)]
    parts += [lambda: pull_section(repo)] if pull else []
    parts.append(lambda: _tasks(repo))
    parts += [lambda: commits_section(repo), lambda: failures_section(repo)]
    for part in parts:
        try:
            out += part()
        except Exception as e:  # never fail a session start
            out.append(f"one part could not be read: {one_line(e)}")
    return "\n".join(out)


def _tasks(repo):
    tasks, err = load_tasks(repo)
    if err:
        return [err]
    return task_sections(tasks) if tasks else []


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--no-pull", action="store_true", help="skip git pull")
    ap.add_argument("--repo", default=".", help="the repo folder (default: the working directory)")
    a = ap.parse_args(argv)
    try:
        text = brief(a.repo, pull=not a.no_pull)
    except Exception as e:
        text = f"brief failed: {one_line(e)}"
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if text:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
