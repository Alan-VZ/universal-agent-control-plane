# UACP Component Lifecycle Design

<a href="../README.md"><img align="right" src="uacp-logo.png" width="64" alt="UACP home"></a>

## Submission and revocation safeguards

A source directory containing its quarantine destination is rejected before
copying. Revocation retires every active activation for the candidate, including
duplicates left in historical databases.

## Purpose

This document defines UACP's internal candidate, approval, publication,
execution, revocation, and recovery behavior. Consumer-facing requirements are
defined in [UACP_UMBILICAL.md](UACP_UMBILICAL.md); scanner evidence is defined in
[../skillspector_Install.md](../skillspector_Install.md).

## Status

| Area | Status |
| --- | --- |
| Candidate inventory | Copying and hashing for inspection implemented; no protected storage boundary |
| Validation and report | Submitted evidence is Unverified; effective status Incomplete; no approval eligibility |
| Immutable version storage | Protected publication not implemented; generated publication disabled |
| Approval records | Historical records inspectable; all new generated approval disabled |
| Exact-version execution | Unconditionally disabled, including historical active versions |
| Worker-process isolation | Restricted Windows launch not implemented; direct worker entry point refuses without reading input or importing runners |
| External host synchronization | Planned |
| Revocation and rollback | Record-only revocation exists; transactional scope, worker termination and rollback remain planned |
| Broader component support | Unsupported until lifecycle conformance passes |

This is a **containment correction**, not completion of the lifecycle milestone.
CLI, MCP and REST activation/execution operations refuse unconditionally; CLI
approval also refuses. Matching submitted/expected credentials, environment
flags and injected restriction callbacks cannot enable them. Lifecycle CLI
failures exit nonzero. Existing runner and hook behavior is unchanged; it is not
converted into lifecycle enforcement by this slice.

Existing candidate, approval, activation and stored report records are preserved
for inspection, not accepted as authorization. Report reads reclassify even
historical passing claims as Unverified/Incomplete while exposing the original
claim as `submittedStatus` and retaining submitted evidence. New evidence
submissions append to a separate `validation_submissions` table without
overwriting historical `validation_reports` or advancing candidate state. Report
reads show the latest submission, falling back to the historical report claim.
Unknown previous-version comparisons,
effects and irreversible effects are `null`; rollback is explicitly not
implemented. Inspecting old records does not repair their provenance or state.

No administrative service, Windows restrictions or recovery mechanism is
provisioned here. This correction prevents new worker launches; it
does not cancel a worker already launched by older code or reverse its effects.
The reported Windows long-temporary-path worker failure remains unresolved;
refusal tests use default pytest temporary paths without a short-path workaround
and do not establish restricted launch support at those paths.

### Step 2 development, not deployment acceptance

The [native authority deployment plan](UACP_AUTHORITY_DEPLOYMENT.md) describes the
new strict schemas, service-internal `authority.sqlite3` records, bounded native
IPC, Windows client-token checks, exact-inventory/evidence bindings and
read-only preflight. This store is separate from the earlier inspection database.
No accounts, services, ACLs or firewall settings have been provisioned.

A separate Validator identity supplies local inventory/Python syntax evidence
without importing candidate code. Missing scanner, behavioral and runtime checks
remain incomplete. The recorded environment is declared, not observed/verified.
Authenticated rejection/change requests bind a five-minute exact-report
challenge; they do not grant capabilities or activate anything. Positive approval,
publication and execution remain disabled even through the new service.

Fixture tests cover role decisions and bindings, not real Windows deployment
acceptance. Native account/ACL/pipe acceptance and interrupted-job recovery remain
pending. The sections below define future lifecycle requirements, not implemented
guarantees.

## Supported Scope

The first milestone supports one executable skill runner type. It must demonstrate:

```text
submission -> quarantine -> freeze -> validation -> review -> approval ->
hash verification -> publication -> exact-version execution -> revocation
```

