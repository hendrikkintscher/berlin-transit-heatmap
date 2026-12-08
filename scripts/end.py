# ruff: noqa
# fmt: off
# (vendored into repos with their own lint rules: kept out of their ruff check and ruff format)
"""Say what is dangling when a session stops (brain S-145). Read-only: changes nothing in the repo it inspects.

    py C:/Claude/project-templates/kit/ckit/end.py [--repo PATH] [--no-check]
    py scripts/end.py [--no-check]          # a repo's synced copy (sync_template.py), same file, runs without the kit

Prints, one line each:
  - uncommitted files (tracked changes and untracked files);
  - commits not pushed (against the upstream, else against every remote branch);
  - tasks in work (`started` set, `passes` false) whose id is named in a commit made since their `notes` last
    changed: worked on, no note;
  - the last line and exit code of `scripts/check.sh`, when the repo has one (`--no-check` skips it).
The last line is `dangling: <n>` (files + commits + tasks + 1 for a failing check). Exit code 0 always: outside a git
repo, or with a missing or broken feature_list.json, it says so in one line and goes on.

"Since the notes last changed": the history of feature_list.json is walked newest first; the first commit whose
version of the task has a different `notes` than the next older version (or in which the task first appears) is the
mark. Commits after it that name the id (word match, so S-14 does not match S-145) count. An uncommitted change of the
notes in the working file counts as a note too. Stdlib only.
"""
import argparse
import json
import pathlib
import re
import shutil
import subprocess
import sys

try:
    from ckit.git import git
except ImportError:  # run as a script: kit/ is not on the path yet
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
    try:
        from ckit.git import git
    except ImportError:  # a repo's synced copy (scripts/end.py): no kit beside it, so its own small git()
        def git(*args, cwd=None, timeout=60):
            """(ok, out) like ckit.git.git: never raises."""
            try:
                r = subprocess.run(["git", *[str(a) for a in args]], cwd=cwd, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=timeout)
            except (subprocess.TimeoutExpired, OSError) as e:
                return False, str(e)
            return (True, r.stdout.rstrip("\n")) if r.returncode == 0 else (False, (r.stderr or r.stdout).strip())

TASKS = "feature_list.json"
CHECK_TIMEOUT = 600


def task_list(text):
    """The list of task dicts from the text of a feature_list.json, either shape. Raises ValueError."""
    data = json.loads(text)
    if isinstance(data, dict):
        data = next((v for v in data.values() if isinstance(v, list)), None)
    if not isinstance(data, list):
        raise ValueError("no task list")
    return [t for t in data if isinstance(t, dict)]


def notes_of(tasks, tid):
    """The `notes` of that task, or None when it is not there."""
    for t in tasks:
        if t.get("id") == tid:
            return t.get("notes") or ""
    return None


def tasks_at(repo, h, cache):
    """The task list of feature_list.json at commit h ([] when unreadable); read once per commit."""
    if h not in cache:
        ok, text = git("show", f"{h}:{TASKS}", cwd=repo)
        try:
            cache[h] = task_list(text) if ok else []
        except ValueError:
            cache[h] = []
    return cache[h]


def notes_mark(repo, tid, hashes, cache):
    """Hash of the last commit in which the task's notes changed (or the task appeared); None if never committed.
    `hashes` is the history of feature_list.json, newest first. Stops at the first change, so a long history costs
    only as many `git show` calls as the mark is old."""
    for i, h in enumerate(hashes):
        now = notes_of(tasks_at(repo, h, cache), tid)
        older = notes_of(tasks_at(repo, hashes[i + 1], cache), tid) if i + 1 < len(hashes) else None
        if now is not None and now != older:
            return h
    return None


def commits_naming(repo, tid, since):
    """Subjects of the commits after `since` (exclusive) up to HEAD whose message names the id."""
    ok, out = git("log", f"{since}..HEAD", "--format=%h %s%x00%B%x01", cwd=repo)
    if not ok:
        return []
    pat = re.compile(rf"(?<![\w-]){re.escape(tid)}(?![\w-])")
    hits = []
    for rec in out.split("\x01"):
        head, _, body = rec.strip().partition("\x00")
        if head and pat.search(head + "\n" + body):
            hits.append(head)
    return hits


