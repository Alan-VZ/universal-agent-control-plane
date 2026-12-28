from pathlib import Path

import pytest

from scripts.check_plan import DONE, FILES, PLAN, TODO, check, tasks

ROOT = Path(__file__).resolve().parents[1]


def row(key, state):
    return f"| 2026-12-28 | {key} | Alan | {state} | Check result recorded | Review logs |\n"


def sample():
    return {
        PLAN: """**Current task: A1**
- [ ] **A1** Check result
- [ ] **RELEASE** Sign off

## Activity

| Date | ID | Owner | State | Evidence | Next action |
| --- | --- | --- | --- | --- | --- |
""" + row("A1", "active"),
        TODO: "- [ ] **01** Future idea\n",
        DONE: "# Completed\n",
    }


def test_inventory():
    files = {name: (ROOT / name).read_text(encoding="utf8") for name in FILES}
    check(files)
    ids = set().union(*(tasks(files[name], "x" if name == DONE else " ") for name in FILES))
    for prefix, count in [("", 22), ("TC", 12), ("G", 12), ("GL", 6), ("B", 3)]:
        assert {f"{prefix}{i:02}" for i in range(1, count + 1)} <= ids


@pytest.mark.parametrize("state", ["progress", "failed", "blocked"])
def test_recorded_progress(state):
    files = sample()
    files[PLAN] += row("A1", state)
    check(files, sample())


def test_no_update():
    with pytest.raises(ValueError):
        check(sample(), sample())


@pytest.mark.parametrize("bad", ["deleted", "duplicate", "rewrite", "unplanned", "premature", "missing"])
def test_reject_bad_transition(bad):
    files = sample()
    files[PLAN] += row("A1", "progress")
    if bad == "deleted":
        files[TODO] = ""
    if bad == "duplicate":
        files[TODO] += "- [ ] **A1** Duplicate\n"
    if bad == "rewrite":
        files[PLAN] = files[PLAN].replace("Alan", "Joe")
    if bad == "unplanned":
        files[PLAN] += row("01", "active")
    if bad == "premature":
        files[DONE] += files[TODO].replace("[ ]", "[x]")
        files[TODO] = ""
        files[PLAN] += row("01", "done")
    if bad == "missing":
        files[PLAN] = files[PLAN].replace("Check result recorded", "")
    with pytest.raises(ValueError):
        check(files, sample())


def finish(files, key, following):
    new = files.copy()
    item = next(line for line in files[PLAN].splitlines() if line.startswith(f"- [ ] **{key}**"))
    new[DONE] += item.replace("[ ]", "[x]") + "\n"
    new[PLAN] = files[PLAN].replace(item + "\n", "").replace("task: " + key, "task: " + following)
    new[PLAN] += row(key, "done")
    if following != "NONE":
        new[PLAN] += row(following, "active")
    check(new, files)
    return new


def promote(files):
    new = files.copy()
    new[PLAN] = files[PLAN].replace("task: NONE", "task: 01").replace(
        "## Activity", files[TODO] + "\n## Activity"
    ) + row("01", "active")
    new[TODO] = ""
    return new


def test_complete_then_promote_then_archive():
    files = finish(sample(), "A1", "RELEASE")
    released = finish(files, "RELEASE", "NONE")
    promoted = promote(released)
    check(promoted, released)
    finish(promoted, "01", "NONE")


@pytest.mark.parametrize("existing", [True, False])
def test_quick_win(existing):
    before = sample()
    files = promote(before)
    if not existing:
        before[TODO] = ""
    files[PLAN] = files[PLAN].replace("task: A1", "task: 01").replace(
        row("01", "active"), row("A1", "blocked") + row("01", "active").replace(
            "Check result recorded", "Quick win under A1: restore full-size link"))
    check(files, before)
    files[PLAN] = files[PLAN].replace("under A1:", "under RELEASE:")
    with pytest.raises(ValueError, match="Link a new"):
        check(files, before)


def test_freeze_and_archive_integrity():
    files = promote(sample())
    files[PLAN] = files[PLAN].replace("task: A1", "task: 01").replace(
        row("01", "active"), row("A1", "blocked") + row("01", "active"))
    with pytest.raises(ValueError, match="parked"):
        check(files, sample())
    archived = finish(sample(), "A1", "RELEASE")
    files = archived.copy()
    files[DONE] = files[DONE].replace("Check result", "Changed")
    files[PLAN] += row("RELEASE", "progress")
    with pytest.raises(ValueError, match="append-only"):
        check(files, archived)
