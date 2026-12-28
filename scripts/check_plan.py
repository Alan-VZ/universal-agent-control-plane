"""Check local files, the staged Git index, or a pull request's plan records."""

import argparse
from datetime import date
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PLAN, TODO, DONE = FILES = ("docs/DEVELOPMENT_PLAN.md", "docs/UACP-TODO.md", "docs/COMPLETED.md")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def tasks(text, mark):
    entries = re.findall(r"^- \[([ x])\] \*\*([A-Z0-9]+)\*\* (.+)$", text, re.M)
    require(len(entries) == text.count("- ["), "Malformed task, preserve its stable ID")
    result = {}
    for box, key, title in entries:
        require(box == mark and key not in result, f"Wrong checkbox or duplicate ID {key}")
        result[key] = title
    return result


def activity(text):
    require(text.count("\n## Activity\n") == 1, "Missing or duplicate activity section")
    lines = [s for s in text.split("\n## Activity\n")[1].splitlines() if s.strip()]
    require(lines and lines[0] == "| Date | ID | Owner | State | Evidence | Next action |",
            "Preserve the activity header")
    rows = []
    for line in lines[2:]:
        fields = [s.strip() for s in line.split("|")[1:-1]]
        require(len(fields) == 6 and all(fields) and line.endswith("|"), "Incomplete activity row")
        day, key, owner, state, evidence, action = fields
        date.fromisoformat(day)
        require(state in {"open", "active", "progress", "failed", "blocked", "done"},
                f"Bad state for {key}")
        require(len(evidence) >= 12 and len(action) >= 5, f"Supply evidence and next action for {key}")
        rows.append(tuple(fields))
    return rows


def check(files, previous=None):
    text = files[PLAN]
    plan, todo, done = (tasks(files[p], "x" if p == DONE else " ") for p in FILES)
    require(not (plan.keys() & todo.keys() or done.keys() & (plan.keys() | todo.keys())),
            "Each task must have exactly one home")
    require("RELEASE" in plan or "RELEASE" in done, "Preserve RELEASE")
    current = re.findall(r"^\*\*Current task: ([A-Z0-9]+)\*\*", text, re.M)
    require(len(current) == 1, "Name one current task")
    rows = activity(text)
    states = {}
    for _, key, _, state, _, _ in rows:
        require(key in plan or key in done, f"Cannot log work on unplanned task {key}")
        require(states.get(key) != "done", f"Open a linked regression for {key}")
        states[key] = state
    require({k for k, v in states.items() if v == "done"} == done.keys(),
            "Archive and done evidence must match")
    active = {k for k, v in states.items() if v in {"active", "progress", "failed"}}
    if plan:
        require(current[0] in plan and states.get(current[0]) in {"active", "progress", "failed", "blocked"}
                and active <= set(current), "Select one current task and park other work")
    else:
        require(current == ["NONE"], "Use NONE when plan is empty")
    if not previous:
        return
    old = activity(previous[PLAN])
    require(len(rows) > len(old) and rows[:len(old)] == old,
            "Append new task evidence without replacing prior activity")
    added = rows[len(old):]
    touched = {row[1] for row in added}
    require(current[0] in touched or not plan, "Record progress or failure on the current task")
    if DONE not in previous:
        # One-time conversion from the original two-file checklist.
        original = set(re.findall(r"^- \[.\] \*\*([A-Z0-9]+)(?: · |\*\*)",
                                  previous[PLAN] + "\n" + previous[TODO], re.M))
        require(original <= plan.keys() | todo.keys() | done.keys(), "Lost a legacy ID")
        return
    prior, backlog, archived = (tasks(previous[p], "x" if p == DONE else " ") for p in FILES)
    require(files[DONE].startswith(previous[DONE]), "Completion history is append-only")
    require(archived.items() <= done.items(), "Preserve completed work")
    quick = set()
    for _, key, _, state, evidence, _ in added:
        if evidence.startswith("Quick win under "):
            parent = re.fullmatch(r"Quick win under ([A-Z0-9]+): .+", evidence)
            require(parent and parent[1] in prior and parent[1] in plan
                    and f"**Current task: {parent[1]}**" in previous[PLAN]
                    and parent[1] in touched and key not in prior
                    and key == current[0] and state == "active",
                    "Link a new quick win to the previous current task and log its return point")
            quick.add(key)
    for key, title in backlog.items():
        if key not in todo:
            require(plan.get(key) == title and key in touched, f"Promote {key} intact before work")
            if "RELEASE" not in archived:
                require(key in quick, "Keep enhancements parked unless linked as a quick win")
    for key, title in prior.items():
        if key not in plan:
            require(done.get(key) == title and key in touched, f"Cannot drop or rewrite {key}")
        elif plan[key] != title:
            require(key in touched, f"Log scope change for {key}")
    require(done.keys() - archived.keys() <= prior.keys(), "Plan first, complete later")
    require(plan.keys() - prior.keys() <= touched, "Log new plan tasks")
    if "RELEASE" in done and "RELEASE" not in archived:
        require(not plan, "Cannot accept release with outstanding original work")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--base")
    group.add_argument("--staged", action="store_true")
    args = parser.parse_args()
    previous = {}
    if args.base or args.staged:
        base = args.base or "HEAD"
        rev = git("rev-parse", "--verify", "--end-of-options", base + "^{commit}").strip()
        names = git("ls-tree", "-r", "--name-only", rev, "--", *FILES).splitlines()
        previous = {p: git("show", f"{rev}:{p}") for p in names}
    if args.staged:
        tracked = git("ls-files", "--cached", "--", *FILES).splitlines()
        require(set(tracked) == set(FILES), "Stage all three workflow documents before committing")
    files = {p: git("show", ":" + p) if args.staged else (ROOT / p).read_text(encoding="utf8")
             for p in FILES}
    check(files, previous)
    if args.staged and DONE in previous:
        promoted = tasks(previous[TODO], " ").keys() & tasks(files[PLAN], " ").keys()
        new_rows = activity(files[PLAN])[len(activity(previous[PLAN])):]
        if promoted or any(r[4].startswith("Quick win under ") for r in new_rows):
            paths = git("diff", "--cached", "--name-only").splitlines()
            require(set(paths) <= set(FILES), "Commit promotion alone before implementation")
    print("Plan verified. Review evidence and authorization separately.")


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        raise SystemExit(f"Plan check failed: {error}") from error