Hooks, arbitrary scripts, plugins, tool configurations, instruction sets, and
additional runner types remain unsupported until separate lifecycle tests exist.
The shared records and interfaces should be designed so they can later represent
other component types without assuming that support exists.

## Lifecycle States

Component state and validation state are separate:

| Validation | Component state |
| --- | --- |
| Passed, Failed, Incomplete, Not run, Not applicable | Draft, Quarantined, AwaitingReview, Approved, Active, Rejected, Revoked, Superseded |

Approval does not imply that publication succeeded. Publication does not imply
that an external host synchronized successfully.

## Quarantine

Candidates must remain outside:

- `registry/skills`;
- host skill directories;
- hook directories;
- MCP configuration;
- live runner allow-lists.

A candidate is frozen before validation. Concurrent edits invalidate the candidate
review and require a new report and approval.

The quarantine inventory must include all relevant files:

- component instructions;
- runner source;
- scripts and resources;
- dependency declarations and lockfiles;
- hooks;
- MCP or plugin configuration;
- policy files that affect execution.

## Immutable Storage

Every published component has an immutable version directory or equivalent
content-addressed storage. UACP maintains one authoritative active-version record
for each component identity.

Publication succeeds only after:

1. the complete immutable inventory is present;
2. the content hash matches the approved inventory;
3. the active-version record references that immutable inventory;
4. UACP's validation and audit records are durable.

Publication is not claimed to be atomic across external host filesystems or
directories. UACP may report external synchronization independently:

`Pending`, `Confirmed`, or `Failed`.

External filesystem consumers must document their weaker guarantee and must not
assume UACP-mediated exact-version execution if they bypass UACP.

## Approval Binding

An approval record must bind:

- exact content digest;
- complete inventory or content manifest;
- resolved dependency environment identity;
- filesystem, command, network, credential, and destination permissions;
- scanner, test, and policy versions;
- reviewer identity and trusted authorization path;
- decision, timestamp, exceptions, and expiration;
- lifecycle and revocation status.

An unchanged runner with expanded permissions requires a new approval. Changed
runner, instruction, dependency, or policy content does not inherit approval from
its name or from an earlier version.

Approval and policy changes require a trusted administrative path unavailable to
generators and execution workers. Ordinary state writes must not be able to create
an approval-shaped record or impersonate a reviewer.

### Pilot Review Privileges

These privileges require a future protected service; no current CLI command
implements this authority. Generated approval remains disabled.

- Submission: generated components and ordinary model clients may submit a candidate.
- Review: reviewers may inspect evidence and request changes.
- Approval: a dedicated UACP approval service and its protected CLI executable are
  the only pilot approval path. MCP and HTTP clients may not approve or activate.
- Activation: UACP's publication service may publish only an approved inventory.

The approval identity is distinct from the model-client, generator, worker, and
ordinary UACP identities. The approval executable and protected approval records
receive OS ACLs that deny ordinary model users and worker accounts. A model client
with host shell access must not inherit permission to launch the approval operation
or write approval state. A failed impersonation or ACL check produces a stable
authorization refusal.

This is a dedicated administrative capability, not unrestricted machine
administrator authority. The exact approval identity receives only the permissions
needed to read candidates and evidence, make approval decisions, and audit them.

Digital signatures are separate from reviewer authorization. They become necessary
for verification across machines or administrative boundaries.

## Environment Verification

The pilot supports one prepared Python environment.

Record:

- interpreter implementation and version;
- platform and architecture;
- dependency lockfile digest;
- resolved package versions;
- installation artifact hashes where available;
- editable or mutable package indicators;
- native library inventory where available;
- external executable dependencies when UACP controls or invokes them.

Distinguish:

- intended locked environment;
- observed installed environment;
- content identity of available executables.

Unexplained differences block activation. A package list is evidence, not complete
reproducibility. UACP must not claim coverage for:

