# UACP development plan

**Start here every session.** This file in the primary repository owns release
scope, order and status. The [enhancement backlog](UACP-TODO.md) normally waits for
release except for [quick wins](WORKFLOW.md#quick-wins). A task here never authorizes spend or deployment.

**Current task: ENV07** — Codex. S04 remains blocked on provider evidence.
[Completed work](COMPLETED.md) · [Mandatory workflow](WORKFLOW.md)

[Later enhancements and dependencies](UACP-TODO.md#shared-discovery-and-decisions) follow the [integration design](UACP_UMBILICAL.md#shared-discovery-and-decisions).

## Scope of work for VS Code safeguards and consolidation

Alan owns scope. Codex implements locally. Independent reviewer pending.
Follow the numbered lines in order. S05 is read-only and can proceed while
host evidence is pending. Stop before any unverified cost. S04 covers policy and provider evidence. No implied credential or billing changes.
No native dispatch, paid calls or folder removal. Return to PLAN01
after consolidation. See [checked lines](COMPLETED.md#safeguards-and-consolidation).

- [ ] **S04** Verify the provider blocks extra spending and automatic paid review. Record evidence without secrets.
- [ ] **FC01** Verify a UACP-accessible Firecrawl key, included balance, maximum call cost and enforceable $0 overage boundary. Record no secrets.
- [ ] **FC02** Expose Firecrawl search directly through UACP. Verify safe refusal on missing credentials, unknown or exhausted credit, concurrent calls and refreshed allowances.
- [ ] **FC03** Verify a real included search through UACP in VS Code, check the usage delta and document the tested version. Only then mark Firecrawl installed.
- [ ] **S06** Obtain independent review of the exact proposed revision, including source pin, documentation and rollback.
- [ ] **S07** Run authorized ordinary CI on the reviewed revision and record the SHA and results.
- [ ] **S08** Merge the verified revision into main within owner approval. Record merge SHA and check results.
- [ ] **S09** Sync the primary checkout to main and verify a clean tree, matching GitHub SHA and working connections.

## Shared environment roadmap

Before the next development task, resolve the project and activity first.
This applies to people, agents, editors, terminals, MCP clients and automation.
See [the launcher guide](ENVIRONMENT.md) and [completed checks](COMPLETED.md#project-environment). Keep S06/S07 evidence tied to 929ee12. $0 extra.

| Activity | Use | Check before proceeding |
| --- | --- | --- |
| Edit or review | Primary Git root and assigned plan ID | Confirm branch, revision and shared file owners |
| Develop or test locally | Windows `.venv\Scripts\python.exe` or POSIX `.venv/bin/python` under that root | Verify runtime and imports. Use this interpreter for pytest and pip |
| Connect via MCP | Approved server, project `registry/` and designated data root | Verify running version and actual paths separately from the terminal |
| Test in isolation | Disposable data and scratch paths | Never use live state or run permission-changing tests locally |
| Run authorized CI | Workflow matrix and pinned source | Verify source equality and runner interpreter |
| Hand off | Plan activity and completed evidence | Record revision, tools, results, gaps and shared resources still in use |

Use approved project-relative paths. If a check fails, stop that activity
and log the mismatch. Never silently switch environments or install globally.
Shared tools do not transfer credentials or expand permissions.

- [ ] **ENV03** Route every participant through the same project locations and approved tools. Verify each launch path independently and record gaps.
- [ ] **ENV07** Compare actual paths and tool versions across Codex, VS Code/Copilot, CLI and connected MCP hosts. Record evidence per host.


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
                         General backlog work begins
```

## Original five phases

Only unfinished tasks live here. [Completed work](COMPLETED.md) preserves the original criteria.
A local pass cannot qualify a desktop client or Windows service.

- [ ] **PLAN01** Confirm or amend this reconstruction. Record owner, reviewer, date and any missing requirements.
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

- [ ] **W2** Compare client response consumption and Authority shutdown with the [proposal](UACP_WINDOWS_ACCEPTANCE_PROPOSAL.md). Reproduce the first failure or identify the precise missing observation. Preserve existing restrictions.
- [ ] **W3** After separate approval and verified zero overage, follow the [native guide](UACP_WINDOWS_ACCEPTANCE.md) on the eligible reviewed SHA. Require all 50 passes and proven cleanup. No automatic rerun.
- [ ] **L1** Compare [lifecycle conformance](UACP_COMPONENT_LIFECYCLE.md#conformance-milestone) and [the integration contract](UACP_UMBILICAL.md) with the release scope. Record what is required or deferred. Generated activation and execution remain disabled.
- [ ] **RELEASE** Alan reviews evidence for all preceding tasks and records the approved scope, version, commit, checksums, limitations and rollback. Resolve missing criteria explicitly before starting enhancements.

## How to work the plan

Follow [the workflow](WORKFLOW.md). Before editing, move approved work here
with its original ID and acceptance test. Log every milestone, failure, blocker,
handoff and verification immediately. Keep this activity history append-only.
Move verified items to [completed](COMPLETED.md) and select the next task.
The release decision requires Alan's acceptance and all original requirements.
States: open, active, progress, failed, blocked, done. A failed task stays open.

## Activity

| Date | ID | Owner | State | Evidence | Next action |
| --- | --- | --- | --- | --- | --- |
| 2026-12-27 | P1 | Codex | done | Registry tests and profile resolution at 0834823 | Preserve scope and recheck at release |
| 2026-12-27 | P2 | Codex | done | Installer coverage in tests/test_global_install.py at 0834823 | Preserve scope and recheck at release |
| 2026-12-27 | P3 | Codex | done | MCP and API contracts at 0834823 | Preserve scope and recheck at release |
| 2026-12-27 | P4A | Codex | done | Local Playpen restart in docs/VERIFICATION.md | Preserve scope and recheck at release |
| 2026-12-27 | W1 | Codex | done | Native report 52055943371 reconciled, deployment failed | Preserve scope and recheck at release |
| 2026-12-27 | PLAN01 | Codex | active | Alan confirmed UACP-TODO is deferred. Recovered README 4803139 and PR 21 evidence. | Alan to confirm scope and independent reviewer before implementation |
| 2026-12-28 | PLAN01 | Codex | blocked | Owner requested workflow controls before scope review | Resume with Alan after FLOW01 |
| 2026-12-28 | GL01 | Codex | done | Imported prior completion from 8031e48. Path override tests and docs/GLAMA_INSPECTOR.md | Retain historical scope |
| 2026-12-28 | B01 | Codex | done | Imported prior completion from 8031e48. Checklist and route review in docs/LOCAL_BETA.md | Retain historical scope |
| 2026-12-28 | 02 | Codex | done | Imported prior completion from 8031e48. README routing and profile guidance at 8031e48 | Retain historical scope |
| 2026-12-28 | 03 | Codex | done | Imported prior completion from 8031e48. Tool definitions and docs/MCP_TOOLS.md at 8031e48 | Retain historical scope |
| 2026-12-28 | FLOW01 | Codex | active | Owner requested local checks and separate completion history | Verify promotion, failures and archiving |
| 2026-12-28 | FLOW01 | Codex | failed | Sandbox denied Git shell startup. Outside it the missing archive was rejected with a traceback. | Report missing staged records clearly and retest |
| 2026-12-28 | FLOW01 | Codex | progress | Thirteen workflow tests passed. Nine completed checkboxes migrated. | Verify installed hook rejects unstaged activity and accepts staged updates |
| 2026-12-28 | FLOW01 | Codex | failed | Formatting isolation matched a table suffix and omitted the new To-do from staging. Hook rejected inconsistent IDs. | Match whole rows and recheck index |
| 2026-12-28 | FLOW01 | Codex | done | Local commit 39a810d passed staged hook after whole-row isolation. Thirteen transition tests passed. | Verify publication separately. Alan reviews server policy |
| 2026-12-28 | PLAN01 | Codex | blocked | Awaiting owner decision on original host and lifecycle scope | Confirm scope and independent reviewer with Alan |
| 2026-12-28 | FLOW02 | Codex | active | Alan requested small improvements during planned work | Test linked promotions and preserve release scope |
| 2026-12-28 | FLOW02 | Codex | done | 15 plan checks passed including new and existing quick wins and invalid parent rejection. Self-check only. | Resume PLAN01 |
| 2026-12-28 | PLAN01 | Codex | blocked | Quick win rule updated. Original scope still awaits Alan. | Confirm scope and independent reviewer |
| 2026-12-28 | PLAN01 | Codex | blocked | Scope confirmation remains pending | Resume scope review after DOC01 |
| 2026-12-28 | DOC01 | Codex | active | Quick win under PLAN01: Alan requested README improvements and SQLite requirements | Verify links, folds and three-task example at $0 |
| 2026-12-28 | DOC01 | Codex | done | 19 plan and diagram tests passed. Self-checked overview links and five folds. TC13-TC15 remain planned. | Review rendering after publication |
| 2026-12-28 | PLAN01 | Codex | blocked | Original scope still awaits Alan | Confirm scope and independent reviewer |
| 2026-12-28 | PLAN01 | Codex | blocked | Original scope pending owner confirmation | Resume after DOC02 |
| 2026-12-28 | DOC02 | Codex | active | Quick win under PLAN01: Alan requested search before building tools | Check against lifecycle restrictions and budget |
| 2026-12-28 | DOC02 | Codex | done | 15 plan tests passed. Self-reviewed TC16 through TC19 against lifecycle limits. | Implementation awaits verified isolation |
| 2026-12-28 | PLAN01 | Codex | blocked | Scope decision remains pending | Confirm original scope and reviewer |
| 2026-12-29 | PLAN01 | Codex | blocked | Original scope decision still pending | Resume after DOC03 |
| 2026-12-29 | DOC03 | Codex | active | Quick win under PLAN01: Alan wants a short README with linked detail | Check links and diagrams locally at $0 extra |
| 2026-12-29 | DOC03 | Codex | done | 19 focused tests passed. Checked local links and anchors in README, guide and Inspector notes. | Check public rendering after integration |
| 2026-12-29 | PLAN01 | Codex | blocked | Original scope decision still pending | Confirm scope and independent reviewer |
| 2027-01-01 | PLAN01 | Codex | blocked | Original scope and reviewer still pending | Return after design comparison |
| 2027-01-01 | DOC04 | Codex | active | Quick win under PLAN01: record shared discovery and approvals without enabling features | Check links, design coverage and plan rules locally at $0 extra |
| 2027-01-01 | DOC04 | Codex | done | Self-checked manifest, hook dispatch, contract and links. 15 workflow tests passed. | TC20 through TC26 remain future work |
| 2027-01-01 | PLAN01 | Codex | blocked | Scope and reviewer still await owner decision | Confirm original release scope and reviewer |
| 2027-01-01 | PLAN01 | Codex | blocked | Original scope and reviewer still pending | Return after DOC05 |
| 2027-01-01 | DOC05 | Codex | active | Quick win under PLAN01: clarify automatic admission and check host reset. Include spelling and table edits. | Verify policy tests, settings and docs at $0 extra |
| 2027-01-01 | DOC05 | Codex | progress | Owner corrected host to VS Code. Workspace MCP configured, logs empty. | Verify repository instructions and limits offline |
| 2027-01-01 | DOC05 | Codex | failed | Commit hook rejected renamed task on archive. Preserved original ID and title with host correction alongside. | Recheck staged history |
| 2027-01-01 | DOC05 | Codex | done | 25 plan and cost checks passed. Self-checked links and settings. No live Copilot or billing verification. | Verify active chat references before paid work |
| 2027-01-01 | PLAN01 | Codex | blocked | Original scope and reviewer pending | Confirm with Alan |
| 2027-01-01 | PLAN01 | Codex | blocked | Owner prioritizes VS Code safeguards and consolidation | Resume original scope after S09 |
| 2027-01-01 | S01 | Codex | active | Owner requested numbered scope and evidence | Record the host, agent, model and session distinctions and the inventory retention rule. |
| 2027-01-01 | S02 | Codex | open | Owner requested numbered scope and evidence | Verify local VS Code registration, repository instructions and cost tests without paid calls. |
| 2027-01-01 | S03 | Codex | open | Owner requested numbered scope and evidence | Verify the active VS Code profile loads the instructions and UACP tools after restart. Record host evidence. |
| 2027-01-01 | S04 | Codex | open | Owner requested numbered scope and evidence | Verify the provider blocks extra spending and automatic paid review. Record evidence without secrets. |
| 2027-01-01 | S05 | Codex | open | Owner requested numbered scope and evidence | Compare the safeguards branch with current GitHub main. Inventory changed files and outstanding review findings. |
| 2027-01-01 | S06 | Codex | open | Owner requested numbered scope and evidence | Obtain independent review of the exact proposed revision, including source pin, documentation and rollback. |
| 2027-01-01 | S07 | Codex | open | Owner requested numbered scope and evidence | Run authorized ordinary CI on the reviewed revision and record the SHA and results. |
| 2027-01-01 | S08 | Codex | open | Owner requested numbered scope and evidence | Merge the verified revision into main within owner approval. Record merge SHA and check results. |
| 2027-01-01 | S09 | Codex | open | Owner requested numbered scope and evidence | Sync the primary checkout to main and verify a clean tree, matching GitHub SHA and working connections. |
| 2027-01-01 | S01 | Codex | open | Integration contract updated for session and inventory semantics | Verify links and scope |
| 2027-01-01 | S02 | Codex | open | Checking local registration and stop rules | Run offline tests |
| 2027-01-01 | S02 | Codex | active | Local checks selected without external provider calls | Check configuration and test rules |
| 2027-01-01 | S01 | Codex | done | Self-checked Umbilical definitions and retention rules, TC30 and TC31 remain future work | Review at implementation |
| 2027-01-01 | S02 | Codex | done | Workspace interpreter exists and targets UACP. Copilot instructions present. 25 local plan and cost tests passed. | Verify live host separately |
| 2027-01-01 | S05 | Codex | done | Fetched main ba01577, ancestor of 0f8b1e9. No PR or review threads for this branch. 36 files including 2 source and 4 tests. | Recheck diff at S06 |
| 2027-01-01 | S04 | Codex | blocked | No verified provider billing cutoff or automatic review settings | Verify without a billed request |
| 2027-01-01 | S03 | Codex | blocked | No fresh session evidence. Workspace registration alone is insufficient | Check new chat references and MCP status without paid actions |
| 2027-01-01 | S03 | Codex | blocked | Primary registry startup logged at 20:15 local. Later process check found Black only in project venv. Copilot user entry points to separate older source, registry and state without system_version. | Confirm active entry and startup hash in VS Code before any migration. Verify instruction references separately. |
| 2027-01-01 | S03 | Codex | progress | Owner narrowed scope to VS Code setup. Both workspace prompts unsupported. Perplexity SDK and key present, Firecrawl external only. | Preserve existing edits, reconcile registration and verify stdio handshake |
| 2027-01-01 | S03 | Codex | progress | Workspace UACP only. Direct stdio verified 0.2.0b1, 26 tools, server digest, healthy databases, registry and cost instructions. | Verify active Copilot session separately |
| 2027-01-01 | S03 | Codex | blocked | VS Code Output 20:36 reports session runtime must exist before MCP starts. No paid message sent. | Verify inside an included Copilot session before closing S03 |
| 2027-01-01 | S03 | Codex | blocked | Removed only the obsolete Copilot UACP registration. Five unrelated entries preserved. Primary project routes retained. No live server process yet. | Verify tools and rules in an included VS Code session |
| 2027-01-01 | S03 | Codex | done | Alan supplied VS Code report at 21:11. Primary server log at 21:10:34. 0.2.0b1, 26 tools, healthy, default rules returned. Authority unchecked. | Billing enforcement stays in S04 |
| 2027-01-01 | S04 | Codex | active | Owner requires free or subscription-included use only across all tools | Align instructions and check provider evidence |
| 2027-01-01 | FC01 | Codex | blocked | No FIRECRAWL_API_KEY in user, machine or process environment. External OAuth separate. | Verify credentials and provider cap |
| 2027-01-01 | FC02 | Codex | open | Owner prioritizes direct UACP integration | Wait for FC01 |
| 2027-01-01 | FC03 | Codex | open | Requires successful end-to-end evidence | Wait for FC02 |
| 2027-01-01 | S04 | Codex | progress | 25 local plan and cost tests passed. Shared and Copilot instructions require verified coverage before resuming. FC01-FC03 prioritized. | Preserve the two unrelated VS Code edits |
| 2027-01-01 | S04 | Codex | blocked | No provider-side evidence of a hard billing cutoff or automatic review settings. Local policy checks cannot establish either. | Next operator verifies both with redacted evidence before closing S04 |
| 2027-01-01 | ENV01 | Codex | open | Shell Python 3.10 differs from project 3.13.5 at 929ee12 | Confirm review handoff |
| 2027-01-01 | ENV02 | Codex | open | Perplexity imports in the project environment | After ENV01 |
| 2027-01-01 | ENV03 | Codex | open | Owner requires shared paths and tools across hosts | After ENV02 |
| 2027-01-01 | ENV04 | Codex | open | Workflow uses unqualified Python commands | After ENV03 |
| 2027-01-01 | ENV05 | Codex | open | MCP and terminal choose runtimes independently | After ENV04 |
| 2027-01-01 | ENV06 | Codex | open | Wrong interpreter prompted a user install attempt | After ENV05 |
| 2027-01-01 | ENV07 | Codex | open | Host parity requires individual evidence | After ENV06 |
| 2027-01-01 | ENV08 | Codex | open | Owner promoted cross-project checks from local backlog | Verify two isolated projects |
| 2027-01-01 | ENV01 | Codex | active | Owner selected ENV01–08 on 929ee12. No additional spend or reviews. | Verify interpreter and inputs before launch |
| 2027-01-01 | ENV01 | Codex | done | pyproject paths anchored to its parent. 3.13.5 and editable src verified. Base executable warning only inside sandbox. | Keep hosted matrix separate |
| 2027-01-01 | ENV02 | Codex | done | Launcher check verified direct versions and origins. Eight existing requirements plus packaging. | Run before dispatch |
| 2027-01-01 | ENV03 | Codex | blocked | CLI and disposable stdio passed. Primary ignored .mcp.json prepared and backed up. Other host routes unproven. | Reconcile with ENV07 after restart |
| 2027-01-01 | ENV04 | Codex | done | Updated local commands, setup, workflow, shared rules and handoff. Historical and runner examples scoped separately. | See ENVIRONMENT.md |
| 2027-01-01 | ENV05 | Codex | done | Installed matching project Git hook. Launcher and local pytest guard enforce preflight. Shared guidance covers bypasses. | Confirm client uptake in ENV07 |
| 2027-01-01 | ENV06 | Codex | failed | Sandbox blocked asyncio socket pair. First unrestricted probe passed but left a log open. Earlier pytest scratch triggered access warning. | Close logging and isolate scratch |
| 2027-01-01 | ENV06 | Codex | done | 54 focused checks passed with isolated scratch including refusal cases, plan, cost, paths and mocked Perplexity. First probe residue removed. | No full suite or native acceptance |
| 2027-01-01 | ENV08 | Codex | done | Live disposable stdio verified two synthetic registrations, missing ID and cross-root refusal. External verification limited to declared files. | Keep SQLite migration separate |
| 2027-01-01 | ENV07 | Codex | blocked | CLI and probe 0.2.0b1, 3.13.5, 27 tools. No live Codex UACP connection here. VS Code restart deferred by owner. | Verify actual clients after restart then revisit S04 |
