# Firecrawl connections

Firecrawl is an external web-data service connected through MCP. UACP remains
independent of it. Each host owns its connection and credentials; configuring a
host does not make every UACP tool call pass through that host.

## Current local setup

| Surface | Configuration and verified state |
| --- | --- |
| This Codex conversation | Firecrawl connection verified with an authenticated account-usage request |
| Codex MCP | User configuration contains the hosted OAuth endpoint; CLI reported successful sign-in |
| VS Code / Copilot / Copilot CLI | `~/.copilot/mcp-config.json` contains the hosted OAuth endpoint; authenticated host connection still needs verification |
| UACP workspace editor configuration | Existing `.vscode/mcp.json` Firecrawl entry changed from local API-key stdio to hosted OAuth; other entries preserved |
| UACP Python MCP client | Successfully connected to the limited keyless endpoint and discovered `firecrawl_search`, `firecrawl_scrape` and `firecrawl_parse`; no data call was needed for this check |

The connection checks performed no crawl, recurring monitor, candidate execution
or acceptance provisioning. Native Windows acceptance remains a separate task.

## Hosted OAuth for interactive hosts

Endpoint:

```text
https://mcp.firecrawl.dev/v2/mcp-oauth
```

Codex configuration can be added with:

```powershell
codex mcp add firecrawl --url https://mcp.firecrawl.dev/v2/mcp-oauth
```

The local entry has already been added. Reauthenticate only when needed with
`codex mcp login firecrawl`. Avoid adding another connection with a different name
merely to work around a stale connection.

VS Code's current Copilot harness and Copilot CLI use the portable user file
`~/.copilot/mcp-config.json`. The local configuration contains:

```json
{
  "mcpServers": {
    "firecrawl": {
      "type": "http",
      "url": "https://mcp.firecrawl.dev/v2/mcp-oauth",
      "tools": ["*"]
    }
  }
}
```

Merge this entry into existing configuration rather than replacing the file.
In VS Code, use **MCP: List Servers**, select Firecrawl, start/connect it and
complete its browser authorization when requested. Check the Agent tools list.
Copilot CLI exposes connection management through `/mcp`. Host credentials may
be separate even when the endpoint configuration is shared.

The installed `copilot` command currently resolves to VS Code's launcher shim;
outside the sandbox it reports that standalone Copilot CLI is not installed.
No CLI package was installed by this setup. VS Code/Copilot can still use its
portable user configuration; CLI runtime verification remains pending.

The workspace `.vscode/mcp.json` uses the older editor-managed `servers` format
for compatibility. Its Firecrawl endpoint now matches the portable user entry.
The current Copilot harness uses the portable configuration; avoid creating a
second differently named Firecrawl server in the same host.

The native Firecrawl connection in this conversation is separate from Codex CLI
and Copilot authentication. Its successful usage check does not establish that
another host is authenticated.

## UACP's independent Python client

`MCPConnection` supports tool discovery and execution over HTTPS, but does not
implement OAuth onboarding or share the interactive hosts' credential stores.
Use the limited keyless endpoint for credential-free discovery:

```python
from universal_agent_control_plane.tool_client import MCPConnection

connection = MCPConnection(url="https://mcp.firecrawl.dev/v2/mcp", timeout=25)
try:
    catalog = connection.discover()
    print([tool["name"] for tool in catalog])
finally:
    connection.close()
```

This was verified against the live service. Keyless availability and limits are
provider-controlled. For account-backed unattended UACP use, the existing client
can connect to a trusted local stdio server supplied with `FIRECRAWL_API_KEY` in
its process environment. That authenticated UACP route has not been configured
or tested here. See the [external server guide](external-mcp-servers.md).

Discovered tools are not automatically registered or authorized in ToolGateway.
A calling application must select tool contracts, control credentials and decide
which operations are permitted. No new gateway registration or OAuth credential
store was introduced by this setup.

## Credentials and usage

No API key or OAuth token is placed in these repository examples. Each user
authenticates their own host connection. Do not copy one host's token into another
configuration or commit local credential files. Firecrawl operations can consume
credits; connecting and discovering tools does not authorize unbounded crawls,
paid data-provider jobs or recurring monitors.

## Upstream guidance

- [Firecrawl MCP setup](https://docs.firecrawl.dev/mcp-server)
- [Firecrawl for Copilot CLI and VS Code](https://docs.firecrawl.dev/quickstarts/github-copilot)
- [Firecrawl for ChatGPT and Codex](https://docs.firecrawl.dev/integrations/chatgpt-codex)
- [VS Code MCP configuration](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)
