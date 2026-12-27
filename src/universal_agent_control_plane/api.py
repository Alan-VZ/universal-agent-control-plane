from __future__ import annotations

import argparse
import logging
from pathlib import Path
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .hooks import HookError
from .logging_config import configure_logging
from .orchestration import AgentTarget
from .registry import RegistryError
from .server import DATA_DIR, executor, hooks, lifecycle, mcp, orchestrator, registry, state
from .component_lifecycle import LifecycleError
from .authority import AuthorityError
from .authority_models import AuthorityModel, CandidateBundle
from .authority_windows import submission_request

logger = logging.getLogger(__name__)
mcp_app = mcp.streamable_http_app(
    streamable_http_path="/mcp",
    json_response=True,
    stateless_http=True,
    host="127.0.0.1",
)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    async with mcp_app.router.lifespan_context(mcp_app):
        yield


app = FastAPI(
    title="Universal Agent Control Plane",
    version="0.1.0",
    lifespan=lifespan,
)


class SkillRequest(BaseModel):
    skill: str = Field(min_length=1, max_length=64)
    payload: dict[str, Any] = Field(default_factory=dict)


class StateWriteRequest(BaseModel):
    namespace: str = Field(min_length=1, max_length=128)
    key: str = Field(min_length=1, max_length=128)
    value: Any


class OrchestrationRequest(SkillRequest):
    target: AgentTarget


class LifecycleCandidateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    source_path: str = Field(min_length=1)
    source_revision: str = "local"
    runner_module: str | None = None
    runner_function: str | None = None
    environment_identity: dict[str, Any] = Field(default_factory=dict)
    requested_capabilities: dict[str, Any] = Field(default_factory=dict)


class LifecycleValidationRequest(BaseModel):
    candidate_id: str = Field(min_length=1)
    status: str = Field(description="Caller-submitted claim, not authoritative validation")
    evidence: dict[str, Any] = Field(default_factory=dict)


class LifecycleCandidateActionRequest(BaseModel):
    candidate_id: str = Field(min_length=1)


class LifecycleExecuteRequest(BaseModel):
    candidate_id: str = Field(min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)


class AuthorityCandidateActionRequest(AuthorityModel):
    candidate_id: str = Field(min_length=1, max_length=64)


def _bad_request(exc: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


@app.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "registry": registry.validate()}


@app.get("/instructions")
def instructions(profile: str = "default") -> dict[str, str]:
    try:
        return {"profile": profile, "instructions": registry.instructions(profile)}
    except RegistryError as exc:
        raise _bad_request(exc) from exc


@app.get("/skills")
def skills() -> dict[str, list[dict[str, str]]]:
    return {
        "skills": [
            {"name": skill.name, "description": skill.description}
            for skill in registry.skills()
        ]
    }


@app.post("/execute")
def execute(request: SkillRequest) -> dict[str, Any]:
    try:
        return executor.run(request.skill, request.payload)
    except (RegistryError, ValueError) as exc:
        raise _bad_request(exc) from exc


@app.post("/copilot/skill")
def copilot_skill(request: SkillRequest) -> dict[str, Any]:
    return execute(request)


@app.get("/memory")
def memory(namespace: str, key: str) -> dict[str, Any]:
    try:
        return {"namespace": namespace, "key": key, "value": state.get(namespace, key)}
    except ValueError as exc:
        raise _bad_request(exc) from exc


@app.post("/memory")
def write_memory(request: StateWriteRequest) -> dict[str, str]:
    try:
        result = state.put(request.namespace, request.key, request.value)
    except ValueError as exc:
        raise _bad_request(exc) from exc
    logger.info(
        "Updated shared state through REST",
        extra={"fields": {"namespace": request.namespace, "key": request.key}},
    )
    return result


@app.post("/orchestrate")
def route(request: OrchestrationRequest) -> dict[str, Any]:
    try:
        return orchestrator.route(request.target, request.skill, request.payload)
    except (RegistryError, ValueError) as exc:
        raise _bad_request(exc) from exc


