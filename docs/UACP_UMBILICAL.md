# UACP Umbilical - Integration Contract

<a href="../README.md"><img align="right" src="uacp-logo.png" width="64" alt="UACP home"></a>

## Purpose

This is the application-independent integration contract for projects that submit,
review, publish, or execute capabilities through UACP. It is not a Playpen-specific
API and does not require a particular UI or LLM provider.

Internal UACP implementation rules are defined in
[UACP_COMPONENT_LIFECYCLE.md](UACP_COMPONENT_LIFECYCLE.md). Scanner setup and interpretation
are defined in [../skillspector_Install.md](../skillspector_Install.md).

## Status

| Area | Status |
| --- | --- |
| Contract definition | Planned |
| MCP and HTTP lifecycle bindings | Candidate/evidence/status and record-only revoke bindings exist; activation and execution unconditionally refuse; no approval endpoint |
| Versioned schemas | Planned |
| Conformance suite | Planned |
| Independent CLI lifecycle commands | Inspection bindings exist; approval/publication/execution refuse with nonzero exit codes |
| Independent MCP lifecycle tools | Inspection bindings exist; activation/execution refuse; full lifecycle conformance not demonstrated |
| Playpen integration | Planned; Playpen is only one consumer |

The current slice is **containment only**, not a completed independent-consumer
lifecycle. Caller-submitted validation is Unverified with effective status
Incomplete and `approvalEligible: false`. The submitted claim and evidence remain
inspectable, but cannot authorize approval. Missing comparison/effect evidence is
unknown (`null`), not proof of no effects.

Generated approval, publication and execution remain disabled at the shared store
and direct worker entry point, regardless of environment flags, caller-selected
credentials or injected verifiers. Historical records remain inspectable;
`generatedLifecycle.enabled: false` in candidate status overrides any historical
Active/Approved labels for dispatch. MCP/REST activation and execution return
errors; CLI approval/publication/execution exit nonzero. Record-only revocation
does not cancel older running workers or undo their effects.

### Step 2 service-backed development bindings

The native authority development path uses explicit, separate service and
reviewer identities and strict version-1 schemas. MCP exposes
`authority_submit_candidate`, `authority_request_validation` and `authority_status`.
REST exposes `POST /authority/candidates`, `POST /authority/validate` and
`GET /authority/candidates/{candidate_id}`. These use the fixed submission pipe
and no consumer-owned approval database. Existing `lifecycle_*` bindings remain
the earlier, separate inspection/containment surface.

The installed `uacp-authority request submission` client supports the same
operations. A separate `uacp-review` client prepares exact-report challenges and
submits authenticated rejection/change requests. Reviewer decisions are not
activation eligibility; positive approval still refuses. These clients are
development code, not proof of completed transport conformance.

Windows identity is established from the named-pipe client token. For MCP/REST
proxies that is the server process account, not an independent HTTP caller.
Caller JSON cannot assign a role or import authoritative passing evidence.
Inventory/syntax evidence is local static validation only, with unknown runtime
identity and missing required checks. See the
[authority provisioning plan](UACP_AUTHORITY_DEPLOYMENT.md) for the fixed endpoints,
frame limits, account assumptions and read-only preflight.

The worker protocol, recovery and conformance sections below define future
requirements. Native service deployment, restricted Windows launch and complete
independent CLI/MCP lifecycle acceptance remain pending.

## Shared discovery and decisions

