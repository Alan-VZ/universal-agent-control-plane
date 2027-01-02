# Local Beta release checklist

<a href="../README.md"><img align="right" src="uacp-logo.png" width="64" alt="UACP home"></a>

Start with the [Windows installation guide](LOCAL_BETA_QUICKSTART.md).
See [project status and resumption steps](PROJECT_HANDOFF.md) for remaining blockers.

Local Beta 1 is a source prerelease for one trusted user,
one workstation, a local SQLite store and a client launching UACP over stdio.
The initial target is VS Code on Windows 11. HTTP serving, shared accounts,
remote administration and generated operations are outside this release.
Outbound model calls follow the client’s provider and data policies.

Use the [development plan](DEVELOPMENT_PLAN.md) for work order. This checklist records release evidence.

## Platform and installation matrix

| Target | Installation | Evidence and support boundary |
| --- | --- | --- |
| Windows 11, Python 3.12, VS Code | Install the candidate wheel in a fresh virtual environment. Configure the absolute path to its universal-agent-control-plane executable. | Proposed first supported configuration. Desktop installation and recovery still need verification. |
| Windows and Ubuntu, Python 3.10, 3.12, 3.13 | CI uses isolated matrix builds. Local developers use [Python 3.13](ENVIRONMENT.md). | Development and ordinary CI targets. Hosted Windows testing does not certify Windows 11 Home. |
| Python 3.11, other Python versions, macOS and other clients | Development evaluation only within package requirements | No release claim until the same installation and recovery checks pass. |
| Windows service deployment | Dedicated disposable Windows acceptance workflow | Separate deployment gate. Never provision services as part of a stdio smoke test. |

## Public-facing quality review

- [x] Verify all 50 distinct README destinations, including 27 local targets.
- [x] Confirm GitHub loads the three badges and the architecture PNG.
- [x] Check the embedded map at 390, 768 and 1440 pixel viewport widths.
- [x] Resolve Markdown warnings across 25 tracked files with markdownlint-cli 0.47.0.
- [x] Remove obsolete README status and test counts.
- [x] Verify [clean Windows installation and restart](https://github.com/Alan-VZ/universal-agent-control-plane/actions/runs/51618824445).
- [x] Test [Glama Inspector](GLAMA_INSPECTOR.md) with public examples.
- [x] Review README navigation and update the repository description and eight topics.
- [x] Verify the published [Local Beta 1](https://github.com/Alan-VZ/universal-agent-control-plane/releases/tag/v0.2.0-beta.1)
  tag points to the tested commit `d69be88ae217b5983e44f048f98cb4fcadf70f04`.

The Windows Server 2025 runner used Python 3.13 and listed 26 tools on both starts.
Registry validation, health and SQLite persistence passed. Windows 11 desktop checks remain open.

## Full release acceptance criteria

Use a clean profile with disposable data. Record the exact revision, artifact
digest, dependency versions, platform and evidence for each result. A missing,
blocked or unexplained result leaves the corresponding gate open.

- [ ] All six ordinary CI jobs pass on the integrated candidate. Review skips and verify source pins.
- [ ] Install the wheel without a source checkout. Start from VS Code over stdio, initialize, enumerate
  tools and confirm no HTTP listener is needed.
- [ ] Discover a profile and skill, run a trusted fixture, write and list namespaced state, restart and
  verify the value. Confirm another namespace remains unchanged.
- [ ] Reject invalid paths, unknown skills and oversized data without unintended writes. Confirm
  generated operations stay disabled. Inspect audit output for expected events and accidental disclosure.
- [ ] Preview configuration, back it up and apply only reviewed changes. Restore prior configuration and
  SQLite data after an upgrade and uninstall without losing user files.
- [ ] Verify normal shutdown and interrupted startup. Account for temporary artifacts, preserve necessary
  failure evidence and leave no unexpected processes.

## Production release decision

- [ ] Repeat the beta checks against the final packaged build. Resolve release-blocking defects and
  review outstanding security risks and support limits.
- [ ] Before promoting the Windows review branch to main, require full native acceptance on its exact
  integrated revision. Require 50 passes, zero failures or blocked assertions, validated evidence and
  verified cleanup. A diagnostic-only success cannot substitute for normal operation.
- [ ] Publish the version, checksums, supported configuration, known limitations, recovery procedure and
  issue-reporting instructions. Record the release decision and retain the previous working build.

## HTTP route audit

Run `.\.venv\Scripts\python.exe -I -B scripts/project.py test -q -s tests/test_http_boundary.py` in the development
environment. The launcher test intercepts server startup. The route test uses
in-process requests and replaces REST and documentation handlers with inert
responses to avoid executing tools. It measures checks before handler dispatch.

| Surface | Observed locally with MCP 2.3.0 and FastAPI 0.141.1 |
| --- | --- |
| Supplied launcher | Accepted the default and three loopback names or addresses. Rejected both wildcard addresses, a nonlocal IPv4 address and an external hostname. |
| /mcp | Local POST ping succeeded. Unexpected Host and Origin were each rejected for POST, GET and DELETE. |
| 19 REST operations and four documentation routes including HEAD | All 27 method/path pairs reached the stand-in with normal headers, an unexpected Host, and an unexpected Origin tested separately. |

The audit does not exercise a live socket, firewall, browser or external proxy.
Loopback limits network reachability. It does not authenticate local callers.
Keep HTTP outside the production scope. Before considering broader use, enforce
Host and Origin checks across the app, authenticate callers, authorize operations,
protect transport and test refusal paths.

## Development branch verification

Use the [local check](LOCAL_BETA_QUICKSTART.md) and review retained diagnostics
after a failed run. Confirm the [agent budget instructions](AGENT_COST_CONTROLS.md)
before enabling paid tools. The published Beta 1 tag remains unchanged.
