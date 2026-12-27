"""Check the editable local installation using only disposable state and stdio."""

import asyncio
import json
import sys
import tempfile
from pathlib import Path

from mcp import Client, StdioServerParameters


async def check(directory: str) -> None:
    root = Path(__file__).resolve().parents[1]
    transport = StdioServerParameters(
        command=sys.executable,
        args=["-m", "universal_agent_control_plane.server"],
        cwd=directory,
        env={"UACP_DATA_DIR": directory, "UACP_REGISTRY_ROOT": str(root / "registry")},
    )
    key = {"namespace": "demo", "key": "phase"}
    for attempt in (1, 2):
        async with Client(transport, read_timeout_seconds=30) as client:
            tools = {item.name for item in (await client.list_tools()).tools}
            print(f"Start {attempt}: {len(tools)} tools")
            if not {"registry_validate", "system_health", "state_put", "state_get"} <= tools:
                raise RuntimeError("Required local tools unavailable")
            checks = [
                ("registry_validate", {}, "valid", True),
                ("system_health", {}, "status", "healthy"),
                ("state_put", {**key, "value": "review"}, "status", "stored"),
            ] if attempt == 1 else [("state_get", key, "value", "review")]
            for name, params, field, expected in checks:
                result = await client.call_tool(name, params)
                if result.is_error or json.loads(result.content[0].text)[field] != expected:
                    raise RuntimeError(f"{name} failed")
                print(f"{name} passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="uacp-beta-") as folder:
        asyncio.run(asyncio.wait_for(check(folder), timeout=120))
