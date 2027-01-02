# UACP project status and resumption

Follow [environment checks](ENVIRONMENT.md) before resuming. Verify every running host separately under ENV07.

<a href="../README.md"><img align="right" src="uacp-logo.png" width="64" alt="UACP home"></a>

## Current status

Use the primary checkout and compare its commit with GitHub main. Local Beta 1
is a fixed stdio release. The development branch combines the MCP discovery work,
video skills, optional Perplexity support and the Windows corrections through
[PR #21](https://github.com/Alan-VZ/universal-agent-control-plane/pull/21).
The Windows review run at 1c525ee failed. Native acceptance remains open.
Keep generated operations disabled and HTTP on localhost.

## Operator checks

Start with the [verification record](VERIFICATION.md) and the original proposal.
Keep overages at $0. Record Playpen and Windows deployment results separately.

Before resuming, read [cost limits](AGENT_COST_CONTROLS.md). Verify both the
installed server path and the shared instructions. The development source
includes the [wheel lock check](UACP_WINDOWS_ACCEPTANCE.md#development-branch-safeguards),
[quarantine safeguards](UACP_COMPONENT_LIFECYCLE.md#development-branch-safeguards)
and [failure retention](LOCAL_BETA_QUICKSTART.md). These fixes do not establish
native Windows acceptance. Recheck all affected documentation before publication.

## Resume from one plan

Follow the [local workflow](WORKFLOW.md). Check the latest failed or blocked
row before retrying. [Completed work](COMPLETED.md) stays linked to the plan.

Open [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) for the current assignment,
dependencies and completion history. Only [quick wins](WORKFLOW.md#quick-wins) may come from the
[enhancement backlog](UACP-TODO.md) before release.

The latest retained [PR 21 native run](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/52055943371)
recorded **4 passed, 3 failed, 43 blocked**. The consumer timed out waiting for
a response. Authority exit was unconfirmed. The local execution report is
`PR21-MERGE-AND-NATIVE-ACCEPTANCE.md` in the review folder. Earlier records
below describe other commits.

## Historical evidence through PR 18

The original workspace's 41 paths have been reconciled. Machine-specific MCP
settings, Pages deployment, discussion notes, brainstorming and the old acceptance
proposal remain on the save branch. Review the disposition before closing PR #20.

## Historical verification

- A clean Windows clone of `a92286e` installed in a fresh Python 3.13 virtual
  environment with the base editable install. Dependency and registry checks
  passed. A local MCP client discovered 26 tools on both server starts,
  received healthy status and retrieved `demo/phase = review` after restart.
  This did not exercise the VS Code UI, a wheel install or the Authority service.
- Integration registered 26 tools, including profile discovery, state listing,
  skill descriptions, health checks and optional paid Perplexity access.
  119 focused checks passed. Full integrated CI and native acceptance remain open.
- [Ordinary CI 51604215328](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/51604215328)
  passed all six jobs on the Windows review commit. This result covers the earlier tree.
- PR #17 reached 47 passes, one failure and two blocked assertions. PR #18
  corrected the controlled reader, but the subsequent run stopped earlier.

## Earlier PR 18 Windows blocker

[Native run 51606000403](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/51606000403)
had **7 passes, 3 failures and 40 blocked**. P05-reviewer sent its request and timed
out waiting for a response. Authority exit was unconfirmed. C01-services and
C03-resources failed, and the harness retained run-owned resources on the
disposable runner. N02-read, N02-write and N01-fallback never executed.

The investigation identified an unbounded cancellation wait and SQLite errors
escaping request handling. The exact trigger remains unknown. Do not assume
database contention or treat this as proof that the reader fix failed.

## Evidence on the development computer

The sibling folder `universal-agent-control-plane-review` contains
`PR20-INTEGRATION-a92286e.md`, `PR18-MERGE-AND-NATIVE-ACCEPTANCE.md`,
`native-run-51606000403-hashes.json` and
`AUTHORITY-RESPONSE-TIMEOUT-ROOT-CAUSE-INVESTIGATION.md`.
The investigation SHA-256 is
`3B2B28FED6CFF9576B660CBC4891A74E12084361338FE621F36B856A1B2F86F9`.
These files are local evidence. They do not travel with a fresh Git clone.
