"""Fail closed before running local development commands or the source MCP."""
import gc
import importlib.metadata as metadata
import importlib.util
import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PYTHON = "Scripts/python.exe" if os.name == "nt" else "bin/python"
NAME = re.compile(r"[a-zA-Z0-9_-]{1,64}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def local(root, relative):
    require(isinstance(relative, str) and relative and "\\" not in relative
            and ":" not in relative and not Path(relative).anchor
            and all(part not in {"", ".", ".."} for part in relative.split("/")),
            "Expected a project-relative path")
    path = root / relative
    require(path.resolve() == path, "Redirected path refused")
    return path


def declaration(root):
    import tomllib
    path = local(root, "pyproject.toml")
    require(path.is_file() and path.stat().st_size <= 262144, "Invalid project manifest")
    with path.open("rb") as stream:
        document = tomllib.load(stream)
    env = document["tool"]["uacp"]["environment"]
    tools = env["tools"]
    require(isinstance(tools, dict) and 0 < len(tools) <= 64, "Expected declared tools")
    for name, value in tools.items():
        require(NAME.fullmatch(name) and local(root, value).is_file(), "Missing or invalid tool")
    return document, env


def preflight(scratch=None):
    require(sys.version_info >= (3, 11), "Use project .venv Python from pyproject.toml")
    require(sys.flags.isolated and sys.dont_write_bytecode, "Use -I -B")
    require(Path.cwd().resolve() == ROOT and local(ROOT, ".git").is_dir(),
            "Start in the primary project root")
    doc, env = declaration(ROOT)
    venv = local(ROOT, env["venv"])
    require(env["python"] == f"{sys.version_info.major}.{sys.version_info.minor}"
            and Path(sys.prefix).resolve() == venv and sys.prefix != sys.base_prefix
            and Path(sys.executable) == venv / PYTHON, "Wrong project interpreter")
    require("include-system-site-packages = false" in
            local(venv, "pyvenv.cfg").read_text().lower().splitlines(), "Shared site packages")
    source = local(ROOT, env["source"])
    spec = importlib.util.find_spec("universal_agent_control_plane")
    require(spec and spec.origin and Path(spec.origin).resolve() ==
            source / "universal_agent_control_plane/__init__.py", "Wrong editable installation")
    for key in ("registry", "data"):
        expected = scratch if scratch and key == "data" else local(ROOT, env[key])
        variable = "UACP_REGISTRY_ROOT" if key == "registry" else "UACP_DATA_DIR"
        require(Path(os.environ.get(variable, str(expected))) == expected, "Wrong " + variable)
    require(local(ROOT, env["registry"] + "/manifest.yaml").is_file(), "Missing registry")
    packaging = importlib.util.find_spec("packaging")
    require(packaging and packaging.origin and Path(packaging.origin).resolve().is_relative_to(venv),
            "Missing project packaging module")
    from packaging.requirements import Requirement
    project = doc["project"]
    versions = {}
    for raw in project["dependencies"] + project["optional-dependencies"]["dev"]:
        req = Requirement(raw)
        if req.marker and not req.marker.evaluate():
            continue
        dist = metadata.distribution(req.name)
        module = {"pyyaml": "yaml", "perplexityai": "perplexity"}.get(req.name.lower(), req.name)
        spec = importlib.util.find_spec(module)
        require(dist.version in req.specifier and Path(dist.locate_file("")).resolve().is_relative_to(venv)
                and spec and spec.origin and Path(spec.origin).resolve().is_relative_to(venv),
                "Wrong version or origin: " + req.name)
        versions[req.name] = dist.version
    return env, versions


def projects(roots):
    registered = {"uacp": ROOT}
    for item in roots:
        name, _, path = item.partition("=")
        require(NAME.fullmatch(name) and name not in registered and Path(path).is_absolute(),
                "Use unique name=absolute-path registrations")
        root = Path(path).resolve(strict=True)
        require(root.is_dir() and all(not root.is_relative_to(other)
                and not other.is_relative_to(root) for other in registered.values()),
                "Overlapping project roots")
        registered[name] = root
    return registered


def register(server, roots, scratch=None):
    @server.mcp.tool(annotations=server.READ_ONLY)
    def environment_status(project: str = "uacp") -> dict:
        """Check a registered project ID (default uacp) before choosing tools.
        Returns declared relative tool paths after file checks. Unknown IDs or
        invalid declarations are refused. Never runs another project's code.
        Only uacp includes verified runtime and dependency versions.
        """
        if project not in roots:
            return {"status": "unknown_project"}
        try:
            root = roots[project]
            require(root.resolve(strict=True) == root, "Changed root")
            if project == "uacp":
                env, versions = preflight(scratch)
                require(server.REGISTRY_ROOT.resolve() == ROOT / env["registry"]
                        and server.DATA_DIR.resolve() == (scratch or ROOT / env["data"]),
                        "Unexpected server paths")
                return {"status": "verified", "python": sys.version.split()[0],
                        "state": "disposable" if scratch else "project",
                        "environment": env, "versions": versions}
            _, env = declaration(root)
            return {"status": "files_verified", "tools": env["tools"]}
        except (OSError, ValueError, TypeError, KeyError, ImportError):
            return {"status": "invalid_project"}
    return environment_status


def serve(roots, scratch=None):
    if scratch:
        os.environ["UACP_DATA_DIR"] = str(scratch)
    try:
        from universal_agent_control_plane import server
        register(server, roots, scratch)
        server.main()
    finally:
        logging.shutdown()
        if scratch:
            gc.collect()  # release SQLite connection cycles before Windows cleanup


def main(args):
    if args[:1] in (["mcp"], ["probe"]):
        os.chdir(ROOT)
    env, versions = preflight()
    action, *rest = args or ["check"]
    if action == "check" and not rest:
        print(json.dumps({"root": str(ROOT), "python": sys.executable,
                          "version": sys.version.split()[0], "environment": env,
                          "versions": versions}, indent=2))
        return
    if action in {"mcp", "probe"}:
        roots = projects(rest)
        if action == "probe":
            with tempfile.TemporaryDirectory(prefix="uacp-probe-") as tmp:
                serve(roots, Path(tmp).resolve())
        else:
            serve(roots)
        return
    if action == "test":
        require(not any(arg.startswith("--basetemp") for arg in rest)
                and not os.environ.get("PYTEST_ADDOPTS"), "Launcher owns test scratch paths")
        scratch = Path(tempfile.mkdtemp(prefix="uacp-check-")).resolve()
        result = subprocess.call([sys.executable, "-I", "-B", "-m", "pytest",
                                  "--basetemp", str(scratch / "pytest"), *rest],
                                 env={**os.environ, "UACP_TEST_STATE": str(scratch / "data")})
        if result:
            print("Retained test evidence:", scratch, file=sys.stderr)
            (scratch / "result.json").write_text(json.dumps({"exit": result}), encoding="utf8")
        else:
            shutil.rmtree(scratch)
        raise SystemExit(result)
    elif action in {"plan", "hook"}:
        command = [env["tools"][action]]
    else:
        raise ValueError("Choose check, plan, hook, test, mcp or probe")
    raise SystemExit(subprocess.call([sys.executable, "-I", "-B", *command, *rest]))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, TypeError, KeyError, ImportError) as exc:
        raise SystemExit(f"Preflight stopped: {exc}. See docs/ENVIRONMENT.md") from None
