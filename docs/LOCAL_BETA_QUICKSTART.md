# Local Beta quick start for Windows

<a href="../README.md"><img align="right" src="uacp-logo.png" width="64" alt="UACP home"></a>

Try UACP in a separate folder with its own SQLite database. Local Beta 1 is a
source build for evaluation. It does not replace your current MCP
installation. No administrator rights, model keys, Windows services or HTTP
listener are needed for the checks below.

## 1. Install a separate copy

Use PowerShell with Git and Python 3.13 installed. Internet access is needed
for the clone and dependencies. Stop if a command fails. Choose a fresh folder
if `UACP-Local-Beta` already exists.

```powershell
Set-Location $HOME
if (Test-Path -LiteralPath .\UACP-Local-Beta) { throw "Choose a new folder first." }
git clone --single-branch --branch v0.2.0-beta.1 https://github.com/Alan-VZ/universal-agent-control-plane.git UACP-Local-Beta
if ($LASTEXITCODE) { throw "Clone failed" }
Set-Location .\UACP-Local-Beta
git rev-parse HEAD
py -3.13 -m venv .venv
if ($LASTEXITCODE) { throw "Virtual environment creation failed" }
.\.venv\Scripts\python.exe -m pip install -e .
if ($LASTEXITCODE) { throw "Installation failed" }
.\.venv\Scripts\python.exe -m pip check
```

Save the revision printed by Git. The tag selects a fixed snapshot. A detached HEAD message is expected.
Expect `No broken requirements found.` Using the virtual environment's
executable directly avoids changing PowerShell execution policy.

## 2. Check the registry

Run these commands in the same PowerShell window. They point this session
at the new copy even if another installation set environment variables.

```powershell
$env:UACP_REGISTRY_ROOT = Join-Path $PWD.Path 'registry'
$env:UACP_DATA_DIR = Join-Path $PWD.Path '.data'
$env:PYTHONPATH = Join-Path $PWD.Path 'src'
.\.venv\Scripts\python.exe -c "from universal_agent_control_plane.server import registry; print(registry.validate())"
```

Expect `{'valid': True, 'errors': []}`. If validation fails, check the working
folder and confirm `registry\manifest.yaml` exists before continuing.

For a local smoke test without a chat provider, run this from the clone:

```powershell
.\.venv\Scripts\python.exe scripts/check_local_beta.py
```

The script starts the server twice with temporary data. Expect two tool counts
and four passed checks, including a read after restart.

On the development branch, successful checks remove their disposable data.
Failure or timeout prints the retained temporary directory on stderr. Keep
its databases, bounded stage log (`check.log`) and `failure.json` private. The manifest
records the exception type and timeout only. After reviewing it, remove
only the reported directory once the test processes have exited.
The original Beta 1 tag predates this retention change.

## 3. Connect VS Code

1. Open the new **UACP-Local-Beta** folder in its own VS Code window.
2. Review [the workspace MCP configuration](../.vscode/mcp.json). The
   `universal-agent-control-plane` entry should launch the workspace's
   `.venv\Scripts\python.exe` over stdio. Leave third-party servers stopped.
3. In the MCP server controls, select the **workspace** entry and start it.
   Confirm the displayed path points to this clone. If a user-level server
   has the same name, verify which instance you are using before writing data.
   See [VS Code's MCP guide](https://code.visualstudio.com/docs/agent-customization/mcp-servers).
4. Inspect the tools. The combined source at `a92286e` advertised **26**.
   A host may filter disabled tools. No global installer is needed.

## 4. Verify that state survives a restart

Use the tool names and arguments below in your MCP client. Use disposable
data only. If you use an AI chat to invoke tools, that client may send the
conversation and tool results to its provider.

| Order | Tool | Arguments | Expected result |
| --- | --- | --- | --- |
| 1 | `registry_validate` | `{}` | Valid with no errors |
| 2 | `system_health` | `{}` | Healthy local checks. Authority can be `not_checked`. |
| 3 | `state_put` | `{"namespace":"demo","key":"phase","value":"review"}` | Saves or replaces this demo key |
| 4 | Stop and restart the workspace server | | Same executable and data folder |
| 5 | `state_get` | `{"namespace":"demo","key":"phase"}` | Value equals `review` |

If the value is missing, compare the server's workspace and data paths
before writing again. If a terminal launch appears idle, the stdio server
may simply be waiting for a client. Stop that manual instance with Ctrl+C.

## Stop or remove the trial

Stop the workspace server and close the trial window and PowerShell session.
Your original setup remains separate. Keep the trial folder if you want to
retain its state. Before removing the trial, back up any wanted data with
the server stopped and verify the folder belongs to this trial alone.

[Tool examples](MCP_TOOLS.md) · [Release checklist](LOCAL_BETA.md) ·
[Project handoff](PROJECT_HANDOFF.md)
