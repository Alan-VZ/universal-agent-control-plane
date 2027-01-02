# Shared project environment

[Plan](DEVELOPMENT_PLAN.md#shared-environment-roadmap) · [Workflow](WORKFLOW.md)

Start in the primary Git checkout. Every local developer, terminal and agent
uses the same launcher. Confirm the root, branch and assigned task first.

| Activity | Source of truth |
| --- | --- |
| Interpreter, dependencies, source and tool files | [pyproject.toml](../pyproject.toml) |
| Profiles, instructions, skills, prompts and runners | [registry manifest](../registry/manifest.yaml) |
| Local persistent state | Project .data directory |
| Work, handoffs and exceptions | [Development plan](DEVELOPMENT_PLAN.md) |

## Local development

For a new checkout only, follow [setup](../CONTRIBUTING.md#development-setup).
Never repair a failing check by installing into user or global Python.

~~~powershell
$py = ".\.venv\Scripts\python.exe"
& $py -I -B scripts/project.py check
if ($LASTEXITCODE) { throw "Stop and record the mismatch" }
& $py -I -B scripts/project.py plan --base origin/main
& $py -I -B scripts/project.py test tests/test_project_environment.py
~~~

On POSIX use `./.venv/bin/python -I -B scripts/project.py check`.
Use the same prefix for every action. Isolation ignores user packages and
PYTHONPATH. The launcher checks Python 3.13, editable source, declared paths
and direct runtime/dev dependencies before dispatch. It never installs.
Each launcher test uses private scratch state. Failed runs retain their directory and exit code.
On failure record the task, actual path and error. Check the selected checkout
and environment before authorizing any repair. Keep local permission-changing
tests off the workstation. Hosted CI uses its own version matrix.
Historical reports, tagged beta setup and native acceptance recipes describe
their own environments. They are not local development commands.

## Connect a local MCP host

Use the absolute project interpreter as the stdio command and pass
`-I`, `-B`, the absolute `scripts/project.py` path and `mcp` as separate
arguments. The launcher anchors the server to its own checkout, even when a
host starts elsewhere. Use `probe` instead of `mcp` for disposable state.
After restarting each host compare system_version, system_health,
system_capabilities and environment_status with the local check. Confirm the
configured absolute paths separately. Log the host and result against ENV07.
An already running process keeps its old code. Standard package entry points
and arbitrary shell commands can bypass this launcher. Guidance alone cannot
enforce another host's choices.

## Additional projects

Only the operator registers a trusted project at startup. Append one argument
per project, for example `demo=C:/Projects/demo`. Use disjoint roots.
Declare existing files in that project's pyproject.toml.

~~~toml
[tool.uacp.environment.tools]
check = "scripts/check.py"
~~~

Call environment_status with project set to demo. The default ID is uacp.
External files_verified means the declared tool files exist within that root.
It does not certify another runtime, security, credentials or execution rights.
No external program runs. Only register trusted local directories. This check
is not a sandbox against concurrent file replacement. Remove a registration
by omitting its argument on restart. Keep the files.

A future Omniscient Traffic Controller can index these declarations in SQLite.
The registry manifest remains authoritative until a verified migration.
