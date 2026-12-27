# UACP project status and resumption

<a href="../README.md"><img align="right" src="uacp-logo.png" width="64" alt="UACP home"></a>

**Checkpoint after PR #18 · Local evaluation only.** Resume on
`integration/uacp-release`. The combined source is on GitHub. Windows deployment
is blocked. Local Beta 1 targets stdio only. Installed MCP and Playpen remain unchanged.

**First action on return:** [check for a new Authority reliability PR](https://github.com/Alan-VZ/universal-agent-control-plane/pulls).
Compare its head and CI results with the checkpoint below. The last investigation
proposed fixes. No follow-up PR was visible at this checkpoint.

## Where the work lives

| Reference | Checkpoint | What to do with it |
| --- | --- | --- |
| [Integration source](https://github.com/Alan-VZ/universal-agent-control-plane/tree/a92286e2160a23f1236331a5a1fbecd4e5ca0c0c) | `a92286e2160a23f1236331a5a1fbecd4e5ca0c0c` | Starting point for combined review. These docs follow that source commit. |
| [Windows review branch, PR #18](https://github.com/Alan-VZ/universal-agent-control-plane/pull/18) | `8cd45fb9c6d0d5e0d20b1c935a3f765121e6ff9f` | Already included in integration. Check for subsequent fixes. |
| [MCP discovery](https://github.com/Alan-VZ/universal-agent-control-plane/commit/41ecb0905ae7c04cb91c76ae1adc93ccc2b37a49) | `41ecb09` | Already included, along with main at `9df5de3` and its KISS preamble. |
| [Preservation PR #20](https://github.com/Alan-VZ/universal-agent-control-plane/pull/20) | `96a9480` | Open at checkpoint. Keep for recovery. Its selected changes and fixes for 11 review findings are in integration. Avoid merging the old branch wholesale. |
| Approved Windows production source | `07a09dfd6832f6c661e852de6c5aef9cfb1da9f9` | Predates integration. Review the final production revision before a separate pin update. |

The original workspace's 41 paths have been reconciled. Machine-specific MCP
settings, Pages deployment, discussion notes, brainstorming and the old acceptance
proposal remain on the save branch. Review the disposition before closing PR #20.

## What is verified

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

## Windows release blocker

[Native run 51606000403](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/51606000403)
had **7 passes, 3 failures and 40 blocked**. P05-reviewer sent its request and timed
out waiting for a response. Authority exit was unconfirmed. C01-services and
C03-resources failed, and the harness retained run-owned resources on the
disposable runner. N02-read, N02-write and N01-fallback never executed.

The investigation identified an unbounded cancellation wait and SQLite errors
escaping request handling. The exact trigger remains unknown. Do not assume
database contention or treat this as proof that the reader fix failed.

## Resume in order

1. Fetch current branch heads. Check for an existing correction and any newer
   native run before duplicating work. Keep Copilot's active worktree separate.
2. Review bounded cancellation, pending buffer lifetime, sanitized database
   refusals and payload-free reviewer diagnostics. Require mocked regressions
   and ordinary CI. Check that a failed request leaves the listener responsive.
3. Integrate reviewed fixes without dropping MCP changes. Review the resulting
   source, then update the approved pin separately. Run ordinary CI on the
   exact integrated revision and inspect every failure or skip.
4. For the supported Windows review branch, verify its resulting SHA and CI.
   Obtain fresh authorization before one disposable native run. Preserve artifacts.
   Require 50 passes, verified cleanup and repeatable startup and shutdown.
5. Follow the [Local Beta checklist](LOCAL_BETA.md) for packaging, VS Code,
   backups and rollback. Review before merging to main, tagging, upgrading
   installed clients or connecting Playpen. Keep generated operations disabled.

Local stdio evaluation can proceed independently using the
[quick start](LOCAL_BETA_QUICKSTART.md). Defer remote access and the agent
traffic dashboard until the basic release is stable.

## Evidence on the development computer

The sibling folder `universal-agent-control-plane-review` contains
`PR20-INTEGRATION-a92286e.md`, `PR18-MERGE-AND-NATIVE-ACCEPTANCE.md`,
`native-run-51606000403-hashes.json` and
`AUTHORITY-RESPONSE-TIMEOUT-ROOT-CAUSE-INVESTIGATION.md`.
The investigation SHA-256 is
`3B2B28FED6CFF9576B660CBC4891A74E12084361338FE621F36B856A1B2F86F9`.
These files are local evidence. They do not travel with a fresh Git clone.
