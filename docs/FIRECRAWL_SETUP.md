# Firecrawl connections

<a href="../README.md"><img align="right" src="uacp-logo.png" width="64" alt="UACP home"></a>

Firecrawl is an external web-data service connected through MCP. UACP remains
independent of it. Each host owns its connection and credentials; configuring a
host does not make every UACP tool call pass through that host.

## Direct UACP status

**Not installed.** [FC01 through FC03](DEVELOPMENT_PLAN.md) require a verified
server-side key, covered quota, a direct tool and a successful included VS Code
search. External OAuth and library discovery do not meet this test.
Keep keys outside Git. Follow the [shared spending rule](AGENT_COST_CONTROLS.md#prime-directive).

## Choose one connection

The workspace does not install Firecrawl. For [optional stdio](external-mcp-servers.md#firecrawl-mcp)
use a compatible client. For hosted OAuth use
`https://mcp.firecrawl.dev/v2/mcp-oauth`. Keep credentials in the host's
credential store. Avoid duplicate server registrations. Configure each host
separately and confirm it can list tools before using remote data.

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

Availability and quotas may change. Remote requests can incur charges.
Use public test URLs and keep API keys out of tracked files.
