# Local development workflow

The primary checkout is the working copy. Edit, test, inspect the staged
diff and commit locally before pushing. Do not edit on GitHub or use a cloud
writer. A saved commit is not a push, a merge, an installation or a release.

## One ID, one home

1. [To-do](UACP-TODO.md) holds unstarted ideas. Give each a permanent ID
   and a verifiable outcome. Do not start enhancements before RELEASE.
2. [Plan](DEVELOPMENT_PLAN.md) holds open work. After owner selection, move
   the exact unchecked line from To-do into the plan **in its own local commit**.
   Record owner, acceptance test, dependencies, scope and cost limit. Use a
   single current task. Mark the previous task blocked or open before switching.
   New release blockers go directly into the plan with an ID and next check.
3. [Completed](COMPLETED.md) holds verified work. Move the unchanged line
   here, change only its checkbox to checked and append a done row in the
   plan. Record test result, evidence reference, reviewer and residual risk.
   If nothing remains, use **Current task: NONE**. Never erase a completion.
   Open a new linked regression ID if a previously passing check fails.

## Record as you go

Append to the plan immediately at each meaningful result, failure, blocker,
decision, change of operator and before leaving a session. Use one row per event.
Keep failures even after a fix. Record a failed check's name, observed result,
safe log location and next diagnostic. Do not record secrets or raw prompts.

```text
| 2026-12-28 | W2 | Operator | failed | Response check timed out, see run ID | Compare client receive time |
| 2026-12-28 | W2 | Operator | blocked | No native run authorized | Wait for owner decision |
```

Verify actual results independently. A reviewer may disagree. Log the reason
and keep unresolved work open. Only Alan accepts RELEASE. No action here
authorizes spending, private data transfer, native runs or automated review.

## Before each commit

Run from this repository with Python 3.10 or newer. On a fresh clone, inspect
the hook and check for existing hooks before installing. The tracked hook
is installed locally by the following command. Git does not clone live hooks.

```powershell
python scripts/install_plan_hook.py
python scripts/check_plan.py
git diff --cached --stat
python scripts/check_plan.py --staged
```

Stage only intended paths including the plan before the last two checks.
The pre-commit hook compares staged documents with HEAD. A working-copy
edit alone does not count. Run the applicable tests and review
[documentation coverage](VERIFICATION.md). After a push compare local HEAD
with the remote branch. Do not merge until the owner and required checks agree.

## Enforcement boundaries

The hook checks standard local commits, not edits in progress. It cannot
observe every failure, validate claims, prevent bypass by an administrator
or enforce deadlines. Never bypass it. The PR workflow checks plan changes
against the base. Require the checks and restrict direct pushes in GitHub
branch protection for server-side enforcement. This document cannot enable
those settings. The first migration imports historical results. Subsequent
commits enforce the three-document transitions. Submit promotion separately
if the PR base still has the item in To-do. Log any exception before proceeding.