- untracked editable packages;
- mutable native libraries outside the inventory;
- external executables not pinned or verified;
- mutable configuration outside the approved files;
- package-index metadata that the environment cannot reproduce.

Component-driven package installation is prohibited in the first milestone.
Environment changes invalidate affected approvals.

The pilot environment record and verification format are:

```text
environmentIdentity =
  interpreter name/version +
  platform/architecture +
  lockfile SHA-256 +
  resolved package manifest +
  available artifact SHA-256 values
```

The lockfile is a declared set of intended dependencies. The observed environment
record is the verified installed state. Activation requires an exact match for
the recorded Python, platform, package names and resolved versions. Missing,
editable, or unexplained installed artifacts block activation.

## Worker Isolation

The first runner milestone executes in a dedicated worker process. A worker-process
boundary is a lifecycle boundary, not a complete security boundary.

Workers use a versioned, size-bounded JSON protocol for:

- requests;
- progress;
- cancellation;
- results;
- fatal or diagnostic errors.

The pilot protocol is versioned newline-delimited JSON over the worker process
stdio, with one JSON object per line. The implementing transport may expose MCP
or HTTP envelopes, but it must translate to the same worker record and exact
approved version. Worker request and result frames are capped at 1 MiB; diagnostic
frames are capped at 64 KiB.

The pilot deadlines are:

- 30 seconds from worker start to readiness;
- 300 seconds per execution;
- 5 seconds for cooperative cancellation after revocation.

Worker reuse is disabled in the pilot. Reuse is a later performance option, not
a requirement for lifecycle correctness. These choices must be enforced at the
same service layer used by CLI and MCP execution.

Diagnostic logs must remain separate from approval and audit records.

The pilot must define:

- startup deadline;
- execution deadline;
- cancellation deadline;
- maximum request, response, and log sizes;
- worker startup cost;
- whether worker reuse is enabled after the pilot.

Startup cost must be measured before worker reuse is introduced.

### Actual Resource Restrictions

The supported pilot platform is Windows 10/11 or Windows Server 2022. The pilot
worker uses all of the following:

- a dedicated low-privilege Windows identity;
- a sanitized environment with no inherited credentials or secrets;
- restricted filesystem ACLs covering UACP data and the worker executable;
- outbound network denied by a host firewall rule scoped to the worker identity;
- process spawning denied through policy and a restricted token;
- IPC and host-service access denied except for the versioned UACP worker protocol.

These are the selected enforcement mechanisms for the pilot. Calling the worker
process a sandbox is valid only while each mechanism is installed and tested. The
implementation must refuse generated-runner execution if any required OS restriction
cannot be established or cannot be verified.

At minimum, negative tests must prove that the worker is denied a credential
environment variable, outbound network access, shell launch, arbitrary filesystem
read/write, and approval-record access. A successful denial is an acceptance
result; an untested or unenforced capability remains unsupported.

## Pre-Import Enforcement

Approval and digest verification occur before Python module import or reload.
Python module top-level code may execute during import, so post-load checks are too
late.

The approval inventory must include runner source, instructions, resources,
dependency declarations, hooks, MCP configuration, and policy files that affect
execution. A hash of `SKILL.md` alone is insufficient.

## Existing Execution-Path Transition

When lifecycle enforcement is enabled, no existing runner, hook handler, API
route, MCP route, or orchestrated target is silently legacy-bypassable.

Each existing built-in runner and hook handler must be placed into one of these
states through a trusted bootstrap operation:

- **Approved** or **Active**: a trusted administrator has approved the exact
  inventory, environment, and capability policy, and UACP has recorded an
  activation reference.
  `BootstrappedApproved` is an approval-origin classification that does not add
  a lifecycle state.
- **Unsupported**: the component is recognized but not eligible for execution
  until it passes lifecycle validation.

The compatibility state is explicit, records the same digest and policy inputs,
and remains unavailable to ordinary model clients. It must not be a stored
permission that generated components or ordinary state writes can modify.

