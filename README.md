# Universal Agent Instructions and Skills

## The KISS Principle

**Keep It Simple, Shithead!**

- If it works, don't unnecessarily complicate it.
- If it's broken, find out why before changing it.
- If you're going to do it repeatedly, automate it.
- If you make a mess, clean it up.
- If you've already been given permission, quit asking.
- If you don't know, say so.
- If you're finished, stop.
- Don't create three new problems solving one.

**Don't spend more time explaining how you're going to do the work than it takes to do the work.**

---


<p align="center">
  <a href="https://github.com/Alan-VZ/universal-agent-control-plane/actions/workflows/ci.yml"><img src="https://github.com/Alan-VZ/universal-agent-control-plane/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.10%2B-3776AB.svg" alt="Python 3.10+" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green.svg" alt="License: MIT" /></a>
</p>

## Executive summary

Universal Agent Control Plane (UACP) gives developers one place to maintain
instructions, skills and prompts for multiple AI assistants. For example, a team
can update its code review checklist once and make it available to agents in
VS Code and other compatible tools. Each host controls how it uses that guidance.

UACP validates the shared registry and exposes tools through the Model Context
Protocol (MCP). Agents can discover skills and save selected state in a local
SQLite database for later sessions. You choose which skills to trust and run.

[Local Beta quick start](docs/LOCAL_BETA_QUICKSTART.md) · [Project status and handoff](docs/PROJECT_HANDOFF.md) ·
[Try it in Glama](docs/GLAMA_INSPECTOR.md) · [Run locally](#local-launch) ·
[Browse tools](docs/MCP_TOOLS.md) · [See the architecture](#architecture-map) ·
[Review security](#security-baseline)

> [!IMPORTANT]
> UACP is in alpha. Use stdio on a trusted, single-user workstation. Review generated
> configuration before applying it and run only trusted skills. Keep the optional
> development HTTP gateway on loopback. Do not publish it through a proxy or tunnel.
> A client can still use remote models over outbound HTTPS. Review what the client
> sends to its provider, including tool results. See the [Local Beta release checklist](docs/LOCAL_BETA.md).

## Architecture map

<p align="center">
  <a href="docs/universal-agent-control-plane.png">
    <img src="docs/universal-agent-control-plane.png" alt="Universal Agent Control Plane current architecture" width="1200" />
  </a>
</p>

- [Open the full-size diagram](docs/universal-agent-control-plane.png) · [Download SVG source](docs/universal-agent-control-plane.svg?raw=true)
- [View the HTML source](docs/universal-agent-control-plane.html)

The architecture page distinguishes implemented surfaces, authority development
and the planned lifecycle. The SVG remains a static GitHub-renderable overview.
GitHub Pages publication remains separate and pending.

The design uses two complementary delivery paths:

1. **Native user-scope installation** creates host-compatible instruction projections and live links to canonical skills.
2. **MCP delivery** exposes tools, prompts, resources, and optional shared state through the Model Context Protocol.

MCP is the integration protocol, not an instruction override mechanism. Each agent host still decides which resources, prompts, and tools it discovers, loads, or invokes.

## Current platform reality

The original concept is valid, but several assumptions have changed:

- GitHub Copilot in VS Code supports MCP servers natively. A custom REST wrapper is not required for current MCP-capable versions of VS Code.
- VS Code supports portable Agent Skills stored in `.github/skills/`, `.claude/skills/`, or `.agents/skills/`, as well as user-level equivalents.
- VS Code recognizes multiple instruction formats, including `.github/copilot-instructions.md`, `AGENTS.md`, `CLAUDE.md`, `.github/instructions/*.instructions.md`, and `.claude/rules/`.
- Claude Code supports MCP, `CLAUDE.md`, `.claude/rules/`, and filesystem-based Agent Skills.
- OpenAI Codex CLI supports MCP servers via `~/.codex/config.toml`, an always-on
  `~/.codex/AGENTS.md` instructions file, and filesystem-based Agent Skills under
  `~/.codex/skills/`.
- **GitHub Copilot, Claude Code, and Codex CLI all ship native lifecycle hooks.** Copilot reads hook files from `.github/hooks/`, `~/.copilot/hooks/`, and its settings; Claude Code reads them from `~/.claude/settings.json` and `.claude/settings.json`; Codex reads them from `~/.codex/hooks.json`. Hooks therefore do not need to be simulated — this server acts as the shared hook backend all three hosts call.
- Skills and instructions are portable only where their host semantics overlap. A resolver and adapter layer is still useful for validation, precedence, compatibility checks, and installation.

This repository therefore aims for **shared source, explicit adapters, and honest capability negotiation** rather than claiming that all agents behave identically.

## Component design documents

- [SkillSpector installation and validation](skillspector_Install.md) — scanner
  setup, privacy, interpretation and planned UACP adapter behavior.
- [UACP Umbilical integration contract](docs/UACP_UMBILICAL.md) — planned
  consumer-independent connection, identity, capability and conformance rules.
- [UACP component lifecycle](docs/UACP_COMPONENT_LIFECYCLE.md) — planned internal
  quarantine, approval, publication, worker isolation and recovery design.

## Component lifecycle status

The lifecycle slice is **containment only**, not a completed runner lifecycle:

- runner candidates can be copied into quarantine and hashed for inspection;
- caller-submitted validation is always **Unverified**, with effective status
  **Incomplete** and no approval eligibility; missing effects and comparison
  evidence are explicitly unknown (`null`), not empty findings;
- generated approval, publication/activation and execution are unconditionally
  refused through CLI, MCP, REST and the direct worker entry point;
- environment flags, matching caller-supplied approval credentials and injected
  restriction verifiers cannot enable these operations;
- existing records remain inspectable, including historical approvals and
  activations; their presence does not authorize execution.

MCP and REST retain submission, evidence, status and record-only revocation
surfaces. Activation and execution names remain available but return errors.
Approval is not exposed as a model-callable tool, and the CLI approval command
also refuses. Lifecycle CLI failures exit nonzero; host hook failures retain
their existing error-as-data behavior.
Existing `skill_run`, hook, API, and orchestration paths remain on the existing
allow-listed behavior; they are not silently converted to lifecycle enforcement.

No trusted approval deployment, authoritative scanner execution or restricted
Windows launch has been verified. Transactional activation/recovery and
running-worker cancellation have not been implemented. Record-only revocation does not stop processes or undo
effects from an earlier release. This change does not terminate workers already
started by older code. Generated execution must stay disabled until those
boundaries and the independent-consumer lifecycle are implemented and verified.
It does not provision accounts, ACLs or firewall rules. Pages publication remains
independent and pending.

### Step 2 authority development

Native Authority/Validator service code, strict schemas, content-bound static
evidence and an authenticated reviewer-client path are available for development.
**No native deployment has been provisioned or accepted.** Positive generated
approval, publication and execution remain disabled. Reviewer rejection/change
requests are separate records, never activation authorization.

The optional `windows-service` extra declares pywin32. Use a dedicated project
environment if needed; no dependency, account or service provisioning occurs at
startup. Windows CI explicitly installs `[dev,windows-service]`; native
impersonation fixtures fail rather than skip if pywin32 is missing on Windows.
The Authority service also supports an opt-in, payload-free initial-submission
diagnostic; see the [deployment guide](docs/UACP_AUTHORITY_DEPLOYMENT.md).
Read-only preflight is available through
`python -m universal_agent_control_plane.authority_windows preflight` and refuses
unprovisioned installations.

Authority/administrative preflight inspects private state; Validator startup
checks its identity and protected installation without enumerating authority
records, and authenticates Authority over IPC. Combined environment/capability
metadata is limited to 16 KiB of ASCII-escaped UTF-8 JSON. Complete responses
must fit the 1 MiB frame; oversized responses return a bounded error without
stopping the listener. Expected peer disconnects and connection deadlines close
only that connection, including during fallback delivery. Operations and partial
responses are not retried; completed records are not rolled back. Identity cleanup
and unexpected service-integrity failures remain fatal.

Service-backed MCP `authority_*` tools and `/authority/...` REST routes submit
bytes/request validation/read status through the fixed native endpoint. Ordinary
`lifecycle-*` records remain an untrusted inspection surface. Local validation
parses inventory/Python syntax only; scanner, behavior and runtime checks remain
unperformed. See the [authority development and explicit provisioning plan](docs/UACP_AUTHORITY_DEPLOYMENT.md)
for identity assumptions, protocol limits and separate-account acceptance gates.

### Windows acceptance infrastructure (deployment blocked)

The [disposable Windows acceptance guide](docs/UACP_WINDOWS_ACCEPTANCE.md)
describes a same-commit reusable workflow, real-account provisioning coordinator,
native probes, controlled test-only SCM hosts, hashed dependency lock and mandatory
evidence validator. Ordinary CI remains the default and never provisions services.
An independently selected [four-case pipe reproduction](docs/UACP_WINDOWS_ACCEPTANCE.md#four-case-pipe-reproduction)
reuses the runner harness, requires a separately authorized manual dispatch and
passing fixtures, and does not produce a deployment-acceptance verdict.
Configured pipe clients are granted `FILE_READ_ATTRIBUTES` in addition to
their existing data and synchronization rights; clients still request
`0x100003`. Full native acceptance of this correction remains pending.
The published infrastructure passed ordinary CI; earlier native attempts failed
during journal/publication setup. The latest separately authorized attempt is
documented below.
Retained ordinary-run controls locate inherited-ACL duplication at `File.Replace`;
passing setup-modified layouts start with different inheritance flags, while the
underlying Windows cause remains unresolved. The guide records
the runs and limitations. Ordinary Windows CI is configured to retain raw ACL diagnostics and
an identity-checked manifest in separate, three-day artifacts even after test
failures. Untouched-parent writer controls retain the original permission check;
raw replacement controls are separately characterized. The integrated
`Write-UacpJson` now uses the shared native publication helper and reports whether
content was not published, published or indeterminate; it does not repair or roll
back after publication. The 51-case PowerShell-focused selection ran under Windows
PowerShell 5.1.26100.9818 and PowerShell 7.7.0: each had 45 passes, six failures
and no skips. The wider focused regression suite had 276 passes, 12 failures and
no skips. Five failures per runtime remain owner-setting refusals during staging,
including Win32 error 1307; the reordered setup fails earlier while attempting to
set the administrative StateRoot owner, before invoking the writer. No owner
success was observed, and the reordered case's final protected-file assertions
remain unverified. The [acceptance guide](docs/UACP_WINDOWS_ACCEPTANCE.md) records
the exact fixture and failure phases. Native acceptance remains blocked.
Launcher privileges, protected roots and query-only cross-account authentication
remain explicit native gates. The Windows Authority preflight policy is changed
locally to recognize fixed Windows ancestors without broadening UACP application
writers; this correction has not been tested in hosted CI. Generated operations
stay disabled. Provisioning requires separate cloud-run authorization and must
never be performed on the developer's computer.

[Native run 50680102999](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50680102999)
tested `a4f46bc29f070c8271165d7f34a2ffd2d617cd94` but did not reach P01 or test
the Windows-ancestor policy. It stopped at two harness defects: old source-baseline
guards rejected the intended source revision, and early finalization attempted to
retain evidence before the evidence directory was protected. The writer refusal
remained intact. No native observations or cleanup evidence were established.
The harness correction is being reviewed locally; no rerun has been authorized
by this finding. The historical baseline, pinned approved source revision, tested
checkout SHA and full PowerShell runtime metadata remain separate evidence fields.
The evidence admission helper is top-level and precedes evidence initialization;
failed admission cannot enter evidence finalization, even for a pre-existing path.
Ordinary-CI run `50687275091` remains a failed PR-check stage: the pinned
inventory test required the approved historical commit in shallow PR checkouts,
and extracted Windows finalization tests omitted new provenance script state.
The correction makes commit/history and extracted-state prerequisites explicit.
PR 4 remains open and native acceptance remains blocked until ordinary CI passes.
Ordinary-CI run `50691532007` then showed a cross-platform dependency: all three
Windows jobs passed 399 tests, but Ubuntu `win32security` import failed in the
package-inventory test. The inventory is now separated from Windows-only native
snapshot metadata so it remains reusable and active on both platforms.
Native run `50699513812` passed dispatch and 342 fixtures, then reached the
process/token query-ACL setup. Diagnostic run `50718756214` completed P01,
confirmed process-DACL readback/update, and captured
`OpenProcessToken(..., 0x60008); winerror=5` for the token boundary. Its evidence
confirmed the coordinator already had `SeDebugPrivilege` enabled. The retained
cleanup removed both services, five accounts and four run roots.

A local implementation now performs bounded setup under the Authority service
identity during startup: it derives fixed recipients from the existing protected
configuration, grants only `0x1000` process-query and `0x8` token-query rights,
preserves unrelated entries, readbacks both descriptors, and retains evidence.
It is not a new privilege or broad-grant mechanism and has not been native-tested.

An earlier separately authorized attempt, [native run 50577883333](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50577883333),
tested `8952b57830ebc1a908f35c210dd5369c59436026`. Its fixtures passed (283);
the native job stopped at `P01-install` during `support_checks`, before publication.
One mandatory assertion failed, 46 downstream assertions were blocked, and three
cleanup assertions passed. Cleanup reported no errors and confirmed both services,
all five temporary accounts and all four roots absent. The retained evidence points
to a possible ordering conflict between the Authority service's StateRoot grant
and publication of `authority.json`; the run did not retain the target path or
offending ACE, so that cause is not confirmed. The detailed guide links all three
artifacts and records the local correction and its validation limits.

[Ordinary CI 51604215328](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/51604215328)
passed at review commit `8cd45fb`. [Native run 51606000403](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/51606000403)
timed out waiting for a response after sending a request. Authority exit was
unconfirmed. This run predates the combined MCP changes.

Earlier ordinary CI, [run 50587891955](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50587891955),
passed all six matrix jobs; native acceptance was skipped. The subsequent
[native run 50588730880](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/50588730880)
tested `9b35b975b3c24a1296474cd086dab2026ec3aa2c`: 288 fixtures passed, but
`P01-install` failed in configuration preflight after publication. `load_config()`
rejected an ancestor localized to TrustedInstaller-owned `C:\` by the validation
order and owner snapshot; the emitted error omitted the path. `C:\Program Files`
is also TrustedInstaller-owned and has a direct Full-Control ACE checked later
by `verify_deployment()`. This is distinct from the earlier writer refusal. The run
had one failed, 46 blocked and three passed cleanup assertions, with no cleanup
errors. Its artifacts and the distinction between the run and this local
correction are recorded in the acceptance guide.

## Repository map

```text
universal-agent-control-plane/
├── README.md
├── LICENSE
├── CHANGELOG.md
├── CODE_OF_CONDUCT.md
├── CONTRIBUTING.md
├── SECURITY.md
├── pyproject.toml
├── AGENTS.md
├── server.py
├── .vscode/
│   └── mcp.json
├── .github/
│   ├── ISSUE_TEMPLATE/
│   ├── workflows/
│   │   ├── ci.yml
│   │   └── windows-deployment-acceptance.yml
│   ├── dependabot.yml
│   └── pull_request_template.md
├── docs/
│   ├── external-mcp-servers.md
│   ├── tool-gateway.md
│   ├── GITHUB_ACTIONS_TESTING.md
│   ├── UACP_UMBILICAL.md
│   ├── UACP_COMPONENT_LIFECYCLE.md
│   ├── UACP_AUTHORITY_DEPLOYMENT.md
│   ├── UACP_WINDOWS_ACCEPTANCE.md
│   ├── universal-agent-control-plane.html
│   ├── universal-agent-control-plane.png
│   └── universal-agent-control-plane.svg
├── registry/
│   ├── manifest.yaml
│   ├── instructions/
│   │   └── global.md
│   ├── skills/
│   │   └── example-skill/
│   │       └── SKILL.md
│   └── prompts/
│       └── code-review.md
├── src/
│   └── universal_agent_control_plane/
│       ├── api.py
│       ├── authority.py
│       ├── authority_models.py
│       ├── authority_windows.py
│       ├── cli.py
│       ├── component_lifecycle.py
│       ├── component_models.py
│       ├── component_validation.py
│       ├── component_worker.py
│       ├── execution.py
│       ├── global_install.py
│       ├── hooks.py
│       ├── logging_config.py
│       ├── orchestration.py
│       ├── server.py
│       ├── registry.py
│       ├── storage.py
│       ├── tool_client.py
│       ├── tool_gateway.py
│       ├── tool_mcp.py
│       └── runners/
│           ├── greeting.py
│           └── session_journal.py
├── scripts/
│   └── windows_acceptance/
└── tests/
    ├── windows_acceptance/
    ├── test_api.py
    ├── test_authority.py
    ├── test_authority_windows.py
    ├── test_component_lifecycle.py
    ├── test_execution.py
    ├── test_global_install.py
    ├── test_hook_install.py
    ├── test_hooks.py
    ├── test_orchestration.py
    ├── test_registry.py
    └── test_storage.py
```

The repository now includes a working Python MCP server, canonical registry, example
skill and prompt, SQLite-backed shared state, VS Code configuration, and focused tests.

## Component responsibilities

| Component | Responsibility |
| --- | --- |
| Native authority (development) | Separate Windows identity/IPC and service-owned evidence/review records; unprovisioned, with positive approval and activation disabled |
| Static validator (development) | Content-bound inventory/Python syntax checks without candidate execution; scanner, behavior and runtime checks remain unperformed |
| Canonical registry | Versioned source for instructions, skills, prompt templates, manifests, and compatibility metadata |
| Registry resolver | Loads manifests and profiles, validates instruction/skill/prompt paths, and resolves the default profile; host-native project precedence remains outside UACP |
| MCP gateway | Exposes standard MCP tools, prompts, and resources over `stdio` and Streamable HTTP |
| Global installer | Merges user MCP configuration, adds managed instruction projections, writes managed hook configuration, and creates live links to canonical skills |
| Hook dispatcher | Normalizes host lifecycle events onto canonical names, enforces anti-recursion and anti-bloat rules, and journals session history |
| State and audit | Stores namespaced SQLite state and append-only execution/hook audit events |
| Policy enforcement | Planned; current code does not yet authenticate clients or enforce per-client least-privilege scopes |
| Agent hosts | Consume MCP capabilities and/or native files according to host behavior and user approval |
| Independent consumers | Use UACP through the reusable Umbilical contract; Playpen is one consumer, not UACP's owner |
| ToolGateway | Provides reusable typed tool contracts, validation, execution records, limits, replay controls and external MCP connections |

## Implemented MCP surface

The optional [Perplexity Agent API](docs/external-mcp-servers.md#uacp-perplexity-agent-api)
tool requires the optional `perplexity` extra and a configured key. Calling it
sends the question to a paid remote service. Review prompts before sending. The local registry needs no provider key.

Prefer standard MCP primitives instead of inventing REST-like endpoint names.

### Resources

```text
instructions://effective/{profile}
skills://catalog
skills://{name}/manifest
registry://manifest
```

Resources are the natural fit for discoverable, read-only context such as effective instructions and skill metadata.

### Prompts

```text
review_code
```

Prompts provide user-selectable templates. They should not be treated as silently injected system instructions.

### Tools

[MCP tool reference](docs/MCP_TOOLS.md) covers the 26 tools registered on this
branch, their inputs, effects and examples. The following ten core tools work
independently of the separate Windows Authority service.

```text
registry_search
perplexity_answer
registry_validate
registry_resolve
skill_run
orchestration_route
state_get
state_put
hook_list
hook_emit
journal_recent
```

For a first connection, call `system_version`, `system_health` and
`system_capabilities` with empty arguments. Use `registry_list_profiles`
to discover names for `registry_resolve`. Call `skill_describe` before executing a
skill and `state_list` to page through key metadata in one known namespace.
These checks do not contact the
Windows Authority. The remaining tools cover local candidate lifecycle and
Authority requests. Generated activation and execution are disabled.

`skill_run` dispatches only to allow-listed
implementations declared in the registry; it never imports an arbitrary
module name supplied by a client. `orchestration_route` (formerly
`orchestrate`) runs the skill independently once per recipient (three times
for `broadcast`) and returns `executions` keyed by recipient plus
`succeeded`/`failed` recipient lists — one recipient's failure does not
prevent the others from executing. Use `skill_run` when a specific agent
target does not matter; use `orchestration_route` when it does, or to
broadcast to every known agent.

### Universal tool execution

The reusable [ToolGateway](docs/tool-gateway.md) adds typed, host-registered tools
with JSON Schema validation, readiness checks, deadlines, execution records,
concurrency controls, replay policy and optional persistent SQLite storage.
`GatewayMCPServer` exposes those contracts through MCP; `MCPConnection` maintains
explicit connections to trusted stdio or public HTTPS/loopback HTTP servers.
The gateway is reusable in-process and by independent applications. Agent
Playpen is one integration, not a dependency or the owner of UACP's contract.

## Configuration model

The registry manifest should describe both content and compatibility:

```yaml
schemaVersion: 1
profiles:
  default:
    instructions:
      - instructions/global.md
    skills:
      - example-skill

targets:
  vscode:
    instructions: true
    agentSkills: true
    mcp:
      tools: true
      prompts: true
      resources: true
  claude-code:
    instructions: true
    agentSkills: true
    mcp:
      tools: true
      prompts: true
      resources: true
```

The resolver should fail clearly when a target cannot represent a requested feature. Silent conversion would make behavior unpredictable.

## Design principles

1. **Canonical source, generated projections**
   Edit registry content, not generated host files.

2. **Standards before adapters**
   Use MCP and the Agent Skills standard directly where supported. Add adapters only for real semantic gaps.

3. **Deterministic resolution**
   Profiles, instructions, manifests, paths, and allow-listed runners must produce
   repeatable results with explicit validation errors.

4. **Least privilege**
   Separate read-only resources from mutating tools. Require explicit grants for filesystem, process, network, secret, and state access.

5. **Human approval**
   Hosts should preserve confirmation for consequential tool calls. The server must not disguise side effects.

6. **Untrusted content boundaries**
   Registry documents, tool results, remote resources, and skill packages are data—not authority. Validate paths, schemas, signatures, and origins.

7. **Portable core, host-specific edges**
   Keep shared skills portable, while allowing clearly labeled host extensions when a capability is not universal.

## Security baseline

Status reflects what is in the code today, not what is planned.

| Control | Status | Evidence |
| --- | --- | --- |
| Loopback binding for the entire HTTP gateway | Implemented in the supplied launcher | Defaults to `127.0.0.1`. Only that address, `localhost` and `::1` are accepted. Direct ASGI hosting bypasses the launcher. |
| Path traversal prevention and a configured registry root | Implemented | `Registry._safe_path` rejects paths escaping the root |
| Allow-listed skill runners | Implemented | runners resolve only through `manifest.yaml` |
| No dynamic import or shell execution from untrusted skill names | Implemented | client-supplied names are never imported directly |
| Input and output schema validation | Implemented | Pydantic models on REST and concrete MCP output envelopes, with explicitly open-ended skill payload fields |
| Namespaced, concurrency-safe state storage | Implemented | SQLite with WAL and namespaced keys |
| Append-only audit records for mutations and skill execution | Implemented | `state.put`, `hook.event`, and `skill.run` rows |
| Runner source hashing recorded with each execution | Implemented | supplies an audit digest for the loaded source; it does not perform pre-import approval |
| Resource size limits | Implemented | Legacy skill/state surfaces cap payloads, summaries, and state values at 64 KiB; ToolGateway uses different limits documented in its guide |
| HTTP Host and Origin checks | Partial | The MCP transport rejected unexpected values. REST and documentation routes lack equivalent gateway checks. See the [route audit](docs/LOCAL_BETA.md#http-route-audit). |
| HTTP authentication and transport encryption | Unsupported by the development launcher | No gateway login or built-in TLS. Keep HTTP local. |
| Gateway credential storage | Planned | No gateway credential management is provided. |
| Per-client authorization and least-privilege scopes | Planned | all clients share one permission level |
| Execution time and concurrency limits | Planned | runners are not yet time-bounded |

A shared `memory.json` file is not sufficient for concurrent clients, access control, or crash-safe writes. SQLite is a reasonable local MVP; a pluggable store can follow.

## Implementation status

### Phase 1 — Registry and validation (implemented)

- Define the manifest and content schemas.
- Load and validate instructions, prompts, and `SKILL.md` packages.
- Resolve one profile deterministically.
- Add unit tests for invalid paths, duplicate IDs, conflicts, and precedence.

### Phase 2 — Native distribution (implemented)

- Install user skills into supported directories as live links.
- Generate a VS Code instruction projection and a managed Claude import.
- Merge global MCP configuration without replacing unrelated servers.
- Support dry-run, status/doctor, conflict detection, idempotent sync, and managed-only uninstall.

### Phase 3 — MCP server (implemented)

- Implement `stdio` transport first.
- Expose registry resources, prompt templates, and read-only validation tools.
- Add localhost Streamable HTTP; authentication remains required before remote exposure.

### Phase 4 — Execution and state (implemented locally)

- Add allow-listed skill execution.
- Add namespaced SQLite state and audit events.
- Add unit and integration tests for local MCP/REST behavior; installed-host
  end-to-end evidence must be listed separately and does not replace server tests.

### Phase 5 — Packaging (in progress)

- Publish a Python package and a reproducible launcher.
- Install VS Code and Agent Host user configuration through the CLI.
- Document migration from existing `.github`, `.claude`, and `.agents` customizations.

## Non-goals

- Injecting hidden system prompts into an agent host
- Overriding a host's safety policy or tool approval UI
- Guaranteeing identical model behavior across vendors
- Treating executable skills as trusted merely because they are in the registry
- Replacing native instruction and Agent Skills support when it already works
- Building cross-host multi-agent orchestration — autonomous agent-to-agent
  delegation, negotiation, or scheduling — before registry, transport, and
  security contracts are stable. The shipped `orchestration_route` tool
  executes one skill independently for each target recipient (or all
  recipients on `broadcast`) and reports a per-recipient result; it does not
  spawn agents, let recipients negotiate, or coordinate cross-host state.

## Workspace MCP configuration

The included `.vscode/mcp.json` starts the local UACP server and configures five
official third-party MCP integrations:

| Server | Transport | Authentication | Primary use |
| --- | --- | --- | --- |
| Universal Agent Control Plane | Local stdio | None | Shared registry, skills, prompts, hooks, and state |
| Perplexity | Hosted HTTP | Perplexity API key, stored by VS Code | Search, research, and reasoning |
| Playwright | Local stdio via `npx` | None | Accessibility-tree browser automation |
| Firecrawl | Local stdio via `npx` | Firecrawl API key, stored by VS Code | Search, scrape, crawl, and structured web extraction |
| Higgsfield | Hosted HTTP | Browser-based OAuth | Image, video, character, and audio generation |
| Chrome DevTools | Local stdio via `npx` | None | Browser debugging, network inspection, and performance analysis |

See the [external MCP server setup and operations guide](docs/external-mcp-servers.md)
for prerequisites, credential setup, first-run behavior, verification prompts, security
and billing considerations, troubleshooting, and optional configurations.

Install this project first so the local UACP entry can start:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

### Optional environment variables

For a source checkout or editable installation, both paths default to folders
under the project root. Omit both for the first run. Empty or whitespace-only
values also select the defaults in this revision. Earlier builds can interpret
empty values as the working directory. Use absolute paths for overrides.

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `UACP_DATA_DIR` | No | `<project>/.data` | Writable local storage for SQLite state, audit records and logs |
| `UACP_REGISTRY_ROOT` | No | `<project>/registry` | Registry folder containing manifest.yaml, instructions, prompts and skills |

Restart UACP after changes. Changing the data location does not migrate existing
state. A packaged or hosted installation needs an available registry and a
writable data directory. See the [Glama Inspector quick start](docs/GLAMA_INSPECTOR.md).

### Local launch

The root launcher keeps local use simple:

```powershell
# Native stdio MCP
.\.venv\Scripts\python.exe .\server.py

# Streamable HTTP MCP plus REST compatibility routes
.\.venv\Scripts\python.exe .\server.py --http
```

Then open **MCP: List Servers** in VS Code and start
`universal-agent-control-plane`. The equivalent UACP-only configuration is:

```json
{
  "servers": {
    "universal-agent-control-plane": {
      "type": "stdio",
      "command": "${workspaceFolder}\\.venv\\Scripts\\python.exe",
      "args": [
        "-m",
        "universal_agent_control_plane.server"
      ],
      "env": {
        "PYTHONPATH": "${workspaceFolder}\\src",
        "UACP_REGISTRY_ROOT": "${workspaceFolder}\\registry",
        "UACP_DATA_DIR": "${workspaceFolder}\\.data"
      }
    }
  }
}
```

For the complete checked-in configuration, including secure VS Code input variables for
Perplexity and Firecrawl, inspect [`.vscode/mcp.json`](.vscode/mcp.json). API keys are
prompted for by VS Code and stored in its secret storage; they are not committed to this
repository. Higgsfield opens its OAuth authorization flow when first connected.

The server uses `stdio` by default and exposes:

- resources: `registry://manifest`, `instructions://effective/{profile}`,
  `skills://catalog`, and `skills://{name}/manifest`
- prompt: `review_code`
- tools: [10 core, 6 discovery, 6 local lifecycle and 3 Authority tools](docs/MCP_TOOLS.md)

### HTTP MCP and REST compatibility gateway

Run the optional localhost gateway:

```powershell
.\.venv\Scripts\python.exe -m universal_agent_control_plane.api
```

This exposes the native Streamable HTTP MCP endpoint at
`http://127.0.0.1:8000/mcp` and interactive REST documentation at
`http://127.0.0.1:8000/docs`.

REST compatibility routes are:

- `GET /health`
- `GET /instructions?profile=default`
- `GET /skills`
- `POST /execute`
- `POST /copilot/skill`
- `GET /memory?namespace=...&key=...`
- `POST /memory`
- `POST /orchestrate`
- `GET /hooks`
- `POST /hooks/{event}`

Current VS Code and Claude clients should use the native MCP endpoint. The REST routes
exist for older clients, scripts, and extension commands; they do not imitate MCP tool
discovery.

Skill runner modules are explicitly allow-listed in `registry/manifest.yaml`. Their
source modification time is checked on each call and changed modules are reloaded
without restarting the server. Because the reloaded module may differ from the one
validated at allow-list time, every execution records a SHA-256 hash of the runner
source in the audit table, so an audit record identifies the code that actually ran
rather than only the skill name. Both server modes write structured JSON logs to stderr
and `.data/server.log`.

Secrets must use environment files, input variables, or the platform secret store rather
than literal values in this file.

## Universal hooks

Hooks let one lifecycle rule run identically on every supported agent. Copilot, Claude
Code, and Codex CLI each have their own native hook system, their own event names, and
their own payload shapes. This server normalizes all of them onto one canonical event
set, so you write the behavior once.

### Canonical events

```text
session_start   session_end     user_prompt
pre_tool_use    post_tool_use   subagent_start
subagent_stop   agent_stop      notification
```

Host spellings are accepted in any dialect and mapped onto these names:
`sessionEnd`, `SessionEnd`, and `session_end` all resolve to `session_end`.
Three payload shapes are understood — Copilot camelCase (Unix millisecond
timestamps), the VS Code snake_case form, and Claude PascalCase.

### Three ways to deliver a hook

| Surface | Use when |
| --- | --- |
| `uacp hook <event>` (stdin JSON) | Default. Needs no running server, so it stays inside Claude's short `SessionEnd` budget. |
| `POST /hooks/{event}` | The gateway is already running and you want an HTTP hook. |
| `hook_emit` MCP tool | An agent should raise a lifecycle event itself. |

`GET /hooks` and the `hook_list` tool report the configured events and handlers.

### Behavior rules

Two rules keep the session journal trustworthy:

- **Anti-recursion.** Events listed under `hooks.rootSessionsOnly` in
  `registry/manifest.yaml` are skipped when the payload carries `agent_id` or
  `agent_type`. Sub-agents therefore never summarize themselves.
- **Anti-bloat.** A repeated `(event, sessionId)` pair is a no-op, summaries shorter
  than 200 characters are rejected, and a session is journaled once.

The session-end handler stores a **caller-supplied** summary. It never invokes a model,
so ending a session cannot trigger another billable agent run.

A failing hook is always reported as data. Handler errors never abort the host session,
and the CLI exits `0` even on failure. Logs go to stderr so stdout carries exactly one
JSON object for the host to parse.

### Configuration

`uacp install-global` writes managed hook configuration for all three hosts:
`~/.copilot/hooks/universal-agent-control-plane.json`, a managed group inside
`~/.claude/settings.json`, and a managed group inside `~/.codex/hooks.json`. Install is
idempotent and preserves hooks you wrote yourself; `uacp uninstall-global` removes only
the managed entries.

The Claude `SessionEnd` handler is registered with `"async": true` because
`SessionEnd` hooks share a 1.5 second budget by default. Codex's `SessionEnd` handler is
registered with `"async": true` and an explicit `"timeout": 3` because Codex caps
`SessionEnd`/`Interrupt` handlers at 3 seconds by default (vs. 600 seconds elsewhere).
Unlike Claude and Copilot, Codex hook handlers take a single shell-quoted `command`
string rather than a `command`/`args` pair, so the installer quotes the Python
invocation per-platform (`subprocess.list2cmdline` on Windows, `shlex.join` elsewhere).

HTTP hooks pointed at `http://localhost` require `COPILOT_HOOK_ALLOW_LOCALHOST=1` on
Copilot, which is why the CLI surface is the default.

## Install once for every project

The global installer makes the canonical registry available to supported agents in every
workspace while leaving repository-level instructions available for project-specific
rules.

```powershell
# Preview destinations and conflicts; this performs no writes.
.\.venv\Scripts\uacp.exe install-global --dry-run

# Install global instructions, live skill links, and MCP configuration.
.\.venv\Scripts\uacp.exe install-global

# Reconcile managed links/configuration after adding or removing registry skills.
.\.venv\Scripts\uacp.exe sync-global

# Inspect the current installation.
.\.venv\Scripts\uacp.exe doctor

# Remove only UACP-managed files, links, blocks, and MCP entries.
.\.venv\Scripts\uacp.exe uninstall-global
```

The installer owns only these projections:

| Consumer | Managed user-scope projection |
| --- | --- |
| VS Code/Copilot instructions | `~/.copilot/instructions/uacp-global.instructions.md` |
| Claude instructions | Marked import block in `~/.claude/CLAUDE.md` |
| Codex instructions | Marked link block in `~/.codex/AGENTS.md` |
| VS Code MCP | Merged server entry in `%APPDATA%\Code\User\mcp.json` |
| Copilot Agent Host MCP | Merged server entry in `~/.copilot/mcp-config.json` |
| Codex MCP | Merged `[mcp_servers.universal-agent-control-plane]` table in `~/.codex/config.toml` |
| Portable skills | Live links under `~/.copilot/skills`, `~/.claude/skills`, `~/.agents/skills`, and `~/.codex/skills` |

On Windows, the live skill links use directory symbolic links when available and directory
junctions otherwise. They point to `registry/skills`, so editing a canonical `SKILL.md`
takes effect without copying it into every host directory.

Claude Code reads the canonical instruction file through its managed
`@uacp-registry/instructions/global.md` import. VS Code/Copilot and Codex each read a
small global instruction projection whose Markdown link targets the same canonical file
(Codex has no `@import` syntax, so its `AGENTS.md` block uses a plain relative link like
Copilot's). The installer never overwrites an existing skill directory that it does not
own and never replaces unrelated MCP servers or `config.toml` tables.

If the Claude CLI is installed, `install-global` registers the stdio server at user scope.
If it is absent, the install still configures Claude instructions and skills and returns
the exact `claude mcp add-json ... --scope user` command to run later.

### Precedence and project overrides

Global configuration supplies defaults; it does not remove native project customization.
Keep repository-specific behavior in the host-supported project files, such as:

- `.github/copilot-instructions.md`
- `.github/instructions/*.instructions.md`
- `AGENTS.md`
- `CLAUDE.md` and `.claude/rules/`
- project-local `.github/skills`, `.claude/skills`, or `.agents/skills`

Project files should contain only rules specific to that repository. Avoid copying the
global instruction set into each project.

## Contributing and support

Contributions are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md), follow the
[Code of Conduct](CODE_OF_CONDUCT.md), and review the [Security Policy](SECURITY.md)
before reporting a vulnerability.

- Use [GitHub Issues](https://github.com/Alan-VZ/universal-agent-control-plane/issues)
  for reproducible bugs and focused feature requests.
- Use pull requests for reviewed changes; the CI workflow runs the supported Python
  3.10, 3.12, and 3.13 test matrix on both Ubuntu and Windows automatically.
- See [GitHub Actions testing](docs/GITHUB_ACTIONS_TESTING.md) for verified cloud
  access, manual runs, authorization, and the separate Windows deployment-test plan.
- See [CHANGELOG.md](CHANGELOG.md) for release history.

## Definition of done for the first release

- One canonical registry can be consumed by current VS Code/Copilot, Claude Code, and
  Codex CLI.
- Effective instructions and skills can be explained before installation.
- Standard MCP discovery works for tools, prompts, and resources.
- Installation is idempotent and supports dry-run, status, sync, and managed-only rollback.
- Mutating actions are authenticated, authorized, validated, and audited.
- Contract and security tests cover implemented surfaces, while host-specific
  Copilot, Claude, and Codex evidence is recorded separately by feature.

## References

- [VS Code: custom instructions](https://code.visualstudio.com/docs/agent-customization/custom-instructions)
- [VS Code: Agent Skills](https://code.visualstudio.com/docs/agent-customization/agent-skills)
- [VS Code: MCP servers](https://code.visualstudio.com/docs/agent-customization/mcp-servers)
- [Perplexity MCP server](https://github.com/perplexityai/modelcontextprotocol)
- [Playwright MCP server](https://github.com/microsoft/playwright-mcp)
- [Firecrawl MCP server](https://github.com/firecrawl/firecrawl-mcp-server)
- [Higgsfield MCP documentation](https://higgsfield.ai/creator-hub/help-center/integrations/what-is-higgsfield-mcp)
- [Chrome DevTools MCP server](https://github.com/ChromeDevTools/chrome-devtools-mcp)
- [Claude Code: MCP](https://code.claude.com/docs/en/mcp)
- [Claude Code: persistent instructions](https://code.claude.com/docs/en/memory)
- [Anthropic: Agent Skills](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)
- [MCP specification: tools](https://modelcontextprotocol.io/specification/2025-06-18/server/tools)
- [MCP specification: resources](https://modelcontextprotocol.io/specification/2025-06-18/server/resources)
- [MCP specification: prompts](https://modelcontextprotocol.io/specification/2025-06-18/server/prompts)
- [MCP specification: transports](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports)
- [MCP security best practices](https://modelcontextprotocol.io/specification/latest/basic/security_best_practices)

## Summary

Universal Agent Control Plane is one canonical registry for the guidance your agents
share. It combines the pieces a multi-host agent setup normally duplicates by hand:

- canonical instructions, Agent Skills, and prompt templates
- deterministic resolution with documented precedence
- native MCP delivery over stdio and Streamable HTTP
- a REST compatibility gateway for clients that cannot speak MCP
- a global installer that projects one source of truth into every host scope
- universal lifecycle hooks normalized across host dialects
- namespaced state with append-only, source-hashed audit records

You author guidance once and validate it once, and each host receives it through the
mechanism that host actually supports — without pretending every host has identical
semantics.

## License

This project is licensed under the **MIT License**. See the [LICENSE](LICENSE) file for details.

Copyright © 2026 Alan Van Zandt

You are free to use, modify, and distribute this software in accordance with the terms of the MIT License.
