# Release verification and lessons learned

[Return to README](../README.md) · [Zero-overage policy](AGENT_COST_CONTROLS.md)

Start with the [current task and activity record](DEVELOPMENT_PLAN.md).

## Preserve the plan

The [original Windows acceptance proposal](UACP_WINDOWS_ACCEPTANCE_PROPOSAL.md)
was recovered from [the saved checkout](https://github.com/Alan-VZ/universal-agent-control-plane/blob/e8184dfac6e5555349000ba9c647c21f2c07ba25/docs/UACP_WINDOWS_ACCEPTANCE_PROPOSAL.md).
Its Git blob is `2e7f6230b39da4f1f1ef75cd1b3dfa81eb67a059`. The proposal records
intent. Use the [operational guide](UACP_WINDOWS_ACCEPTANCE.md) for current
procedures and the [integration contract](UACP_UMBILICAL.md) for client boundaries.

Lesson learned: a successful merge can omit a plan that exists only on a saved
branch. Before editing, identify the owner, original plan revision and success
criteria. Before merging, compare each requirement with the evidence. Record any
deviation, reason, owner decision and replacement document. Retain the original.
Missing evidence stays open. Never infer approval from a checked box.

Original SHA-256 with LF line endings: `47edd1e6f377312a3f45033edce640639c0c107747ea64a71c5afa196e2c1c56`.

## Two tests for the same source

Record the exact source SHA and environment for each row. Keep separate results
when a client and a native runner exercise different installations.

| Requirement | Evidence needed | Current local result |
| --- | --- | --- |
| Playpen adapter and MCP discovery | Two clean connections, tool counts and health | Passed, 26 tools each time |
| Shared instructions | Resolve the default profile through Playpen | Passed, $0 rule returned |
| SQLite restart | Store a disposable key, restart, retrieve the same value | Passed |
| P01–P04 deployment, identities, storage and protection | Disposable runner records and identity checks | Not exercised |
| P05–P08 IPC, server identity, validator and disabled operations | Native assertions and service records | Not exercised |
| N01–N03 recovery, cancellation and replay | Controlled native evidence | Not exercised |
| C01–C03 cleanup | Service exits, probe exits and resource inventory | Not exercised |

The Playpen check used its Python environment and RemoteTool adapter, a temporary
data root, and the checkout's stdio server. It did not use an LLM or change the
installed client. For a repeat, use system_health, registry_validate and
registry_resolve on each connection. Use state_put with a disposable namespace
and state_get after a restart against the same temporary directory. Close both
connections. Do not send private data to a hosted tool.

A native run requires separate authorization, verified zero overage, the
workflow's approved review branch, exact source pin and passing ordinary CI.
Record the run URL, all 50 outcomes and cleanup evidence. No local result
substitutes for those assertions. Do not provision services on a personal laptop.

## Documentation sign-off for every change

| Inspect | Required evidence for this change |
| --- | --- |
| Scope and history | Original proposal retained, current procedure linked, open requirements above |
| Entry points | README and changelog state the zero default. Compare with the MCP tool description and tests. |
| Setup and reference | Review cost guide, external server guide, tool reference and default profile. Verify missing configuration blocks dispatch. |
| Security, diagrams and installation | No new authority, transport, trust boundary or installation step. Existing diagrams and access rules remain applicable. |
| Operations | Handoff and Windows guide link to this record. Record outstanding tests explicitly. |
| Publication | Check changed Markdown links and examples, compare local and remote file hashes, distinguish branch, main, deployed and installed versions. |

For each future change, replace the example evidence with actual results in the
PR or handoff. List unchanged categories and reasons, blockers and the reviewer.
Do not mark documentation complete from a general statement alone.