**Later enhancement.** [Traffic Controller tasks TC20 through TC26](UACP-TODO.md#shared-discovery-and-decisions)
extend this contract. No new permission is active.

### What connects

- A host such as VS Code or Playpen provides the working environment.
  GitHub Copilot can run an agent in VS Code. Playpen is a testing and learning application.
- An agent acts on a task. Codex is one example. Record its host separately
  from the authenticated operator and the model selected for each action.
- LM Studio and Ollama run models. LM Studio can also host an MCP client.
  A model alone has no UACP connection or permissions.
- A session is one connection or run. A model switch does not create a new
  identity, renew a budget or grant access. Record unknown fields as unknown.

Apply the same permissions to every vetted caller under the same project,
operation and data boundaries. Vet the integration and identity. A model
name or a tool listing is never proof of permission.

### One place to look

Today [manifest.yaml](../registry/manifest.yaml) selects instructions, prompts,
skills and hook handler references. Keep it as the index. Add two directories
beside the existing three under `registry/`.

- `hooks/` holds vetted event definitions and references to trusted handlers.
  Preserve existing session filters, event mappings and handler behavior.
- `tools/` holds reviewed descriptors for providers, versions, schemas,
  permissions and tests. Keep executables and credentials outside the catalog.

Serve the same index over MCP. Hosts need no direct filesystem access. Never
execute a file merely because it appears there. Validate paths, versions and
manifest references before publishing a revision. Keep the last valid revision.

After human registration, participating hosts report available native tools.
SQLite tracks provider, consumers, session, version, health and last contact.
Record unknown coverage when a host cannot report. Share approved capabilities
through a connector, authorized delegation or a separately approved installation.
Mark restricted tools host-only. On disconnect, expire that route, retain history
and keep independent routes available. Closing a host, losing connectivity
or missing heartbeats changes availability only. Reconnect after verifying
the provider. Do not uninstall tools, remove entries or revoke registrations
on disconnect. Show idle tools in discovery even at zero uses. Keep superseded
versions searchable with compatibility and safety warnings. Block revoked or
unsafe versions from execution. Inventory maintenance is separate future work.

### Who evaluates search tools

The controller runs a repeatable comparison on public examples with known
answers. An independent reviewer checks relevance, source quality and evidence.
A human sets standing provider and data boundaries. Filter by permission, security,
availability and budget first. Rank eligible providers by verified answer quality,
then cost per success and latency. Save the test set version, measurements,
coverage and reasons in SQLite. Unknown cost cannot satisfy a $0 extra limit.
Recheck changed versions. Never send private queries to a fallback automatically.

### Automatic admission under standing policy

Count distinct task IDs for the same normalized need across the whole project,
including repeats by one agent. At three or more, atomically claim one request.
Reuse an approved match first. Otherwise discover candidates automatically.
An explicit request can start discovery sooner. At identification, quarantine
and screen each candidate before running any installer or code. Test the pinned
artifact in verified isolation. Reject failures, discard disposable copies safely
and retain only redacted evidence and a digest to avoid retrying rejected builds.
Missing coverage is inconclusive. Never promote an untested version.

Within an approved class, automatically register the best passing version,
make it available to all compatible vetted agents and use it on outstanding
work. Never replay a completed task. No per-install prompt within the grant.
New privileges, spend, unsupported isolation and changed trust boundaries block
that route. Building new code still requires the development plan. This proposal
does not enable generated components or override existing release gates.

### Decisions without stopping the queue

Authenticate through the host or trusted service. The protected policy table
records what that identity may do. Store no credentials in the shared registry
or agent-writable state. Apply the same defaults across agents. Match verified
identity, project, resource, action, tool version, data scope, cost, expiry and
remaining uses. Recheck at execution and consume limited grants atomically.

| Example request | Proposed decision |
| --- | --- |
| Read approved project guidance | Allow within a valid grant |
| Search public sources with an approved provider | Allow within scope and verified budget |
| Register a host or expand policy | Human decision |
| Admit a tested third-party tool within standing policy | Automatic after all required checks |
| Access another project without a grant or exceed budget | Deny |
| Execute a disabled generated component | Deny even with a grant |

Give all vetted agents equal rights for the same scope and operation. Bind
each action to its real identity for audit. Never share credentials. Unlinking
a provider removes a route. Never delete shared tools, records or history as ordinary cleanup.
Only an explicit owner request can initiate exceptional removal after
dependency and retention checks. Disposable test copies are separate.

Explicit denials win. Unknown identity or missing policy blocks execution.
Existing host prompts, provider sign-in and lifecycle restrictions still apply.
Group identical requests for review. Park only the affected operation and its
dependents. Continue independent authorized work within the plan. On resume,
check freshness, revocation and prior results to prevent duplicate effects.
Log decisions and outcomes. A shared listing never conveys credentials.

## Authority Model

The contract recognizes separate roles:

| Role | Allowed operations |
| --- | --- |
| Submission | Submit candidates, request validation, and read its own candidate status |
| Review | Read evidence, produce findings, and request changes |
| Approval | Make a trusted decision for an exact content and environment identity |
| Execution | Resolve and execute an approved component within granted capabilities |
| Administration | Manage policies, revocation, publication, and recovery |

A role must not gain another role merely by editing consumer configuration.
Generators and ordinary model clients must not receive approval or activation
authority.

The pilot uses a dedicated non-interactive approval identity owned by UACP's
administrative service. A human reviewer authenticates into that approval service;
the reviewer session is not the generator identity and is not granted to workers
or model clients. The approval service owns the approval records and exposes only
a narrow approve/reject/return operation bound to an exact candidate. The approval
CLI executable, service configuration, and approval database receive ACLs that deny
read, write, execute, or service-control access to ordinary model users and worker
accounts.

Digital signing is optional for one local machine. It becomes required if approvals
must be verified across machines or administrative boundaries.

## Connection

A consumer may connect through MCP, HTTP, or an in-process adapter. MCP and HTTP
are proposed transport bindings. An in-process adapter is acceptable only if it
preserves the same schema, authorization, lifecycle, audit, and revocation rules.

The contract must define:

- discovery and health checks;
- contract and feature versions;
- authentication and authorization;
- connection and operation timeouts;
- cancellation and duplicate-request behavior;
- restart and replay recovery;
- resource limits and maximum report or component sizes.

A consumer identifier is metadata, not a capability grant. Credentials and secrets
must use the supported credential mechanism and must not be embedded in trust
configuration.

## Component Submission

Submission should identify:

- component name and type;
- purpose and source;
- immutable source revision;
- complete candidate inventory;
- dependency declaration and candidate environment;
- requested capabilities;
- validation options;
- duplicate or idempotency key.

Supported component types for the first milestone are limited to one executable
runner type. Hooks, tools, instructions, MCP configuration, and other component
types may be represented in schemas only as planned or unsupported until they have
passed the lifecycle contract.

## Status and Lifecycle

Consumers must use the same lifecycle vocabulary:

`Draft`, `Quarantined`, `AwaitingReview`, `Approved`, `Active`, `Rejected`,
`Revoked`, and `Superseded`.

Lifecycle state is separate from validation:

`Passed`, `Failed`, `Incomplete`, `Not run`, and `Not applicable`.

An approved component is not necessarily active. A passing validation result is not
necessarily approved or published.

## Evidence and Approval Report

Validation evidence must include:

- original scanner evidence;
- normalized evidence that remains traceable to the source;
- scanner and policy versions;
- provider and model identity for semantic analysis;
- coverage and completeness;
- test results and environment identity;
- exact content and dependency hashes;
- requested and granted capabilities;
- skipped checks and open exceptions.

The human review report must use fixed section ordering:

1. Decision summary
2. Identity
3. Changes
4. Access
5. Effects
6. Validation
7. Open issues
8. Recovery
9. Approval record

The approval record binds the reviewer, exact content, environment identity,
permissions, policy version, decision, and timestamp. Its activation reference
is initially absent. A separate activation event links an approved version to a
successful immutable publication; a failed activation does not rewrite or
invalidate the original reviewer decision.

## Activation and Execution

An execution request must resolve one exact approved version. It must not mix old
and new files if an update is published concurrently.

At dispatch time UACP must verify:

- caller authorization;
- component lifecycle state;
- exact approved version;
- current approval and policy status;
- requested resource and operation;
- whether revocation or supersession occurred.

Execution results must identify:

- request identifier;
- resolved component and version;
- policy and worker version;
- outcome;
- attempt and confirmation status for external effects;
- audit identifier.

## Capabilities

Capabilities are resource and action specific. The contract must use explicit scopes
rather than generic labels. Examples include allowed read directories, allowed
creation or deletion paths, fixed commands and arguments, network destinations,
and credential operations.

Undeclared operations default to denied. An approved component does not authorize
every future action performed by the same component.

## Remote Effects

Operations should classify each effect as:

- cancellable;
- compensatable;
- irreversible;
- unknown.

The result must report attempted and confirmed effects. Revocation prevents further
authorization but does not promise to undo a request already accepted by another
service.

## Status, Errors, and Compatibility

Contract responses need stable identifiers and categories rather than free-form
strings alone. Required categories include submission, validation, approval,
publication, activation, execution, cancellation, revocation, recovery, and
unsupported capability.

Contract versions use an explicit compatibility policy. A consumer requesting an
unsupported feature must receive a deterministic rejection. Unknown fields must
follow the version's defined forward-compatible behavior and must not silently
grant authority.

## Operational Behavior

The contract must specify:

- deadlines and cancellation propagation;
- retry and idempotency behavior;
- duplicate request handling;
- restart and interrupted-operation recovery;
- concurrent update behavior;
- report, candidate, and log size limits;
- diagnostic versus audit evidence;
- backup and restore responsibility.

## Pilot Decision Table

The first milestone selects these concrete approaches:

| Area | Pilot decision | Acceptance evidence |
| --- | --- | --- |
| Administrative authentication | A dedicated UACP approval service and protected CLI are the only approval path; MCP and HTTP submission/execution clients receive no approval role | A model client and MCP test client cannot approve or activate |
| Worker restriction | Windows pilot worker runs with a dedicated low-privilege identity, sanitized environment, restricted filesystem ACLs, outbound network denied, credentials excluded, and process spawning blocked | Attempted network, credential, shell, and arbitrary filesystem access is denied |
| Environment verification | One prepared Python virtual environment, pinned lockfile, Python/platform identity, resolved package versions, and available artifact hashes | Intended and observed environments match or activation is refused |
| Request protocol | Versioned newline-delimited JSON for the worker; bounded MCP/HTTP envelopes outside it, with stable result and error objects | Interoperability tests through CLI and MCP clients |
| Duplicate handling | A stable idempotency key returns the same in-flight or completed request result when supported | Duplicate execution tests cannot repeat side effects |
| Worker deadlines | 30-second startup, 300-second execution, and 5-second cooperative cancellation; 1 MiB maximum request/result, 64 KiB maximum diagnostic frame | Deadline and oversize-message tests |

The selected protocol and limits are part of contract version 1. A consumer
requesting a changed schema, larger limit, or unsupported capability receives a
versioned rejection.

## Conformance

A conforming consumer must demonstrate:

- no role escalation through configuration;
- an ordinary model client cannot invoke or impersonate the approval identity;
- the worker is denied credentials, network, shell, and arbitrary filesystem access;
- exact-version submission and execution;
- refusal of changed content or environment;
- refusal of revoked or superseded components;
- refusal of unauthorized callers;
- retry or duplicate handling;
- interrupted publication recovery;
- concurrent update and in-flight request separation;
- consistent status and error schemas.

The first conformance milestone should use two independent consumers, such as a
CLI client and a small MCP test client. Both must submit and execute the same
approved runner through this contract; neither may depend on a consumer-specific
approval database or policy engine.

## Implementation Guidance

Machine-checkable schemas should be introduced for:

- connection configuration;
- submission;
- capability grants;
- evidence and validation;
- standard approval report;
- lifecycle state;
- execution requests and results;
- errors and conformance outcomes.

Example configurations are non-authoritative and must not contain credentials or
be interpreted as permission grants.
