import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import pytest

from scripts import project


@pytest.mark.parametrize("bad", ["../other", "/global", "C:/other", "a/../b", "bad\\path", ""])
def test_invalid_path(bad):
    with pytest.raises(ValueError):
        project.local(project.ROOT, bad)


def test_overlapping_projects():
    with pytest.raises(ValueError, match="Overlapping"):
        project.projects([f"nested={project.ROOT / 'src'}"])


local = pytest.mark.skipif(os.environ.get("GITHUB_ACTIONS") == "true",
                           reason="requires local editable .venv")


@local
@pytest.mark.parametrize("failure", ["cwd", "python", "missing", "origin", "data", "registry"])
def test_refusal_before_command(monkeypatch, failure):
    monkeypatch.delenv("UACP_DATA_DIR", raising=False)
    monkeypatch.setattr(subprocess, "call", lambda *a: pytest.fail("unexpected launch"))
    if failure == "cwd":
        monkeypatch.chdir(project.ROOT.parent)
    elif failure == "python":
        monkeypatch.setattr(sys, "prefix", sys.base_prefix)
    elif failure == "missing":
        def missing(name):
            raise project.metadata.PackageNotFoundError(name)
        monkeypatch.setattr(project.metadata, "distribution", missing)
    elif failure == "origin":
        original = project.importlib.util.find_spec
        def stale(name, *args):
            if name == "pytest":
                return type("Spec", (), {"origin": str(project.ROOT / "pytest.py")})
            return original(name, *args)
        monkeypatch.setattr(project.importlib.util, "find_spec", stale)
    else:
        key = "UACP_DATA_DIR" if failure == "data" else "UACP_REGISTRY_ROOT"
        monkeypatch.setenv(key, str(project.ROOT.parent))
    with pytest.raises((ValueError, ImportError)):
        project.main(["test"])


@local
def test_mcp_boundaries():
    from mcp import Client, StdioServerParameters

    async def probe(directory):
        args = ["-I", "-B", str(project.ROOT / "scripts/project.py"), "probe"]
        for name in ("one", "two"):
            path = directory / name
            path.mkdir()
            (path / name).write_text("never execute", encoding="utf8")
            (path / "pyproject.toml").write_text(
                f'[tool.uacp.environment.tools]\ncheck = "{name}"\n', encoding="utf8")
            args.append(f"{name}={path}")
        transport = StdioServerParameters(command=sys.executable, args=args, cwd=str(directory))
        async with Client(transport, read_timeout_seconds=20) as client:
            async def status(name):
                result = await client.call_tool("environment_status", {"project": name})
                assert not result.is_error
                return json.loads(result.content[0].text)
            current = await status("uacp")
            assert current["status"] == "verified" and current["state"] == "disposable"
            for name in ("one", "two"):
                assert (await status(name))["tools"] == {"check": name}
            assert (await status("../one"))["status"] == "unknown_project"
            manifest = directory / "one" / "pyproject.toml"
            manifest.write_text('[tool.uacp.environment.tools]\ncheck = "../two/two"\n')
            assert (await status("one"))["status"] == "invalid_project"
            assert (await status("two"))["status"] == "files_verified"
            for tool in ("system_version", "system_health", "system_capabilities"):
                result = await client.call_tool(tool, {})
                assert not result.is_error
                info = json.loads(result.content[0].text)
                if tool == "system_health":
                    assert info["status"] == "healthy"
                if tool == "system_capabilities":
                    assert "environment_status" in info["registered_tools"]
                    print(len(info["registered_tools"]), "tools")
                if tool == "system_version":
                    assert info["python_version"] == sys.version.split()[0]
                    print(info["package_version"], info["python_version"])

    with TemporaryDirectory(prefix="uacp-env-test-") as tmp:
        asyncio.run(probe(Path(tmp)))
