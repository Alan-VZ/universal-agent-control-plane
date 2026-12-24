from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

from jsonschema import validate

from universal_agent_control_plane.server import mcp


def test_documented_tool_examples_match_registered_schemas() -> None:
    reference = Path(__file__).resolve().parents[1] / "docs" / "MCP_TOOLS.md"
    rows = re.findall(r"^\| `([^\x60]+)` \| `([^\x60]+)` \|", reference.read_text(encoding="utf-8"), re.M)
    tools = {tool.name: tool for tool in asyncio.run(mcp.list_tools())}
    assert sorted(name for name, _ in rows) == sorted(tools)
    for name, arguments in rows:
        validate(json.loads(arguments), tools[name].input_schema)


def _tool_schemas() -> dict[str, dict]:
    async def list_schemas() -> dict[str, dict]:
        tools = await mcp.list_tools()
        return {tool.name: tool.output_schema for tool in tools}

    return asyncio.run(list_schemas())


def test_mcp_outputs_expose_stable_properties() -> None:
    schemas = _tool_schemas()

    assert schemas["registry_validate"]["properties"].keys() >= {"valid", "errors"}
    assert schemas["registry_resolve"]["properties"].keys() >= {
        "profile",
        "instructions",
        "skills",
    }
    assert schemas["skill_run"]["properties"].keys() >= {"skill"}
    assert schemas["orchestration_route"]["properties"].keys() >= {
        "target",
        "recipients",
        "executions",
        "errors",
        "succeeded",
        "failed",
    }
    assert schemas["hook_list"]["properties"].keys() >= {"events", "rootSessionsOnly"}
    assert schemas["hook_emit"]["properties"].keys() >= {
        "event",
        "sessionId",
        "handled",
        "results",
    }
    assert schemas["state_get"]["properties"].keys() >= {
        "namespace",
        "key",
        "value",
    }
    assert "lifecycle_submit_candidate" in schemas
    assert "lifecycle_status" in schemas
    assert "lifecycle_execute" in schemas
    assert "lifecycle_approve" not in schemas