API, MCP, hook, and orchestration entry paths must resolve the same lifecycle
state and active version before dispatch. The pilot acceptance suite must enter
the same component through each supported route and prove that changed,
revoked, unauthorized, or unapproved code is refused consistently.

## Runtime Authorization

Every dispatch must verify:

- caller and task authorization;
- requested operation and resource;
- exact approved version;
- current lifecycle state;
- revoked or superseded status;
- expiration;
- policy and environment identity.

Runtime capabilities are action and resource specific:

- read these directories;
- create files here;
- delete only beneath this disposable path;
- contact these destinations;
- invoke this fixed command with approved arguments.

Undeclared operations default to denied. A capability declaration inside generated
Python is advisory; UACP or its execution environment must enforce it externally.

## Revocation

Cancellation follows:

1. reject new work;
2. request cooperative cancellation;
3. wait until the cancellation deadline;
4. terminate the worker;
5. confirm or report termination status.

Revocation prevents further authorization and worker reuse. Termination does not
undo committed filesystem or network effects and does not guarantee cancellation
of a request already accepted by another service.

Workers must resolve one exact approved version for the complete dispatch. Updating
a component while a request is in flight must not mix old and new files.

## Remote and Irreversible Effects

Operations must classify outcomes as:

- cancellable;
- compensatable;
- irreversible;
- unknown.

Reports must distinguish attempted effects from confirmed effects. Revocation
blocks further work but cannot promise rollback of external state.

## Interrupted Publication and Recovery

The lifecycle must define:

- interrupted scan;
- interrupted approval;
- concurrent edit;
- interrupted publication;
- restart and replay;
- failed external synchronization;
- supersession and rollback.

An interrupted scan remains quarantined. An interrupted approval remains
unapproved. Concurrent edits invalidate in-progress review. Failed publication
does not expose a partial active version. Restart restores state from protected
records.

Rollback restores an earlier component version only if UACP's active record and
immutable inventory remain valid. It does not reverse deleted files, published
content, sent messages, merged changes, or other external effects.

## Audit and Protected Records

Protected records include:

- content and environment identities;
- candidate and approval evidence;
- reviewer decision;
- scanner and test policy versions;
- lifecycle transitions;
- publication status;
- execution identity;
- revocation and rollback events.

These records must be separate from ordinary agent state. Ordinary model state
writes, model tools, and generated workers must not create or modify approval
authority.

## Approval and Activation Records

Approval and activation are separate lifecycle operations:

- an approval record binds the trusted reviewer, exact content, environment,
  permissions, policy version, and decision;
- an activation event binds a successful approval to an immutable version and
  records publication and external synchronization outcomes.

A failed activation leaves the approval decision unchanged and creates a failed
activation record. Re-approval is required only if content, environment, or
permissions changed, or if policy explicitly requires a fresh decision.

## Conformance Milestone

Two independent clients, such as a CLI client and MCP test client, must demonstrate:

- candidate submission;
- validation and standard report generation;
- trusted review;
- exact-version activation;
- exact-version execution;
- refusal of changed runner content;
- refusal of changed environment identity;
- refusal of expanded permissions;
- refusal of revoked content;
- refused unauthorized callers;
- interrupted publication recovery;
- concurrent update isolation;
- rollback and revocation outcomes.

## Affected Files

The implementation impact is broad, but this checklist is not a claim that every
file must change immediately. Each implementation item should record an owner,
status, and verification evidence.

