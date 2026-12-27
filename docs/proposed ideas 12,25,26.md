# UACP — Proposed ideas

**Date:** December 25, 2026  
**Status:** Discussion and planning proposal; not an implementation claim.

## Objective

The recommendations reviewed today are valuable, but UACP should not simply become a collection of MCP tools. It should become the infrastructure that enables different AI agents to discover, share, validate, and safely execute capabilities.

## Assessment of the proposed ideas

| Recommendation | Assessment | Priority |
| --- | --- | --- |
| Documents, email, and work applications | Connect the knowledge sources agents actually need. Make integrations optional, scoped, and permission-controlled; reuse host-provided connections where appropriate. | Medium |
| Sandboxed code and data analysis | Essential for independent agents. Support isolated Python/data processing for spreadsheets, calculations, charts, and reports, with restricted filesystem, network, credentials, and resource access. | Critical |
| Security controls | Complete the Authority/Validator and execution isolation work. Address HTTP authentication, Origin validation, per-client authorization, and execution boundaries before deployment outside localhost. | Critical |
| Ready-to-run skills | Add practical reusable skills, particularly automatic skill discovery and development. Examples include document research, spreadsheet analysis, meeting preparation, and GitHub issue triage. | High |
| Reproducible dependencies | Review and pin exact dependency and MCP server versions; verify sources, record upstream authors and licensing terms, and preserve notices. | High |
| Multi-agent orchestration | More important to the long-term vision than the original recommendations suggest; implement actual delegation and coordinated task state after the security foundation is ready. | High |

## What UACP already has

As of this review, the checked-in main branch offers a canonical instruction and skill registry, native installation, MCP delivery, shared SQLite state, hooks, and allow-listed skill execution. Its VS Code configuration already includes Perplexity and Firecrawl for research, Playwright and Chrome DevTools for browser work, and Higgsfield for media generation. Do not add redundant integrations without a demonstrated capability gap.

- **ToolGateway:** Typed tool contracts, argument and output validation, readiness, execution records, deadlines, concurrency and size limits, and restricted replay. A Python handler can continue after a timeout; this is not a process sandbox or a complete authorization layer. See [ToolGateway documentation](tool-gateway.md).
- **Authority and Validator:** Development work for separate trusted identity, review and validation, and skill security is present in [PR #20](https://github.com/Alan-VZ/universal-agent-control-plane/pull/20) and [PR #21](https://github.com/Alan-VZ/universal-agent-control-plane/pull/21). Deployment and acceptance gates remain; do not mistake development code for operational approval or activation.
- **Video understanding:** [PR #22](https://github.com/Alan-VZ/universal-agent-control-plane/pull/22) contains transcript, visual analysis, lip-reading, and translation workflows. Models and providers require separate provisioning and live verification. Third-party credits and licensing are recorded on that PR's branch.
- **Orchestration:** The current orchestration_route function runs an allow-listed skill independently per recipient. It does not yet delegate work between autonomous agents, negotiate tasks, or coordinate shared execution.
- **Security:** The existing README identifies HTTP authentication, Origin validation, per-client authorization, and legacy runner execution limits as outstanding. ToolGateway has its own narrower protections. Keep the current gateway local-only until the relevant controls are implemented and verified.

## Proposed target architecture

This is a target architecture, not an assertion that all components are implemented.

```mermaid
flowchart TD
    H[Agent hosts: Copilot, Claude, Codex, LM Studio] <--> U[Universal Agent Control Plane]
    subgraph Control plane capabilities
      U --- C[Agent coordination]
      U --- M[Shared context and memory]
      U --- D[Capability discovery]
      U --- S[Automatic skill management]
      U --- A[Security and approval]
      U --- E[Execution monitoring]
    end
    U <--> X[Sandboxed execution]
    U <--> K[Knowledge sources]
    U <--> V[Multimodal tools]
    U <--> P[External MCP servers]
    U <--> L[Local AI models]
    U <--> R[Reusable skills]
```

The control plane coordinates capabilities across host-native agents rather than replacing the host's existing tool and approval mechanisms. The attached capabilities remain independently permissioned and may be local, offline, or explicitly authorized external services.

## Recommended development sequence

1. Reconcile and validate the three outstanding pull requests (#20, #21, and #22); avoid claiming completion until their acceptance evidence supports it.
2. Complete Authority, Validator, and execution isolation. Establish enforceable authorization and read/write scopes, protected approval, sandbox boundaries, resource limits, and audit records.
3. Establish a unified, discoverable capability catalog covering instructions, skills, model capabilities, tools, prerequisites, versions, permissions, and provenance.
4. Implement persistent shared task state and genuine agent-to-agent delegation with accountable task ownership, handoffs, cancellation, and recoverable execution.
5. Enable automatic skill discovery, creation, testing, review, and approved publication.
6. Expand external integrations according to real agent needs rather than maximizing the number of connected services.

## Automatic skill development — strategic opportunity

When an agent encounters a task it cannot perform, it should be able to:

1. Identify the missing capability and check the existing catalog first.
2. Search for an existing solution, including its source, authors, license, version, prerequisites, and security risks.
3. Propose a candidate skill or create one in quarantine, without automatically trusting or executing retrieved content.
4. Submit it for validation, security review, and controlled testing in an isolated environment.
5. Require authorized approval for publication or activation; pin the approved artifact and preserve attribution.
6. Make the approved skill discoverable by compatible agents and monitor its execution, failures, and revocation status.

This closed-loop capability development process would make UACP considerably more valuable than just an MCP server. It would become extensible agent infrastructure.

## References and scope

- [UACP README and security baseline](../README.md)
- [Registry manifest](../registry/manifest.yaml)
- [Checked-in VS Code MCP configuration](../.vscode/mcp.json)
- [External MCP server operations guide](external-mcp-servers.md)
- [ToolGateway execution and transport](tool-gateway.md)
- [Current orchestration implementation](../src/universal_agent_control_plane/orchestration.py)

The assessment is based on the documented capabilities and focused source inspection of the repository and open development branches, not a full security or licensing audit. Proposed capabilities are planning items and do not by themselves authorize code execution, deployment, installation, credential access, or changes in production.
