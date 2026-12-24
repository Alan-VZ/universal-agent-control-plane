from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

from jsonschema import validate

from universal_agent_control_plane.server import mcp


def test_advertised_tool_metadata_has_no_new_gaps() -> None:
    # Remove entries as the pinned server gains descriptions and hints.
    pending = {
        "lifecycle_submit_candidate": {
            "name", "source_path", "source_revision", "runner_module", "runner_function",
            "environment_identity", "requested_capabilities",
        },
        "lifecycle_record_validation": {"candidate_id", "evidence"},
        "lifecycle_status": {"candidate_id"},
        "lifecycle_activate": {"candidate_id"},
        "lifecycle_execute": {"candidate_id", "payload"},
        "lifecycle_revoke": {"candidate_id"},
        "authority_submit_candidate": {"candidate"},
        "authority_request_validation": {"candidate_id"},
        "authority_status": {"candidate_id"},
    }
    pending_hints = {"authority_submit_candidate", "authority_request_validation", "authority_status"}
    hints = {"readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"}
    gaps = []
    for tool in asyncio.run(mcp.list_tools()):
        wire = tool.model_dump(mode="json", by_alias=True, exclude_none=True)
        if not wire.get("description", "").strip():
            gaps.append(f"{tool.name}: missing tool description")
        for name, schema in wire["inputSchema"].get("properties", {}).items():
            if not schema.get("description", "").strip() and name not in pending.get(tool.name, set()):
                gaps.append(f"{tool.name}.{name}: missing parameter description")
        annotations = wire.get("annotations", {})
        for hint in sorted(hints):
            if hint not in annotations and tool.name in pending_hints:
                continue
            if not isinstance(annotations.get(hint), bool):
                gaps.append(f"{tool.name}.{hint}: expected a boolean")
    assert not gaps, "\n".join(gaps)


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
