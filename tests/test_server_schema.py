from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pytest
from jsonschema import validate

from universal_agent_control_plane import server
from universal_agent_control_plane.server import mcp


def test_discovery_inventory_and_mutation_hints() -> None:
    tools = {t.name: t for t in asyncio.run(mcp.list_tools())}
    inventory = asyncio.run(server.system_capabilities())
    assert inventory.registered_tools == sorted(tools)
    assert inventory.disabled_tools == ["lifecycle_activate", "lifecycle_execute"]
    assert inventory.requires_authority == [
        "authority_request_validation",
        "authority_status",
        "authority_submit_candidate",
    ]
    assert inventory.authority == "not_checked"
    for name in ("system_version", "system_health", "system_capabilities", "registry_list_profiles"):
        assert tools[name].annotations.read_only_hint is True
        validate({}, tools[name].input_schema)
    for name in (
        "state_put",
        "lifecycle_submit_candidate",
        "lifecycle_record_validation",
        "lifecycle_revoke",
        "authority_submit_candidate",
        "authority_request_validation",
    ):
        assert tools[name].annotations.idempotent_hint is False


def test_version_has_no_local_paths() -> None:
    version = server.system_version()
    assert version.package_version == server.__version__
    assert re.fullmatch("[0-9a-f]{64}", version.server_file_sha256_at_start or "")


def test_health_checks_are_read_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server.registry, "validate", lambda: {"valid": True})
    assert server.system_health().status == "healthy"
    missing = server.state.database / "missing.db"
    monkeypatch.setattr(server.state, "database", missing)
    monkeypatch.setattr(server.registry, "validate", lambda: {"valid": False})
    health = server.system_health()
    assert health.status == "degraded" and not health.registry_valid
    assert not health.state_readable and health.lifecycle_readable
    assert not missing.exists()
    assert str(missing.parent) not in health.model_dump_json()


def test_profile_discovery(monkeypatch: pytest.MonkeyPatch) -> None:
    data = {"profiles": {"beta": {}, "alpha": {}, "alpha2": {}}}
    monkeypatch.setattr(server.registry, "manifest", lambda: data)
    assert server.registry_list_profiles().profiles == ["alpha", "alpha2", "beta"]
    first = server.registry_list_profiles("ALPHA", limit=1)
    assert first.total == 2 and first.profiles == ["alpha"] and first.next_offset == 1
    last = server.registry_list_profiles("alpha", offset=1, limit=1)
    assert last.profiles == ["alpha2"] and last.next_offset is None
    assert server.registry_list_profiles("unknown").total == 0
    data.clear()
    with pytest.raises(server.RegistryError):
        server.registry_list_profiles()


def test_advertised_tool_metadata_has_no_new_gaps() -> None:
    hints = {"readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"}
    gaps = []
    for tool in asyncio.run(mcp.list_tools()):
        wire = tool.model_dump(mode="json", by_alias=True, exclude_none=True)
        if not wire.get("description", "").strip():
            gaps.append(f"{tool.name}: missing tool description")
        for name, schema in wire["inputSchema"].get("properties", {}).items():
            if not schema.get("description", "").strip():
                gaps.append(f"{tool.name}.{name}: missing parameter description")
        annotations = wire.get("annotations", {})
        for hint in sorted(hints):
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
