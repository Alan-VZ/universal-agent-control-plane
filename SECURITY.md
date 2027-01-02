# Security Policy

[Development preflight](docs/ENVIRONMENT.md) checks local paths. Register only trusted disjoint roots. File presence grants no execution rights.

<a href="README.md"><img align="right" src="docs/uacp-logo.png" width="64" alt="UACP home"></a>

## Supported versions

Local Beta 1 is for single-user stdio evaluation. Keep the HTTP gateway private.
Windows service deployment and generated component activation remain outside the beta.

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

Native authority development code adds a separate service-owned record store and
Windows-token-authenticated submission, reviewer and validator pipes. Its
protection depends on explicitly provisioned service/account/code/storage ACLs;
that deployment has not been performed or accepted. Synthetic SID tests do not
establish native security. The service never imports generated runners and still
refuses positive approval. Static inventory/syntax evidence is not a scanner,
runtime attestation or execution permission. See the
[explicit deployment plan](docs/UACP_AUTHORITY_DEPLOYMENT.md).

Windows preflight selects a fixed-ancestor policy only for exact paths `C:\`,
`C:\Program Files` and `C:\ProgramData`. TrustedInstaller ownership is allowed
only on the first two; `C:\ProgramData` retains the SYSTEM/Administrators
owner/controller policy. TrustedInstaller is not a UACP application writer:
its captured direct Full-Control ACE is allowed only on `C:\Program Files`,
while TrustedInstaller ownership and dangerous write/control ACEs remain
unauthorized on UACP-owned paths.
Unexpected owners or dangerous grants, reparse points, NULL DACLs and unsupported
ACL entries remain refusal conditions. This path-specific check does not change
any Windows system ACL.

ToolGateway handlers are host-registered code. Callers select allowed tools and
credentials, and host implementations remain responsible for permissions. Gateway
limits, replay controls and SQLite records do not create a sandbox or guarantee
rollback.
