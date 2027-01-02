# Changelog

Unreleased — [project environment checks](docs/ENVIRONMENT.md) for local development, Git hooks and opt-in stdio project discovery.

## Development planning (unreleased)

Record VS Code verification, clarify the shared included-use limit and prioritize direct Firecrawl verification.

Clarify the difference between promotional Perplexity API credits and purchased funds.

Keep only UACP in the VS Code workspace configuration. External MCP providers
are optional user integrations. Remove interactive API key prompts.

Number the safeguards and consolidation scope. Clarify host identity and persistent tool inventory.

Add Copilot restart instructions and document planned automatic tool admission,
equal access and safe retirement. Runtime gates remain unchanged.

Document proposed shared discovery and approval rules. Runtime behavior is unchanged.

Move detailed setup and architecture notes into the [technical guide](GUIDE.md).

Specify search, security checks and efficiency comparisons for future shared tools.

Lead the README with benefits and quick links. Record SQLite tool reuse as planned work.

Allow small, verified [quick wins](docs/WORKFLOW.md#quick-wins) during planned work.

Require local staged plan updates, preserve failure history and move finished
work to the [completion register](docs/COMPLETED.md). See [workflow](docs/WORKFLOW.md).

Reconstructed the original [release plan](docs/DEVELOPMENT_PLAN.md), separated
future enhancements and added a PR check for task history and evidence.

## Consolidation fixes (unreleased)

- Check the built wheel version and hash before offline installation.
- Reject linked candidate entries and clean incomplete quarantine copies.
- Preserve failed local beta diagnostics. Use a shared cost ceiling and deadline.

## Agent cost controls (unreleased)

Added shared stop rules and [paid tool limits](docs/AGENT_COST_CONTROLS.md).
The built-in Perplexity tool now defaults to zero attempts. The shared allowance
is $0 above the existing subscription. Added a verification checklist and
restored the historical Windows proposal from the saved branch.

<a href="README.md"><img align="right" src="docs/uacp-logo.png" width="64" alt="UACP home"></a>

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0-beta.1]

Local stdio source preview for one trusted user. Windows service deployment
remains blocked. Generated approval, activation and execution stay disabled.

### Integration

- Add the optional Perplexity answer tool with mocked provider tests.
- Reject recursive quarantine copies and mixed-case directory aliases. Revoke
  all active records for a candidate and skip validation jobs from old policies.
- Check future grants and descendant writes. Bound retries for missing or busy
  pipe opens to two seconds before any request is sent.

### MCP discovery

- Document Glama Inspector setup. Empty or whitespace-only registry and data
  overrides now use the same defaults as omitted variables. Set an explicit
  dot if you intentionally want the current working directory.

- Add namespace-scoped key metadata with `state_list` and optional declarative
  skill contracts with `skill_describe`.

- Add read-only version, health, capability and profile discovery tools.
- Describe lifecycle and Authority inputs and correct retry hints for mutations.

### Changed

- Cache controlled Authority scheduling plans by file identity and reopen them
  only after replacement, so the test host never continuously holds the
  publication destination during N01/N02 trace callbacks.
- Retain one controlled Windows Authority trace stream across listener callbacks.
  Verify its shutdown receipt, collect trace/descriptor/receipt evidence
  independently, and retain the source scratch root when collection is incomplete.

- Configure the P06 fake endpoint's exact consumer process/token query grants
  under its owned `other` identity, after descriptor readback and before
  readiness, without coordinator access to the fixture token DACL.
- Capture private-file integrity during the controlled SQLite fixture with
  shared read-only mapped views, and preserve blocked acceptance outcomes
  without making them eligible.
- Run Windows acceptance service-identity fixtures in verified service hosts
  rather than duplicating service tokens; retain startup exit witnesses and
  preserve completed assertion and launch-error evidence.
- Added an opt-in, payload-free initial-submission and shutdown diagnostic to
  the Windows Authority service; response-timeout cause remains unestablished.
- Bounded Windows acceptance service shutdown and retained run-owned resources
  when service or child process exit cannot be confirmed.
