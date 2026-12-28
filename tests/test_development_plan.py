from pathlib import Path
import re

import pytest

from scripts.check_plan import check

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = """**Current task: A1**
- [ ] **A1** Check result
- [ ] **RELEASE** Sign off

## Activity

| Date | ID | Owner | State | Evidence | Next action |
| --- | --- | --- | --- | --- | --- |
| 2026-12-27 | A1 | Alan | active | Baseline recorded | Verify tests |
"""


def test_plan_and_enhancement_inventory():
    check((ROOT / "docs/DEVELOPMENT_PLAN.md").read_text(encoding="utf-8"))
    text = (ROOT / "docs/UACP-TODO.md").read_text(encoding="utf-8")
    ids = re.findall(r"^- \[[ x]\] \*\*((?:TC|G)?[0-9]+)(?: |\*\*)", text, re.M)
    assert len(ids) == len(set(ids))
    for prefix, count in [("", 22), ("TC", 12), ("G", 12)]:
        assert {f"{prefix}{i:02}" for i in range(1, count + 1)} <= set(ids)


@pytest.mark.parametrize("candidate", [
    SAMPLE, SAMPLE.replace("[ ] **A1", "[x] **A1"),
    SAMPLE.replace("**RELEASE**", "**A1**"),
    SAMPLE.replace("Baseline recorded", "edited history"),
    SAMPLE.replace("Alan", ""), SAMPLE.replace("task: A1", "task: B1"),
    SAMPLE.replace("**RELEASE**", "**OTHER**"),
])
def test_missing_or_inconsistent_evidence_fails(candidate):
    with pytest.raises(ValueError):
        check(candidate, SAMPLE)


def test_recorded_progress():
    check(SAMPLE + "| 2026-12-28 | A1 | Alan | active | Validation running | Review logs |\n", SAMPLE)