| Existing file | Lifecycle responsibility |
| --- | --- |
| `src/universal_agent_control_plane/registry.py` | Separate candidates from active versions and resolve approved references only. |
| `src/universal_agent_control_plane/execution.py` | Verify approval before imports and reloads and enforce exact-version execution. |
| `src/universal_agent_control_plane/global_install.py` | Publish approved versions and support synchronization, revocation, and rollback. |
| `src/universal_agent_control_plane/storage.py` | Store protected lifecycle, evidence, approval, and audit records separately from ordinary state. |
| `src/universal_agent_control_plane/cli.py` | Expose submission, review, activation, revocation, and recovery operations. |
| `src/universal_agent_control_plane/server.py` | Expose MCP operations and keep approval authority separate from model-callable submission. |
| `src/universal_agent_control_plane/api.py` | Apply lifecycle checks to HTTP routes and require administrative authorization. |
| `src/universal_agent_control_plane/hooks.py` | Apply approval and capability checks to handlers that have no `SKILL.md`. |
| `src/universal_agent_control_plane/orchestration.py` | Preserve caller and authorization context and prevent routing bypasses. |
| `src/universal_agent_control_plane/tool_gateway.py` | Check runtime capabilities and record component and policy versions. |
| `src/universal_agent_control_plane/tool_mcp.py` | Share lifecycle enforcement across MCP transports. |
| `src/universal_agent_control_plane/tool_client.py` | Preserve policy context and activation status for external connections. |
| `registry/manifest.yaml` | Reference approved versions without treating declarations as approval. |
| `pyproject.toml` | Declare optional lifecycle integrations without widening the current Python support incorrectly. |
| `.gitignore` | Exclude private candidates, reports, approval databases, and temporary test artifacts. |

Proposed modules and names are responsibilities, not a requirement to preserve
these exact filenames:

- `component_models.py` for shared schemas;
- `component_policy.py` for review, authorization, expiry, and revocation;
- `component_lifecycle.py` for quarantine, immutable storage, publication, and rollback;
- `scanner_adapters/` for normalized evidence with original reports retained;
- `approval_service.py` for trusted decisions bound to content and permissions;
- `review_report.py` and a report template for standard review output;
- an isolated validation worker for disposable behavioral tests.

## Acceptance Coverage

Existing tests for registry, execution, installation, hooks, storage, audit, API,
orchestration, MCP schemas, and the tool gateway need affected-path coverage.
Add dedicated lifecycle, scanner-adapter, approval-service, and report-schema tests.

Required negative and recovery cases include:

- changed instructions, runner code, dependency declarations, environment identity,
  or permissions invalidate approval;
- rejected code is refused before import-time side effects;
- API, MCP, hook, and routed execution cannot bypass lifecycle decisions;
- a generator cannot modify policy or grant itself approval;
- malformed, incomplete, or failed validation cannot become passing evidence;
- concurrent edits and interrupted publication do not expose unapproved content;
- an update during a request cannot mix old and new files;
- unauthorized callers receive a stable refusal;
- revocation prevents further dispatch and worker reuse;
- rollback preserves exact version identity;
- unit tests do not require external network scanners.

Update `.github/workflows/ci.yml` to exercise supported-platform lifecycle
contracts. Scanner availability should be a separate integration check, not a
network dependency for ordinary unit tests.

## Documentation and Diagram Impact

Directly affected documentation must be updated in the same implementation
change:

- `README.md` for commands, capabilities, setup, and current limits;
- `SECURITY.md` for trust boundaries and bypass limitations;
- `CONTRIBUTING.md` for candidate submission and update process;
- `docs/universal-agent-control-plane.html` and `.svg` for lifecycle boundaries;
- `docs/tool-gateway.md` for runtime capability enforcement;
- `docs/external-mcp-servers.md` for scanner and external connection behavior;
- `registry/instructions/global.md` for controlled submission guidance;
- `CHANGELOG.md` for implemented milestones only.

This lifecycle design is authoritative for internal behavior. The Umbilical
document is authoritative for consumer semantics, and the scanner guide is
authoritative for scanner setup and evidence interpretation.

## Development branch safeguards

Submit a stable local directory. Staging rejects symlinks, Windows reparse points and special files. A failed copy, digest or database insert triggers cleanup of the newly created candidate directory. Check the server error log for its ID, path and cleanup result. Preserve retained paths for ownership review. Do not submit concurrently modified trees.
