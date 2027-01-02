# Local development workflow

The primary checkout is the working copy. Edit, test, inspect the staged
diff and commit locally before pushing. Do not edit on GitHub or use a cloud
writer. A saved commit is not a push, a merge, an installation or a release.

## One ID, one home

1. [To-do](UACP-TODO.md) holds unstarted ideas. Give each a permanent ID
   and a verifiable outcome. Before RELEASE, only quick wins qualify.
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

## Numbered scope before work

Give every work item a permanent line ID, checkbox and observable result.
Include small opportunistic improvements before starting them. Never reuse
or renumber IDs. Keep failures and blocked lines open. Move verified lines
to Completed with the same ID and checked box. Record evidence and remaining
limits in Activity. Distinguish local, pushed, merged and live verification.

## Quick wins

While working in an area, finish a useful loose end if it fits the existing
time, permissions and $0 extra budget and has a simple check. Restoring a
full-size map link while editing the README qualifies. Building a new viewer
does not. No separate owner selection is needed within this allowance.

1. Log the current ID as open or blocked with the exact return point.
   Move the unchanged To-do line into Plan or give a newly spotted improvement
   a fresh plan ID. Make it current. Commit this planning change locally first.
2. Start its active evidence with the parent ID as shown below. State the
   benefit and how to verify it. Take one at a time. Never chain detours.
3. Check the result and affected documentation. Archive verified work.
   If it grows, fails or needs broader access, record evidence and leave it
   blocked. Restore the parent as current and log its next step either way.

```text
| 2026-12-28 | A1 | Operator | open | Paused README review at architecture map | Resume at installation section |
| 2026-12-28 | Q1 | Operator | active | Quick win under A1: restore full-size map link | Verify SVG opens |
```

## Keep the design current

Check the plan, backlog and relevant design before editing. Reuse existing IDs.
Record new ideas in To-do or a clearly marked future design section and link
related items. Log decisions, rejected alternatives and failures under the
current ID. A pending permission blocks dependent actions. Continue only
independent authorized checks within the current task. Recheck before resuming.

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

Use the [project interpreter](ENVIRONMENT.md) from the primary checkout. On a fresh clone, inspect
the hook and check for existing hooks before installing. The tracked hook
is installed locally by the following command. Git does not clone live hooks.

```powershell
.\.venv\Scripts\python.exe -I -B scripts/project.py hook
.\.venv\Scripts\python.exe -I -B scripts/project.py plan
git diff --cached --stat
.\.venv\Scripts\python.exe -I -B scripts/project.py plan --staged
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