- Granted configured Authority pipe clients `FILE_READ_ATTRIBUTES` while
  preserving their existing client request mask. Full native acceptance is
  still pending.
- Renamed the `orchestrate` MCP tool to `orchestration_route` for naming
  consistency with the other domain-prefixed tools (`registry_*`, `state_*`,
  `skill_run`, `hook_*`). The `POST /orchestrate` REST route is unaffected.
- Documented every MCP tool parameter with an explicit `description` (and,
  where applicable, length/range constraints) instead of relying on the
  function docstring alone, so clients can discover valid inputs directly
  from `tools/list`.
- Added MCP `ToolAnnotations` (`readOnlyHint`, `destructiveHint`,
  `idempotentHint`, `openWorldHint`) to every tool so callers can tell reads
  from writes, and reversible upserts from destructive-in-effect
  overwrites, without parsing prose.
- Expanded every tool docstring to state when to use it, when to prefer a
  sibling tool instead, side effects, failure behavior, and the meaning of
  its response fields.
- Replaced generic MCP output annotations with concrete Pydantic response
  envelopes for validation, profile resolution, skill execution, routing,
  hooks, journals, and state reads/writes. Skill-specific result fields remain
  explicitly extensible.
- Preserved the configured virtual-environment launcher path in the global
  installer instead of resolving POSIX symlinks to the system interpreter.

### Added

- Portable `video-understanding` skill for multimodal video evidence, optional
  local FFmpeg frame sampling and faster-whisper audio transcription, VSR
  lip-reading integration guidance, and user-selected language translation.
  Models and external providers remain separately provisioned and permissioned.
- Portable `video-transcripts` skill and default instruction routing for
  transcript-grounded YouTube research using available host tools, with
  source attribution and explicit missing-caption handling.
- Global installer support for OpenAI Codex CLI, on par with VS Code/Copilot and
  Claude Code: a managed `~/.codex/AGENTS.md` instructions block, a merged
  `[mcp_servers.universal-agent-control-plane]` table in `~/.codex/config.toml`
  (written/removed with a small dependency-free TOML upsert helper), live skill
  links under `~/.codex/skills/`, and a merged `~/.codex/hooks.json` hook group.
  Codex uses the same PascalCase lifecycle event names as Claude Code, so no
  changes were needed to hook event normalization; unlike Claude, Codex hook
  handlers take a single shell-quoted `command` string, which the installer
  builds with `subprocess.list2cmdline` on Windows and `shlex.join` elsewhere.
- Workspace MCP configuration for the official Perplexity, Playwright, Firecrawl,
  Higgsfield, and Chrome DevTools servers, with secrets collected through VS Code input
  variables instead of committed credentials.
- A detailed external MCP operations guide covering prerequisites, authentication,
  capabilities, verification, security, billing, alternatives, and troubleshooting.
- Universal lifecycle hooks: one canonical event set (`session_start`, `session_end`,
  `user_prompt`, tool-use, sub-agent, and notification events) normalized across the
  GitHub Copilot, Claude Code, and Codex CLI hook dialects.
- Hook delivery on three surfaces: the `uacp hook <event>` CLI command, `GET /hooks`
  and `POST /hooks/{event}` REST routes, and the `hook_list`, `hook_emit`, and
  `journal_recent` MCP tools.
- Session journal with anti-recursion (sub-agents never summarize themselves) and
  anti-bloat rules (duplicate events suppressed, short summaries rejected).
- Managed hook configuration written for all three hosts by `uacp install-global`,
  removed again by `uacp uninstall-global` without touching user-authored hooks.
- Public repository community health files and GitHub templates.
- GitHub Actions test matrix and Dependabot configuration.
- GitHub Actions now tests Python 3.10-3.13 on both Ubuntu and Windows.
- GitHub-renderable architecture diagram embedded in the README.

### Security

- Skill and hook handler executions are now audited with a SHA-256 hash of the runner
  source that actually ran, closing a time-of-check/time-of-use gap where hot-reloading
  could execute code other than the module validated at allow-list time.
- Skill execution is now recorded in the audit table at all; previously only state
  writes and hook events were audited.