@app.post("/lifecycle/candidates")
def lifecycle_submit(request: LifecycleCandidateRequest) -> dict[str, Any]:
    try:
        candidate = lifecycle.create_candidate(
            name=request.name,
            component_type="runner",
            source_revision=request.source_revision,
            source_path=Path(request.source_path),
            environment_identity=request.environment_identity,
            requested_capabilities=request.requested_capabilities,
            runner_module=request.runner_module,
            runner_function=request.runner_function,
        )
        return candidate.to_dict()
    except (LifecycleError, ValueError, OSError) as exc:
        raise _bad_request(exc) from exc


@app.post("/lifecycle/validate")
def lifecycle_validate(request: LifecycleValidationRequest) -> dict[str, Any]:
    """Submit unverified evidence; no approval eligibility is granted."""
    try:
        return lifecycle.store_validation(
            request.candidate_id,
            request.status,
            request.evidence,
        )
    except (LifecycleError, ValueError) as exc:
        raise _bad_request(exc) from exc


@app.get("/lifecycle/candidates/{candidate_id}")
def lifecycle_status(candidate_id: str) -> dict[str, Any]:
    try:
        return lifecycle.status(candidate_id)
    except LifecycleError as exc:
        raise _bad_request(exc) from exc


@app.post("/lifecycle/activate")
def lifecycle_activate(request: LifecycleCandidateActionRequest) -> dict[str, Any]:
    """Disabled: generated publication and activation are refused."""
    try:
        return lifecycle.publish(
            request.candidate_id,
            lifecycle.restriction_verifier,
        ).to_dict()
    except (LifecycleError, ValueError, OSError) as exc:
        raise _bad_request(exc) from exc


@app.post("/lifecycle/execute")
def lifecycle_execute(request: LifecycleExecuteRequest) -> dict[str, Any]:
    """Disabled: generated execution is refused, including historical activations."""
    try:
        return lifecycle.execute(request.candidate_id, request.payload)
    except (LifecycleError, ValueError) as exc:
        raise _bad_request(exc) from exc


@app.post("/lifecycle/revoke")
def lifecycle_revoke(request: LifecycleCandidateActionRequest) -> dict[str, Any]:
    try:
        return lifecycle.revoke(request.candidate_id)
    except LifecycleError as exc:
        raise _bad_request(exc) from exc


@app.post("/authority/candidates")
def authority_submit(candidate: CandidateBundle) -> dict[str, Any]:
    """Submit bytes to the protected service; no privileged source-path reads."""
    try:
        return submission_request({"operation": "submit", "candidate": candidate.model_dump(mode="json")})
    except (AuthorityError, ValueError, OSError) as exc:
        raise _bad_request(exc) from exc


@app.post("/authority/validate")
def authority_validate(request: AuthorityCandidateActionRequest) -> dict[str, Any]:
    """Request authoritative static validation, not caller-supplied evidence."""
    try:
        return submission_request({"operation": "validate", "candidate_id": request.candidate_id})
    except (AuthorityError, ValueError, OSError) as exc:
        raise _bad_request(exc) from exc


@app.get("/authority/candidates/{candidate_id}")
def authority_status(candidate_id: str) -> dict[str, Any]:
    """Read evidence through the fixed service endpoint without a local approval database."""
    try:
        return submission_request({"operation": "status", "candidate_id": candidate_id})
    except (AuthorityError, ValueError, OSError) as exc:
        raise _bad_request(exc) from exc


@app.get("/hooks")
def hook_events() -> dict[str, Any]:
    return hooks.events()


@app.post("/hooks/{event}")
def hook_event(event: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Receive a native HTTP hook from any agent host.

    Copilot and Claude Code both POST their hook payload as the request
    body, so this single route serves both without host-specific handling.
    """
    try:
        return hooks.dispatch(event, payload)
    except (HookError, RegistryError, ValueError) as exc:
        raise _bad_request(exc) from exc


app.mount("/", mcp_app)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the HTTP MCP and REST gateway")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    arguments = parser.parse_args()
    if arguments.host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("The development API binds to localhost only")
    configure_logging(DATA_DIR)
    logger.info(
        "Starting HTTP gateway",
        extra={"fields": {"host": arguments.host, "port": arguments.port}},
    )
    uvicorn.run(app, host=arguments.host, port=arguments.port)


if __name__ == "__main__":
    main()
