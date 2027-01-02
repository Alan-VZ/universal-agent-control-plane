# UACP enhancement backlog

[Return to the development plan](DEVELOPMENT_PLAN.md). Alan confirmed this
list normally waits for release except for [quick wins](WORKFLOW.md#quick-wins). Keep new ideas here.
Existing zero-overage and safety rules apply immediately, regardless of order.

Keep only unstarted ideas here. Follow the [promotion rule](WORKFLOW.md).
See [completed work](COMPLETED.md) for historical results.

## Proposed additions in dependency order

These are proposals for review. Each item needs an owner, acceptance evidence
and a development-plan ID before implementation. Do not duplicate related work.

- [ ] **G01** Verify personal spending controls. Record redacted evidence of a $0 overage block for credits and compute.
- [ ] **G02** Inspect personal and repository review triggers. Confirm independent review can be requested without repeated automatic reviews.
- [ ] **G03** Confirm session controls in the installed Copilot client. Test stopping locally or record unavailable controls.
- [ ] **G04** Verify the zero-overage safeguards are merged, installed and returned on reconnect. Candidate 0834823 passed locally. Check provider controls separately.
- [ ] **G05** Use an actual LM Studio local model through Playpen. Demonstrate discovery, tool selection, a state read after restart and no hosted fallback. Adapter-only evidence is partial.
- [ ] **G06** Test authorized read-only GitHub credit reporting. Reconcile the period, totals, permissions and reporting lag against the account page.
- [ ] **G07** Persist redacted usage snapshots in SQLite. Test duplicate imports, stale records and missing data. Extend TC07.
- [ ] **G08** Display remaining included capacity and data age alongside TC01 and task 18. Unknown must never display as free.
- [ ] **G09** Complete existing tasks 05–10 and 19 for ownership, sessions and shared tasks. Reuse their identifiers and tests.
- [ ] **G10** Combine G07 and G09. Atomically reserve and reconcile allowances across providers. Reject unknown paid exposure and test concurrent reservations.
- [ ] **G11** Extend TC11 and TC12 with approved handoffs to a local agent. Preserve history, prevent double execution and respect revocation.
- [ ] **G12** After G06, evaluate the GitHub Developer Program. Document eligibility and the owner's decision. Registration needs explicit approval.

## Original enhancement list

Imported from the review folder's UACP-TODO.md. Original SHA-256
`76507577e075b8043146d445df0cd148747ee17aa822d7ef348c08776b85281d`.
Original IDs and acceptance examples are retained. Status notes below are
historical, including tool counts and Windows results. Use the development
plan for current work. Add new enhancement IDs at the end.

## Glama and workstation follow-up

- [ ] **GL02** Bundle a small demonstration registry with public sample profiles and safe examples.
- [ ] **GL03** Verify packaged registry availability in CI by installing the wheel outside the checkout and validating the registry.
- [ ] **GL04** Test a clean second-laptop installation, VS Code discovery, restart, recovery and uninstall without relying on developer paths.
- [ ] **GL05** Add a disposable demonstration mode with isolated sample state and cleanup, without credentials or access to real agent history.
- [ ] **GL06** Design authenticated multi-computer operation with encrypted transport, per-agent authorization, revocation and audit records. Keep loopback defaults.

**Historical status at import.** Deployment requires separate review and authorization. Partial items remain unchecked.

## Local release readiness

- [ ] **B02** Apply consistent Host and Origin validation across REST and documentation routes. All 27 method/path combinations reached inert handlers with unexpected headers.
- [ ] **B03** Verify packaged installation, VS Code stdio behavior and recovery on Windows 11. Complete native acceptance before review-branch promotion. PR #17 reached 47/50 with N02-read failed and two blocked.

## MCP discovery progress through `e7c2ef6`

Branch `feature/mcp-discovery` includes `f2fb10e`, `24dd20a`, `f219065` and `e7c2ef6`. Historical review file MCP-DISCOVERY-REVIEW.md. Next, review the combined changes and coordinate the source pin, CI and native validation before release.

| Item | Completed locally | Still open |
| --- | --- | --- |
| 01 | Isolated MCP client confirmed 25 tools, two resources, two templates and one prompt | Verify the installed VS Code server and compare against the final release |
| 04 | Schema and documentation tests cover 25 examples, 41 parameter descriptions and four behavior hints per tool | Reviewed schema snapshot, GitHub CI and fresh Glama inspection |
| 07 | `registry_list_profiles` supports name filtering and pagination | `registry_status` and catalog freshness |
| 11 | `system_version`, `system_health` and `system_capabilities` report local checks, server fingerprint and disabled operations | Exact build revision, installation details, catalog freshness and Authority connectivity |
| 12 | `skill_describe` reports optional schemas, examples, effects, runner registration and profile membership | Compatibility, version and approval metadata |
| 16 | `state_list` pages through SQLite key metadata within one namespace, including keys with null values | Audited deletion, expiration and quotas |

Items 05–10 cover the SQLite who's who. Active-session tracking and the traffic controller remain planned.

## Quick wins · documentation and discovery

- [ ] **01** Record the actual MCP inventory. Compare the installed VS Code server, GitHub main, release candidate and [Glama listing](https://glama.ai/mcp/servers/Alan-VZ/universal-agent-control-plane). Capture revision, tools, resources, resource templates and prompts separately. Record unavailable and disabled capabilities.
- [ ] **04** Add ordinary CI checks. Compare the advertised MCP schema with a reviewed snapshot. Check parameter descriptions, behavior hints, output contracts and documentation drift. After release, request a fresh Glama inspection and compare results.

## Small to medium · SQLite profile catalog and active roster

- [ ] **05** Define the identifiers. Give each profile a stable, unique `profile_id` that survives renames and catalog rebuilds. Give each agent installation an `agent_id` and each active use of a profile a new `session_id`. Keep host, display name and verified identity separate. Never reuse a display name as proof of identity.
- [ ] **06** Build a local SQLite profile catalog. Index validated Git definitions with profile ID, name, description, revision, enabled status and validation status. Start with one-way import, migrations, uniqueness checks and transactional rebuilds. Keep runtime history intact when rebuilding. Keep Authority records separate.
- [ ] **07** Add read-only profile discovery. Expose `registry_list_profiles` with no required arguments, bounded results and filters. Return names usable by `registry_resolve`. Add `registry_status` for source revision, freshness and validation errors. List available profiles even when nobody is using them.
- [ ] **08** Track active sessions. Register session start, last heartbeat, clean end and expiry. Associate each session with a profile, agent and host. Record a bounded task summary, task ID, status and last activity time. Only the owning session or authorized coordinator may update it. Mark unsupported hosts as untracked. Never infer active use from a profile lookup.
- [ ] **09** Show who's who and the tally. Add a read-only roster with per-profile counts and authorized drill-down. Group by stable IDs. Show distinct active profiles, distinct agents and live sessions separately. Derive counts from live rows in one SQLite read transaction. Do not maintain a counter that can drift after a crash.
- [ ] **10** Verify the roster. Test shared profiles, duplicate heartbeats, clean stops, crashed clients, reconnects, profile renames, concurrent writes and access restrictions. Confirm an expired session leaves the live tally while its permitted history remains available.

### First roster acceptance example

Illustrative data only. Two agents use the same profile concurrently.

| Profile ID | Profile | Agent ID | Host | Session ID | Current task | Status |
| --- | --- | --- | --- | --- | --- | --- |
| P01 | Development | A01 | Copilot | S01 | Implement catalog | Working |
| P01 | Development | A02 | Codex | S02 | Review migration | Reviewing |
| P02 | Documentation | A01 | Copilot | S03 | Update examples | Waiting |

Expected tally **2 active profiles, 2 agents, 3 live sessions**. P01 has two sessions. If S01 expires, P01 still has one session and both profiles remain active. If S02 then ends, P01 remains discoverable with zero live sessions.

Use a configurable heartbeat expiry. Show last contact and distinguish waiting from stale. Store only authorized task metadata. Keep raw prompts, credentials, private reasoning and unrelated file contents out of the roster. A local SQLite database covers clients connected to that installation.

## Medium · usability and maintenance

- [ ] **11** Expose system health, version and capabilities. Report running revision, installation, catalog freshness, state availability, Authority connectivity and disabled operations without leaking secrets.
- [ ] **12** Make skills discoverable. Provide per-skill input and output schemas, examples, compatibility, version and approval requirements. Reuse gateway contracts where available.
- [ ] **13** Extend catalog search. Index instructions, skills, prompts, hosts and dependencies. Add category and capability filters, result limits, ranking, dependency lookups and revision comparisons. Evaluate full-text search before semantic search.
- [ ] **14** Improve registry diagnostics. Return structured errors with component, location and suggested correction. Add incremental synchronization, rollback on invalid input, stale warnings and recovery tests.
- [ ] **15** Add housekeeping and audit views. Inventory task-owned artifacts, preview cleanup, search audit events and export redacted diagnostics. Respect retention settings and preserve failed evidence. Never sweep shared temp folders or follow links during cleanup.
- [ ] **16** Add shared-state management. Support scoped key listing, audited deletion, expiration and quotas. Distinguish absent keys from stored null values. Require explicit scope for destructive actions.

## Harder · coordination and recovery

- [ ] **17** Protect concurrent state updates. Add versions, conditional writes, conflict responses, bounded history, recovery and tested export/import. Preserve compatibility with existing callers.
- [ ] **18** Integrate the roster with Agent Playpen. Show live counts, agent details, assignments, freshness and evidence links. Verify two real host integrations. Clearly mark disconnected or untracked agents.
- [ ] **19** Add durable task coordination. Implement submission, exclusive claims, renewal, dependencies, cancellation, recovery, completion receipts and independent review. Prevent duplicate execution on retries.
- [ ] **20** Add authenticated agent communication. Implement scoped inboxes, acknowledgements, timeouts and human escalation. Distinguish delivery to an actual agent from routing a local skill result. For multiple machines, use an authenticated service boundary.

## Highest effort · controlled publication

- [ ] **21** Add governed registry changes. Support proposals, diffs, independent validation, scoped approvals, conflict checks, audit history and rollback. Keep direct registry mutation unavailable to untrusted agents.
- [ ] **22** Review controlled component activation separately. Require independent security review, native acceptance, revocation and rollback evidence before any enablement decision. Generated activation and execution remain disabled.

## Omniscient Traffic Controller · Alan's design direction

Use SQLite to answer who is active, what each session is doing, where work overlaps and what needs Alan's attention. Start with the roster in 05–10. Show what each host can actually report. Distinguish reported intent, verified activity and unknowns. Visibility grants no authority.

These 12 follow-ups are ordered from easiest to hardest within the controller work. Use the linked milestones below to schedule them alongside the original checklist.

### Visibility · after 08–11

- [ ] **TC01** Coverage. Show connected, stale, unsupported and untracked sources, last contact and missing information. Never count missing data as inactivity.
- [ ] **TC02** Project timeline. Show task events by agent, session, project, revision and time. Link outcomes to evidence.
- [ ] **TC03** Inactivity. Flag missed heartbeats and potentially abandoned work. Check ownership before reassignment.
- [ ] **TC04** Issue history. Search symptoms, confirmed causes, rejected hypotheses, resolutions, PRs and verification records.
- [ ] **TC05** Human attention. Provide an overnight briefing with completed work, failures, waits, conflicts and decisions requiring Alan.

### Coordination · alongside 15 and 17–19

- [ ] **TC06** Intent. Record proposed actions, planned duration, repository, worktree, resources and read/write scope before work starts.
- [ ] **TC07** Usage. Summarize workload, runtime, credits and cost where reported. Keep units separate and mark unavailable measurements.
- [ ] **TC08** Duplicate work. Surface matching active tasks and prior results for review before repeating work.
- [ ] **TC09** Resource reservations. Record owners, scope, expiry, renewal and release. Reconcile stale claims without deleting resources.
- [ ] **TC10** Conflicts. Distinguish shared reads, overlapping writes, isolated branches and exclusive runners. Explain conflicts and queue or offer alternatives. Mark advisory reservations clearly.

### Dispatch and governance · alongside 19–22

- [ ] **TC11** Capability-based assignment. Match tasks to available, compatible agents within authorized scope. Confirm acceptance and record outcomes.
- [ ] **TC12** Approval reconciliation. Verify independently issued receipts against actor, action, revision, target, expiry and use count. Prevent duplicate consumption and preserve host approval gates.

### Turn repeated work into shared tools

- [ ] **TC13** Record tool use and unmet needs in SQLite. For each distinct task, store a stable task ID, agent ID, normalized goal, tool used or missing, time and outcome. Exclude raw inputs and secrets.
- [ ] **TC14** At three or more distinct matching tasks across the project, open one shared tool request. Count distinct tasks, excluding retries and duplicate events. Reuse or extend an existing tool first.
- [ ] **TC15** Route the request through the development plan. Build, test and review the tool, publish it in the shared registry and verify discovery by all compatible agents. Preserve each agent's execution permissions. Link the published version and reuse outcomes to the request in SQLite.

#### Search before building

An explicit need starts discovery immediately. TC14 also detects needs agents miss.
Use one request per capability. Run TC16 through TC18 before TC15.

- [ ] **TC16** Search the approved UACP catalog first. If needed, use authorized web search tools to compare maintained alternatives. Keep queries generic, exclude private data and spend $0 extra. Build only if no suitable option exists.
- [ ] **TC17** Check source, license, dependencies and known vulnerabilities. Pin the candidate version and digest. Test in verified isolation with synthetic data, no secrets and restricted network and file access. Reject unexpected behavior or excessive privileges. Block adoption if isolation or evidence is missing.
- [ ] **TC18** Benchmark eligible versions on identical tasks in isolation. Rank correct results by cost per success, median runtime and peak memory. Record failures, measurements, sources, security evidence and selection reasons in SQLite. Never trade security for speed.
- [ ] **TC19** Under standing policy, automatically register the best passing version, use it on pending work and record the outcome. Verify discovery across hosts and rollback on failure. Recheck changed versions before use.

[Current lifecycle limits](UACP_COMPONENT_LIFECYCLE.md) apply. Generated execution remains disabled.

**Selection test.** Reject a faster candidate that fails isolation checks.
Reuse the passing alternative and confirm a second agent finds it without another web search.

**Acceptance example.** Agent 1 checks documentation links once. Agent 2 does it twice on separate tasks. The third task triggers one request. A retry creates none. After publication, both agents and a newly connected agent can discover the same approved link checker.

**First demonstration.** Two agents share one development profile. Show two live sessions and one active profile. Flag overlapping planned edits, then expire one heartbeat. The remaining session stays active, the abandoned work is flagged and the briefing identifies what needs attention.

### Shared discovery and decisions

[Design and decision table](UACP_UMBILICAL.md#shared-discovery-and-decisions).
Implement TC20 and TC21 before automated acquisition. Use TC22 and TC23
before routing. Keep TC16 through TC19 for evaluating and adopting new tools.

- [ ] **TC20** Extend 12 through 14 with registry/hooks and registry/tools. Verify manifest compatibility, invalid path rejection and identical session hook behavior without double execution.
- [ ] **TC21** Extend 01 and 05 through 10 with human registration and capability handshake. Compare two hosts against one approved catalog, recording unsupported or unavailable entries and version drift.
- [ ] **TC22** Extend TC11 and 20 with direct sharing, delegation and host-only status. Test provider disconnect, independent routes and safe retirement with active consumers.
- [ ] **TC23** Extend TC12, 19 and G10 with trusted grant checks and a pending queue. Test expiry, revocation, concurrent last use, cross-project denial, independent progress and exactly-once resume.
- [ ] **TC24** Extend TC18 with reviewed web search benchmarks. Verify that a fast but inaccurate provider loses and an unauthorized fallback receives no query.
- [ ] **TC25** Extend 16 and 17 with scoped SQLite content and tag search. Test limits, namespace access and optional pattern matching costs.
- [ ] **TC26** Extend 16 and 17 with audited soft deletion, restore and human review for bulk or permanent deletion. Test retention and recovery.

- [ ] **TC27** Verify automatic admission at three distinct needs, including single-agent repeats and concurrent requests. Require one selection, no replay, no extra prompt in scope and identical access for equally vetted agents.
- [ ] **TC28** Map each tool class to isolation, scanning and behavioral tests. Test missing coverage, quarantine, rejection by digest and rollback. Never expose unverified code or send private data to remote tests.
- [ ] **TC29** Test disconnect, reversible retirement and final purge separately. Block purge with live dependencies, retained evidence or missing owner approval.

- [ ] **TC30** Extend 05, 08 and TC21 to distinguish host, integration, verified caller, agent, session and model. Test two agents in one host and a model switch without a budget reset.
- [ ] **TC31** Extend TC22 and TC29 with persistent discovery at zero usage. Verify disconnect and reconnect without uninstalling or deleting anything. Keep obsolete versions searchable and unsafe ones disabled.

- [ ] **TC32** Extend 11 and S03 with a visible startup identifier for package, source revision and registry revision. Distinguish installed, configured and running copies. Test two registrations, including an older server without system_version. Keep user paths and secrets private.
- [ ] **TC33** Reconcile VS Code and Copilot registrations with owner approval. Protect both data stores, compare Firecrawl OAuth and input configuration, check Perplexity environment references and verify each connection without paid calls.

- [ ] **TC34** Extend G10 to account for verified Perplexity promotional API credit separately from purchased funds. Require a provider-enforced no-overage boundary, reserve worst-case usage and block expired, insufficient or unknown coverage. Test without paid requests.

## Working rules for this backlog

- Keep changes small and independently reviewable. Track the implementing PR and verification evidence beside each completed checkbox.
- Use ordinary non-privileged SQLite fixtures for catalog tests. Keep permission-changing integration tests on separately authorized disposable runners.
- Prefer extending an existing tool or resource when it already serves the same purpose. Keep the catalog, live activity and authorization decisions distinct.
