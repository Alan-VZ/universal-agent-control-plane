"""Validate UACP task history locally or against a pull request base."""

import argparse
from datetime import date
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PLAN = "docs/DEVELOPMENT_PLAN.md"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def tasks(text):
    entries = re.findall(r"^- \[([ x])\] \*\*([A-Z][A-Z0-9]*)\*\* (.+)$", text, re.M)
    require(entries and len(entries) == text.count("- ["), "Malformed plan task")
    result = {key: mark == "x" for mark, key, _ in entries}
    require(len(result) == len(entries), "Duplicate task ID")
    return result


def activity(text):
    require(text.count("\n## Activity\n") == 1, "Missing or duplicate activity section")
    section = text.split("\n## Activity\n", 1)[1]
    lines = [line for line in section.splitlines() if line.strip()]
    require(len(lines) >= 3 and lines[0] == "| Date | ID | Owner | State | Evidence | Next action |",
            "Keep the activity table header")
    require(all(line.startswith("| ") and line.endswith(" |") for line in lines),
            "Activity must contain only table rows")
    return lines[2:]


def check(text, previous=None):
    items = tasks(text)
    current = re.findall(r"^\*\*Current task: ([A-Z0-9]+)\*\*", text, re.M)
    require(len(current) == 1 and current[0] in items, "Name one current task")
    rows = activity(text)
    states = {}
    for row in rows:
        fields = [s.strip() for s in row.split("|")[1:-1]]
        require(len(fields) == 6 and all(fields), "Incomplete activity row")
        day, key, owner, state, evidence, action = fields
        date.fromisoformat(day)
        require(key in items, f"Unknown task {key}")
        require(state in {"open", "active", "blocked", "done"}, f"Bad state for {key}")
        require(len(evidence) >= 12 and len(action) >= 5, f"Supply evidence and next step for {key}")
        states[key] = state
    for key, done in items.items():
        require(done == (states.get(key) == "done"), f"Checkbox and history disagree for {key}")
    active = {key for key, state in states.items() if state == "active"}
    require(active <= set(current), "Multiple active tasks or stale current task")
    require(states.get(current[0]) in {"active", "blocked"} or
            (current == ["RELEASE"] and all(items.values())), "Record the current task state")
    require("RELEASE" in items and (not items["RELEASE"] or all(items.values())),
            "Cannot release with unfinished tasks")
    if previous is not None:
        old = activity(previous)
        require(len(rows) > len(old) and rows[:len(old)] == old,
                "Append task evidence without replacing existing activity")
        before = tasks(previous)
        require(before.keys() <= items.keys(), "Retain original task IDs")
        touched = {line.split("|")[2].strip() for line in rows[len(old):]}
        for key, done in items.items():
            require(before.get(key) == done or key in touched, f"Log change to {key}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="Local Git revision before this change")
    args = parser.parse_args()
    previous = None
    if args.base:
        def git(*parts):
            return subprocess.check_output(["git", *parts], cwd=ROOT).decode("utf-8")
        sha = git("rev-parse", "--verify", "--end-of-options", args.base + "^{commit}").strip()
        if git("ls-tree", "--name-only", sha, "--", PLAN).strip():
            previous = git("show", f"{sha}:{PLAN}")
    check((ROOT / PLAN).read_text(encoding="utf-8"), previous)
    print("Development plan records verified. Review evidence before approval.")


if __name__ == "__main__":
    main()
