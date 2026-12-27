# Firecrawl connections

<a href="../README.md"><img align="right" src="uacp-logo.png" width="64" alt="UACP home"></a>

Firecrawl is an external web-data service connected through MCP. UACP remains
independent of it. Each host owns its connection and credentials; configuring a
host does not make every UACP tool call pass through that host.

## Choose one connection

The repository keeps the [VS Code stdio setup](external-mcp-servers.md#firecrawl-mcp).
For an interactive client supporting hosted OAuth, an alternative is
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