### Fixed

- Clear idle pipe worker stop requests on exit and balance listener I/O leases
  on cleanup failures and retirement timeouts. Reject malformed storage replies
  before deciding whether to retry.
- Bound Windows Authority overlapped-I/O cancellation without closing a pipe
  handle, event, `OVERLAPPED` structure or native buffer while I/O is still
  pending. Preserve the original timeout/cancellation cause and continue
  processing the next connection after connection-local deadlines. Use one
  deferred closer established before native I/O, preserve fatal errors, and
  distinguish unconfirmed deferred closure from completed handle closure.
  Cancel failed waits, keep unresolved native objects alive during shutdown,
  and use deferred retirement for the acceptance fake server and ordinary
  credentialed probes as well.
- Contain Authority SQLite request failures as sanitized protocol refusals, so
  normal transaction rollback occurs without unnecessarily stopping all
  listener threads, and remove the owned inventory left by a rolled-back
  submission. Keep authentication, identity-cleanup and unrelated native
  integrity failures fatal. Preserve the explicit storage-refusal code so the
  Validator can make a small bounded, stop-aware attempt to recover the same
  rolled-back claim or evidence operation without replaying ambiguous failures.
  Keep SQLite's busy wait shorter than the unchanged five-second pipe response
  deadline so contention can return a protocol refusal with framing margin.
- Extend the opt-in, payload-free Authority P05 diagnostic across submission,
  reviewer and Validator stage events, and stop the bounded capture after the
  reviewer sequence or during failure cleanup.
- `orchestrate` now executes the target skill independently for each recipient (three
  separate runs for `broadcast`) instead of running it once and relabeling a single
  result for every recipient. The response reports `executions` keyed by recipient plus
  `succeeded`/`failed` lists, and one recipient's failure no longer prevents the others
  from executing.
- Corrected invalid JSON in the README client configuration example, where the `env`
  object was closed with `]`.
- Aligned README prose with the shipped `skill_run` tool name.
- Replaced the aspirational security baseline list with a status table separating
  implemented controls from planned ones.
- Scoped the multi-agent orchestration non-goal so it no longer contradicts the shipped
  single-step `orchestrate` routing primitive.
- Listed the hook and journal tools in the client configuration tool summary.
- Architecture diagram now shows the installer-to-registry link, the localhost trust
  boundary around the REST gateway, project override precedence, and a legend entry for
  every line style in use.
- Restored Python 3.10 compatibility for structured log timestamps.
- Made global installer tests use the active interpreter on clean CI runners.

## [0.1.0] - 2026-09-01

### Added

- Canonical registry for shared instructions, Agent Skills, and prompt templates.
- Native MCP server over stdio and Streamable HTTP.
- FastAPI REST compatibility gateway and OpenAPI documentation.
- Allow-listed skill execution with source modification hot-reloading.
- Namespaced SQLite state and structured rotating logs.
- Global installer for VS Code, Copilot Agent Host, Claude Code, and Agent Skills scopes.
- Dry-run, sync, doctor, conflict detection, and managed-only uninstall commands.
- Architecture documentation and automated tests.

[Unreleased]: https://github.com/Alan-VZ/universal-agent-control-plane/compare/v0.2.0-beta.1...integration/uacp-release
[0.2.0-beta.1]: https://github.com/Alan-VZ/universal-agent-control-plane/releases/tag/v0.2.0-beta.1
[0.1.0]: https://github.com/Alan-VZ/universal-agent-control-plane/tree/c770b26

## 2026-11-17 — Universal tool contracts

- Add host-independent ToolGateway/ToolSpec with schema validation, readiness, bounded execution,
  status/results, redaction hooks, optional SQLite records and conservative replay.
- Add GatewayMCPServer with explicit individual tool schemas/structured envelopes and persistent MCPConnection.
- Add jsonschema dependency; pin minimum supported MCP SDK to 2.3.0.
- Document Playpen integration, observed failure categories, timeout/auth/model limitations and upstream
  creator acknowledgements; update both architecture maps and diagram checks.
