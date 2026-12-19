# Security Policy

## Supported versions

This project is currently in alpha. Security fixes are applied to the latest code on the
`main` branch and the most recent release.

## Reporting a vulnerability

Do not open a public issue for a vulnerability.

Use GitHub's private vulnerability reporting feature on the repository's **Security**
tab. Include:

- the affected version or commit
- reproduction steps or a proof of concept
- the expected impact
- any suggested mitigation

You should receive an acknowledgement within seven days. A fix and disclosure timeline
will be coordinated based on severity and complexity.

## Security boundaries

The default stdio transport is local. The optional HTTP gateway binds to localhost and is
not hardened for untrusted networks. Do not expose it remotely without authentication,
authorization, TLS, origin validation, and appropriate network controls.

Skill runners are executable code. Review registry changes before installation and only
allow runners from trusted sources.

## Executable skill and tool boundaries

The current allow-listed runner mechanism validates runner references and records
source digests after loading/reloading. It does not provide pre-import approval,
per-client authorization, filesystem/network capability enforcement, or a process
sandbox.

Do not treat audit digests, source hashes, or MCP transport annotations as evidence
that untrusted code is contained. The planned [component lifecycle](docs/UACP_COMPONENT_LIFECYCLE.md)
defines immutable publication, approval, worker restrictions, revocation and
recovery; these controls are not implemented as a substitute for this boundary.

The generated-runner lifecycle slice is containment only. New approval,
publication and execution are unconditionally disabled through the shared store,
CLI, MCP, REST and direct worker entry point. Environment assertions and injected
restriction callbacks cannot enable execution. Submitted validation and historical
passing reports are unverified, not approval prerequisites. Existing records are
retained for inspection; they do not establish a protected authority or immutable
storage boundary. This does not stop workers already launched by older code,
undo their effects, or secure the unchanged allow-listed runner paths.

The authority record/validation core is service-internal development code.
Synthetic SID fixtures exercise ownership, exact-content evidence, single-use
jobs and reviewer challenges; they do not authenticate a real Windows caller or
protect storage. Static parsing is not scanner execution or runtime attestation.
Positive approval remains disabled. Native transport and protected service
deployment are still required before treating these records as a trust boundary.

ToolGateway handlers are host-registered code. Callers select allowed tools and
credentials, and host implementations remain responsible for permissions. Gateway
limits, replay controls and SQLite records do not create a sandbox or guarantee
rollback.