def uncommitted(repo):
    ok, out = git("status", "--porcelain", "-uall", cwd=repo)
    return [ln for ln in out.splitlines() if ln.strip()] if ok else []


def unpushed(repo):
    """(lines, what they are measured against)."""
    ok, out = git("log", "@{u}..HEAD", "--oneline", cwd=repo)
    if ok:
        return [ln for ln in out.splitlines() if ln], "upstream"
    ok, out = git("log", "HEAD", "--not", "--remotes", "--oneline", cwd=repo)
    return ([ln for ln in out.splitlines() if ln] if ok else []), "no upstream, against all remotes"


def tasks_in_work(repo):
    """(list of (id, title-ish, commits), message or None). Never raises."""
    path = pathlib.Path(repo) / TASKS
    if not path.is_file():
        return [], f"{TASKS}: none in this repo"
    try:
        work = task_list(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError) as e:
        return [], f"{TASKS}: unreadable ({e})"
    ok, head = git("show", f"HEAD:{TASKS}", cwd=repo)
    try:
        committed = task_list(head) if ok else []
    except ValueError:
        committed = []
    ok, out = git("log", "--format=%H", "--", TASKS, cwd=repo)
    hashes, cache, found = (out.split() if ok else []), {}, []
    for t in work:
        tid = t.get("id")
        if not tid or not t.get("started") or t.get("passes") is not False:
            continue
        if (t.get("notes") or "") != (notes_of(committed, tid) or ""):
            continue   # notes changed in the working file: a note is on the way
        mark = notes_mark(repo, tid, hashes, cache)
        if mark is None:
            continue
        hits = commits_naming(repo, tid, mark)
        if hits:
            found.append((tid, hits))
    return found, None


def find_bash():
    """Git's bash on Windows (`bin/bash.exe` next to the Git that is found; never WSL's System32 one), else bash."""
    if sys.platform != "win32":
        return shutil.which("bash")
    g = shutil.which("git")
    if g:
        cand = pathlib.Path(g).resolve().parent.parent / "bin" / "bash.exe"
        if cand.is_file():
            return str(cand)
    for p in (shutil.which("bash"),):
        if p and not any(s in p.lower() for s in ("system32", "windowsapps")):
            return p
    return None


def run_check(repo):
    """(exit code or None, last line). None when it could not run."""
    bash = find_bash()
    if not bash:
        return None, "no bash found"
    try:
        r = subprocess.run([bash, "scripts/check.sh"], cwd=repo, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=CHECK_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, f"timeout after {CHECK_TIMEOUT} s"
    except OSError as e:
        return None, str(e)
    lines = [ln for ln in (r.stdout + "\n" + r.stderr).splitlines() if ln.strip()]
    return r.returncode, (lines[-1].strip() if lines else "(no output)")


def report(repo, check=True):
    """The output lines; the last one is `dangling: <n>`."""
    ok, top = git("rev-parse", "--show-toplevel", cwd=repo)
    if not ok:
        return ["not a git repository: nothing to check", "dangling: 0"]
    repo = top
    out, n = [], 0
    files = uncommitted(repo)
    out.append(f"uncommitted files: {len(files)}")
    out += [f"  {ln}" for ln in files]
    n += len(files)
    commits, against = unpushed(repo)
    out.append(f"commits not pushed: {len(commits)} ({against})")
    out += [f"  {ln}" for ln in commits]
    n += len(commits)
    found, msg = tasks_in_work(repo)
    if msg:
        out.append(msg)
    else:
        out.append(f"tasks worked on, no note since: {len(found)}")
        for tid, hits in found:
            out.append(f"  {tid}: {len(hits)} commit(s) since its notes changed, e.g. {hits[0]}")
        n += len(found)
    if check and (pathlib.Path(repo) / "scripts" / "check.sh").is_file():
        code, last = run_check(repo)
        out.append(f"check.sh: exit {code if code is not None else '-'}: {last}")
        if code != 0 and code is not None:
            n += 1
    out.append(f"dangling: {n}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--no-check", action="store_true", help="do not run scripts/check.sh")
    a = ap.parse_args(argv)
    try:
        lines = report(a.repo, check=not a.no_check)
    except Exception as e:   # never fail a session end
        lines = [f"end.py: {type(e).__name__}: {e}", "dangling: 0"]
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
