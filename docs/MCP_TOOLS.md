# UACP MCP tool reference

Start with `registry_validate` and then `registry_resolve` for the default profile.
Use `registry_search` when you know a phrase but don't know which document contains it.
All three are read-only.

This reference covers the [registry MCP server](../src/universal_agent_control_plane/server.py).
The [host-registered tool gateway](tool-gateway.md) has a separate entry point.
Inspect the connected server's `tools/list` before relying on this branch's inventory.
Registration alone does not establish that a service is installed or an operation is permitted.

## Core tools

Each example shows the JSON arguments for one call. Replace example identifiers
with values from your registry or session. Do not send credentials in payloads.

| Tool | Example arguments | Result and effects |
|---|---|---|
| `registry_validate` | `{}` | Check references and runner definitions. Inspect both `valid` and `errors` before proceeding. |
| `registry_resolve` | `{"profile":"default"}` | Return the selected profile, effective instructions and skill summaries. Omit the profile to use `default`. Discover profile names in `registry://manifest`. |
| `registry_search` | `{"query":"review"}` | Return paths and excerpts for a nonblank, case-insensitive substring. No wildcard or regex syntax. |
| `skill_run` | `{"skill_name":"example-skill","payload":{"name":"Alan"}}` | Run one registered skill. Returns the skill name and runner-specific fields. Check the manifest and payload contract first. A retry can repeat side effects. |
| `orchestration_route` | `{"target":"copilot","skill_name":"example-skill","payload":{"name":"Alan"}}` | Execute for one target or broadcast. Check `succeeded`, `failed`, `executions` and `errors` before retrying. |
| `hook_list` | `{}` | Discover handlers and root-session-only events without invoking them. |
| `hook_emit` | `{"event":"session_start","payload":{"sessionId":"demo-1"}}` | Dispatch an event to configured handlers. Inspect `handled` and `results`. Handlers can write files or call tools. The payload limit is 64 KiB. |
| `journal_recent` | `{"limit":5}` | Read recent session summaries. The limit defaults to 5 and accepts 1–50. |
| `state_get` | `{"namespace":"demo","key":"phase"}` | Read the namespace, key and value without writing. A null value alone cannot distinguish absence from stored JSON null. |
| `state_put` | `{"namespace":"demo","key":"phase","value":"review"}` | Create or replace a value and record the mutation. Returns status, namespace and key. Each retry adds an audit entry. |

**Routing.** Update older MCP calls from `orchestrate` to `orchestration_route`.
The REST route `/orchestrate` is separate. Choose `claude`, `copilot` or `other`
for one execution. A `broadcast` runs the skill independently for all three.
Successful execution does not confirm delivery to a live chat session.

**Shared state.** Namespace and key are each 1–128 characters. Values can be
any JSON type up to 64 KiB serialized. Writes replace the entire value.
Reading first can preserve a copy but cannot prevent another writer from
updating the same key. Do not use these calls as an exclusive task lock.

## Local component lifecycle

Use this family for local quarantine records. Keep the returned candidate ID
with its originating store. The separate Authority service has its own records.

| Tool | Example arguments | Result and effects |
|---|---|---|
| `lifecycle_submit_candidate` | `{"name":"demo","source_path":"./candidate","source_revision":"local"}` | Read a source path accessible to the server and create a quarantined runner candidate. Returns the candidate record. |
| `lifecycle_record_validation` | `{"candidate_id":"example-id","status":"Incomplete","evidence":{}}` | Store an unverified claim. Even a claimed pass leaves the report incomplete and ineligible. |
| `lifecycle_status` | `{"candidate_id":"example-id"}` | Inspect local candidate, report, approval and activation status before taking action. |
| `lifecycle_activate` | `{"candidate_id":"example-id"}` | **Disabled.** Publication and activation are refused. Do not retry. |
| `lifecycle_execute` | `{"candidate_id":"example-id","payload":{}}` | **Disabled.** Generated execution is refused. Do not retry. |
| `lifecycle_revoke` | `{"candidate_id":"example-id"}` | Revoke an active candidate. Fails if there is no active activation. Check status before retrying. |

**Check before retrying.** Each local submission creates a new candidate ID
and copies a source directory into quarantine. Each validation submission
inserts another record. Both tools currently advertise `idempotentHint: true`.
An automatic retry after a timeout can therefore duplicate work. Retain the
original receipt and inspect status if you have the candidate ID.

Submission accepts a name of 1–128 characters and a nonempty source directory path.
Optional fields include `source_revision` (default `local`), `runner_module`,
`runner_function`, `environment_identity` and `requested_capabilities`.
Capability requests confer no permissions. For local validation claims use
`Passed`, `Failed`, `Incomplete`, `Not run` or `Not applicable`.
See [component lifecycle](UACP_COMPONENT_LIFECYCLE.md).

## Windows Authority

Requires a separately installed, reachable Authority and an authorized client.
These calls use the submission channel. Never substitute a local validation
claim for missing service evidence. On connection failure, check deployment
and identity before retrying. After a timeout, check existing status if an ID is known.

| Tool | Example arguments | Result and effects |
|---|---|---|
| `authority_submit_candidate` | `{"candidate":{"name":"demo","source_revision":"example","files":[{"path":"demo.py","content_base64":"cGFzcwo="}]}}` | Submit a bounded file inventory for service-owned review. Retain the service's candidate ID. |
| `authority_request_validation` | `{"candidate_id":"example-id"}` | Request a static validation job for a submitted candidate. Acknowledgement does not establish a passing result. |
| `authority_status` | `{"candidate_id":"example-id"}` | Read service-owned status and evidence. This cannot approve or activate a candidate. |

The bundle contains relative paths and Base64 file contents, not a client
directory to open. Optional `declared_environment` and `requested_capabilities`
are metadata. See [bundle constraints](../src/universal_agent_control_plane/authority_models.py)
and [Windows acceptance](UACP_WINDOWS_ACCEPTANCE.md).

## Resources and prompts

Use `resources/list` for fixed resources and `resources/templates/list` for
parameterized URIs. Read `registry://manifest` for registry definitions,
`instructions://effective/{profile}` for instructions, `skills://catalog`
for skill summaries and `skills://{name}/manifest` for a skill's documentation.
Use `prompts/list` to discover `review_code`. Supply `code` and optionally
`language` (default `text`) to obtain a review prompt. It does not run the code.

## Checking the reference

[Schema tests](../tests/test_server_schema.py) compare the examples with the
registered input schemas without executing the tools. They also check top-level
parameter descriptions and the four serialized behavior hints. The test names
the outstanding lifecycle and Authority fields explicitly. Remove each exception
when the server publishes that field. This check verifies metadata presence
and types. Review behavior against the implementation before relying on a hint.
