# UACP development plan

**Start here every session.** This file in the primary repository owns release
scope, order and status. The [enhancement backlog](UACP-TODO.md) is parked until
Alan accepts the original work. A task here never authorizes spend or deployment.

**Current task: PLAN01** — Alan and the implementing agent review the reconstructed
scope below. Confirm the five phases, release criteria and Windows boundary.
Record decisions before changing scope. No feature work is in progress.

## Basis and decision rights

The earliest [README at 4803139](https://github.com/Alan-VZ/universal-agent-control-plane/blob/4803139441b29b6babd66a4d15b04bffacbe0652/README.md)
contains the five phases and six first-release criteria. The [saved handoff](https://github.com/Alan-VZ/universal-agent-control-plane/blob/e8184dfac6e5555349000ba9c647c21f2c07ba25/docs/DISCUSSION_NOTES.md)
prioritizes Windows acceptance. This reconstruction is a working draft.
The location and authorship of any separate original collaborative plan remain
unconfirmed. If found, compare it line by line and log decisions before replacing anything.

Alan owns scope, acceptance and additional permissions. One named implementer
claims each task. A different reviewer checks the stated criteria and records
disagreements. Use a local or verified included reviewer. Never start a paid
review or transfer private data without permission. [Extra budget is $0](AGENT_COST_CONTROLS.md).

## Decisions to confirm at PLAN01

1. Keep both original desktop clients in the acceptance test or explicitly
   revise that requirement. Playpen is additional evidence.
2. Decide whether installed-host testing precedes package publication. An
   unpublished wheel can be tested before making any public release.
3. Identify the independent reviewer and agree which lifecycle requirements
   must pass before release. Until then keep deployment and enhancements on hold.

## Work map

```text
PLAN01  Confirm original scope with Alan
   |
   +-- P1 registry -> P2 installation -> P3 MCP -> P4 local execution
   |                                                  |
   |                                       P5 packaging + migration
   |                                                  |
   |                                       R1-R6 client acceptance
   |
   +-- W1 evidence -> W2 diagnosis -> W3 native verification
   |                                      |
   +-- L1 lifecycle scope decision -------+
                                          |
                         RELEASE owner sign-off
                                          |
                         Parked backlog becomes eligible
```

## Original five phases

A check means the named deliverable has evidence. A check for local behavior
cannot qualify a desktop client or Windows service. Open items remain unchecked.

- [ ] **PLAN01** Confirm or amend this reconstruction. Record owner, reviewer, date and any missing requirements.
- [x] **P1** Define the registry, load instructions, prompts and skills, validate conflicts and resolve a profile. See [registry tests](../tests/test_registry.py) and [live check](VERIFICATION.md).
- [x] **P2** Implement user-scope install, linked skills, managed host configuration, dry run, conflict checks, sync and uninstall. [Installer tests](../tests/test_global_install.py) cover implementation. R4 covers installed clients.
- [x] **P3** Expose stdio, tools, prompts, resources and loopback HTTP. See [schemas](../tests/test_server_schema.py) and [API tests](../tests/test_api.py). Remote exposure is excluded.
- [x] **P4A** Implement local allow-listed execution and namespaced SQLite state with audit. See [execution](../tests/test_execution.py), [storage](../tests/test_storage.py) and [restart evidence](VERIFICATION.md).
- [ ] **P4B** Demonstrate the original installed VS Code and Claude Code contracts. Capture host versions, revision and results separately. Playpen alone cannot close this.
- [ ] **P5A** Install the wheel and registry outside the source checkout. Verify a reproducible launcher and publish the approved package. A wheel build alone is partial.
- [ ] **P5B** Install desktop configuration via CLI. Document and test migration and recovery for existing .github, .claude and .agents content.

## Original release criteria

Use the [beta checklist](LOCAL_BETA.md) as supporting evidence. Record the
same candidate revision for both clients. Preserve the distinction between
a published local beta and a production release.

- [ ] **R1** Show VS Code/Copilot and Claude Code consuming one registry. Record profile and registry revision on both.
- [ ] **R2** Explain resolved instructions and skills before installation and compare the preview with the installed result.
- [ ] **R3** Enumerate tools, prompts and resources on both installed clients. Reconcile differences or document an approved exception.
- [ ] **R4** Run preview, install, repeat, inspect, sync and managed-only rollback. Prove unrelated configuration survives.
- [ ] **R5** Verify authentication, authorization, input validation and audit on mutating paths. Preserve denial evidence and keep HTTP local.
- [ ] **R6** Attach contract and security results for both supported clients, including negative cases and recovery.

## Later Windows and lifecycle requirements

- [x] **W1** Reconcile the latest retained [native run 52055943371](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/52055943371) at 1c525ee. Four passed, three failed, 43 blocked. P05-consumer timed out. C01 and C03 failed. This closes evidence collection only.
- [ ] **W2** Compare client response consumption and Authority shutdown with the [proposal](UACP_WINDOWS_ACCEPTANCE_PROPOSAL.md). Reproduce the first failure or identify the precise missing observation. Preserve existing restrictions.
- [ ] **W3** After separate approval and verified zero overage, follow the [native guide](UACP_WINDOWS_ACCEPTANCE.md) on the eligible reviewed SHA. Require all 50 passes and proven cleanup. No automatic rerun.
- [ ] **L1** Compare [lifecycle conformance](UACP_COMPONENT_LIFECYCLE.md#conformance-milestone) and [the integration contract](UACP_UMBILICAL.md) with the release scope. Record what is required or deferred. Generated activation and execution remain disabled.
- [ ] **RELEASE** Alan reviews evidence for all preceding tasks and records the approved scope, version, commit, checksums, limitations and rollback. Resolve missing criteria explicitly before starting enhancements.

## How to work the plan

1. Read this file and the latest activity. Verify branch and commit. Claim one
   open ID in the current-task line with owner and next check. No parallel writers.
2. Agree on the pass condition with the reviewer. Link the requirement, expected
   files, test and deadline. Compare independent assessments before accepting work.
3. Add newly discovered blockers as unchecked tasks here, with an ID, dependency
   and test. Add optional work only to [UACP-TODO](UACP-TODO.md). Never silently
   expand scope, remove an ID or turn an unresolved dependency into a pass.
4. Append an activity row, including evidence and next action, in the same
   change. Mark done only after verification. If reopening, uncheck and explain.
   Complete [documentation sign-off](VERIFICATION.md). Update the current task.
5. Run `python scripts/check_plan.py --base origin/main` before submitting.
   The PR check compares against its actual base. It checks records and IDs.
   The reviewer must verify the evidence and Alan decides release readiness.
   Only after RELEASE may the owner select a new maintenance or enhancement task.

Append one line per decision. Use ISO date, task, owner, state, evidence and
next action. States are open, active, blocked and done. Never rewrite history.

## Activity

| Date | ID | Owner | State | Evidence | Next action |
| --- | --- | --- | --- | --- | --- |
| 2026-12-27 | P1 | Codex | done | Registry tests and profile resolution at 0834823 | Preserve scope and recheck at release |
| 2026-12-27 | P2 | Codex | done | Installer coverage in tests/test_global_install.py at 0834823 | Preserve scope and recheck at release |
| 2026-12-27 | P3 | Codex | done | MCP and API contracts at 0834823 | Preserve scope and recheck at release |
| 2026-12-27 | P4A | Codex | done | Local Playpen restart in docs/VERIFICATION.md | Preserve scope and recheck at release |
| 2026-12-27 | W1 | Codex | done | Native report 52055943371 reconciled, deployment failed | Preserve scope and recheck at release |
| 2026-12-27 | PLAN01 | Codex | active | Alan confirmed UACP-TODO is deferred. Recovered README 4803139 and PR 21 evidence. | Alan to confirm scope and independent reviewer before implementation |
