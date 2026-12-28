from __future__ import annotations

import hashlib
import logging
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from . import AGENT_INSTRUCTIONS, __version__
from .config_paths import configured_path
from .execution import SkillExecutor
from .hooks import HookDispatcher
from .logging_config import configure_logging
from .orchestration import AgentTarget, Orchestrator
from .perplexity_agent import Effort, PerplexityAnswer, answer as perplexity_agent_answer
from .registry import Registry, RegistryError
from .storage import StateStore
from .component_lifecycle import ComponentLifecycleStore
from .authority_models import CandidateBundle
from .authority_windows import submission_request

PROJECT_ROOT = Path(__file__).resolve().parents[2]
REGISTRY_ROOT = configured_path("UACP_REGISTRY_ROOT", PROJECT_ROOT / "registry")
DATA_DIR = configured_path("UACP_DATA_DIR", PROJECT_ROOT / ".data")

registry = Registry(REGISTRY_ROOT)
state = StateStore(DATA_DIR)
executor = SkillExecutor(registry, state)
orchestrator = Orchestrator(executor)
hooks = HookDispatcher(registry, executor, state)
lifecycle = ComponentLifecycleStore(DATA_DIR)
mcp = MCPServer("Universal Agent Control Plane", instructions=AGENT_INSTRUCTIONS)
logger = logging.getLogger(__name__)


class RegistryValidationResult(BaseModel):
    valid: bool
    errors: list[str]


class SkillSummary(BaseModel):
    name: str
    description: str


class RegistryResolveResult(BaseModel):
    profile: str
    instructions: str
    skills: list[SkillSummary]


class SearchMatch(BaseModel):
    path: str
    excerpt: str


class SkillRunResult(BaseModel):
    """Stable skill result envelope with skill-specific fields allowed."""

    model_config = ConfigDict(extra="allow")

    skill: str


class OrchestrationRouteResult(BaseModel):
    target: AgentTarget
    recipients: list[str]
    executions: dict[str, dict[str, Any]]
    errors: dict[str, str]
    delivery: str
    succeeded: list[str]
    failed: list[str]


class HookEventSummary(BaseModel):
    event: str
    handlers: list[str]


class HookListResult(BaseModel):
    events: list[HookEventSummary]
    rootSessionsOnly: list[str]


class HookHandlerResult(BaseModel):
    handler: str
    status: str
    output: dict[str, Any] | None = None
    error: str | None = None


class HookSpecificOutput(BaseModel):
    hookEventName: str
    additionalContext: str


class HookEmitResult(BaseModel):
    event: str
    sessionId: str
    handled: bool
    results: list[HookHandlerResult]
    skipped: str | None = None
    additionalContext: str | None = None
    hookSpecificOutput: HookSpecificOutput | None = None


class JournalEntry(BaseModel):
    sessionId: str
    summary: str
    tags: list[str]
    createdAt: str


class StateGetResult(BaseModel):
    namespace: str
    key: str
    value: Any | None


class StatePutResult(BaseModel):
    status: str
    namespace: str
    key: str


class StateKey(BaseModel):
    key: str
    updated_at: str
    size_bytes: int


class StatePage(BaseModel):
    namespace: str
    entries: list[StateKey]
    next_after: str | None


class SkillDescription(BaseModel):
    name: str
    description: str
    runner_registered: bool
    profiles: list[str]
    input_schema: dict[str, Any] | None
    output_schema: dict[str, Any] | None
    example_payload: dict[str, Any] | None
    effects: str | None


class VersionResult(BaseModel):
    package_version: str
    python_version: str
    server_file_sha256_at_start: str | None


class HealthResult(BaseModel):
    status: str
    registry_valid: bool
    state_readable: bool
    lifecycle_readable: bool
    authority: str


class CapabilityResult(BaseModel):
    registered_tools: list[str]
    disabled_tools: list[str]
    requires_authority: list[str]
    authority: str


class ProfilePage(BaseModel):
    profiles: list[str]
    total: int
    next_offset: int | None


READ_ONLY = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)


@mcp.tool(annotations=READ_ONLY)
def state_list(
    namespace: Annotated[str, Field(min_length=1, max_length=128, description="Exact namespace to inspect.")],
    prefix: Annotated[
        str, Field(max_length=128, description="Literal case-sensitive key prefix, no wildcards.")
    ] = "",
    after: Annotated[
        str | None,
        Field(
            min_length=1,
            max_length=128,
            description="Previous page's next_after key, excluded from this page.",
        ),
    ] = None,
    limit: Annotated[
        int, Field(ge=1, le=100, description="Maximum metadata rows per page, default 25.")
    ] = 25,
) -> StatePage:
    """List key names, UTC update times and serialized JSON byte counts in one namespace.

    Reuse the same namespace and prefix with next_after until it is null. Pages
    reflect live state. Use state_get for values. Namespaces organize data and
    do not enforce authorization. No writes or cross-namespace inventory.
    """
    return StatePage.model_validate(state.list_keys(namespace, prefix, after, limit))


@mcp.tool(annotations=READ_ONLY)
def skill_describe(
    skill_name: Annotated[str, Field(min_length=1, description="Exact skill name from skills://catalog.")],
) -> SkillDescription:
    """Inspect a skill's declared payload, result, example, effects and profile membership.

    Use before skill_run or orchestration_route. Missing contract fields are null.
    Registration does not prove readiness or safety. No runner is imported or run.
    Unknown names fail. Read skills://{name}/manifest for full instructions.
    """
    return SkillDescription.model_validate(registry.describe_skill(skill_name))


try:
    _SERVER_DIGEST = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
except OSError:
    _SERVER_DIGEST = None


@mcp.tool(annotations=READ_ONLY)
def system_version() -> VersionResult:
    """Identify this running MCP server before comparing installations.

    Returns package and Python versions plus the server.py SHA-256 observed at
    startup, or null if unreadable. This is not a Git revision or an update check.
    """
    return VersionResult(
        package_version=__version__,
        python_version=sys.version.split()[0],
        server_file_sha256_at_start=_SERVER_DIGEST,
    )


def _readable(database: Path, query: str) -> bool:
    try:
        with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.25)) as db:
            db.execute(query).fetchone()
        return True
    except (OSError, sqlite3.Error):
        return False


@mcp.tool(annotations=READ_ONLY)
def system_health() -> HealthResult:
    """Check registry validation and local database readability without returning stored data.

    A degraded result identifies failed checks. Use registry_validate for details.
    Does not test writes, launch skills, repair files or contact the Authority.
    """
    try:
        valid = bool(registry.validate()["valid"])
    except (ValueError, TypeError, OSError, UnicodeError):
        valid = False
    shared = _readable(state.database, "SELECT namespace, key FROM state LIMIT 1")
    local = _readable(lifecycle.database, "SELECT id FROM candidates LIMIT 1")
    return HealthResult(
        status="healthy" if valid and shared and local else "degraded",
        registry_valid=valid,
        state_readable=shared,
        lifecycle_readable=local,
        authority="not_checked",
    )


@mcp.tool(annotations=READ_ONLY)
async def system_capabilities() -> CapabilityResult:
    """List registered tool names, disabled operations and Authority dependencies.

    Use before planning a task. Registration does not imply permission or
    service availability. No tool is invoked and no external service is probed.
    """
    names = sorted(tool.name for tool in await mcp.list_tools())
    return CapabilityResult(
        registered_tools=names,
        disabled_tools=[name for name in names if name in {"lifecycle_activate", "lifecycle_execute"}],
        requires_authority=[name for name in names if name.startswith("authority_")],
        authority="not_checked",
    )


@mcp.tool(annotations=READ_ONLY)
def registry_list_profiles(
    query: Annotated[str, Field(max_length=128, description="Case-insensitive name substring. Empty matches all.")] = "",
    offset: Annotated[int, Field(ge=0, description="Zero-based index in the sorted matching names.")] = 0,
    limit: Annotated[int, Field(ge=1, le=100, description="Maximum names to return per page, from 1 to 100.")] = 25,
) -> ProfilePage:
    """Discover configured profile names before calling registry_resolve.

    Returns matching names, total matches and next_offset (null on the last page).
    This reads the manifest only. It does not track sessions or validate contents.
    """
    profiles = registry.manifest().get("profiles")
    if not isinstance(profiles, dict) or not all(isinstance(k, str) and k.strip() for k in profiles):
        raise RegistryError("Expected a mapping of named profiles")
    needle = query.casefold()
    names = sorted(k for k in profiles if needle in k.casefold())
    end = offset + limit
    return ProfilePage(profiles=names[offset:end], total=len(names),
                       next_offset=end if end < len(names) else None)


def _reserve_paid_call() -> None:
    """Charge one attempt before dispatch, shared by processes using this data root."""
    raw = os.environ.get("UACP_PERPLEXITY_DAILY_LIMIT", "0")
    if not (raw.isascii() and raw.isdecimal() and len(raw) <= 6):
        raise ValueError("Invalid UACP_PERPLEXITY_DAILY_LIMIT. Paid request blocked.")
    limit = int(raw)
    if not limit:
        raise ValueError("Paid requests disabled. Do not retry.")
    try:
        with closing(sqlite3.connect(DATA_DIR / "paid-calls.sqlite3", timeout=2)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS attempts (day TEXT PRIMARY KEY, used INTEGER NOT NULL)")
            change = db.execute(
                "INSERT INTO attempts VALUES (date('now'), 1) "
                "ON CONFLICT(day) DO UPDATE SET used=used+1 WHERE used < ?",
                (limit,),
            )
            if change.rowcount != 1:
                raise ValueError("Daily Perplexity attempt limit reached. Do not retry.")
    except sqlite3.Error as exc:
        raise RuntimeError("Paid call counter unavailable. Request blocked.") from exc


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=True,
    )
)
def perplexity_answer(
    question: Annotated[
        str, Field(min_length=1, max_length=16000, description="Question to send to Perplexity.")
    ],
    effort: Annotated[
        Effort, Field(description="Perplexity research effort level.")
    ] = "low",
    previous_response_id: Annotated[
        str | None,
        Field(
            min_length=1,
            max_length=256,
            description="Optional completed Perplexity response ID for a follow-up.",
        ),
    ] = None,
) -> PerplexityAnswer:
    """Request a web-search-enabled answer from the paid Perplexity Agent API.

    Require explicit cost approval. Disabled by default. An owner-set limit caps daily attempts.
    Do not retry automatically. The question is sent to Perplexity, which may store conversation state.
    Search is enabled but the provider decides whether to use it. Returns
    answer text, response ID, model, search sources and URL citations.
    """
    _reserve_paid_call()
    return perplexity_agent_answer(question, effort, previous_response_id)


@mcp.resource("registry://manifest")
def registry_manifest() -> dict[str, Any]:
    """Return the canonical registry manifest."""
    return registry.manifest()


@mcp.resource("instructions://effective/{profile}")
def effective_instructions(profile: str) -> str:
    """Return the resolved instructions for a registry profile."""
    return registry.instructions(profile)


@mcp.resource("skills://catalog")
def skill_catalog() -> list[dict[str, str]]:
    """List portable Agent Skills available in the registry."""
    return [
        {"name": skill.name, "description": skill.description}
        for skill in registry.skills()
    ]


@mcp.resource("skills://{name}/manifest")
def skill_manifest(name: str) -> str:
    """Return a skill's SKILL.md document."""
    return registry.skill_document(name)


@mcp.prompt(title="Review code")
def review_code(code: str, language: str = "text") -> str:
    """Create a code-review request using the canonical prompt template."""
    template = registry.prompt_template("code-review")
    return template.replace("{{language}}", language).replace("{{code}}", code)


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    )
)
def registry_validate() -> RegistryValidationResult:
    """Validate the canonical registry and return actionable errors.

    Read-only; makes no changes and has no parameters. Use this before editing
    manifest, skill, or profile files (or in CI) to catch broken profile
    references, missing skill runners, or malformed SKILL.md frontmatter
    before they surface as failures from `registry_resolve` or `skill_run`.
    Do not use it to fetch a profile's content; call `registry_resolve` for
    that once validation passes.

    Returns `{"valid": bool, "errors": [str, ...]}`. Never raises for
    registry problems; validation failures are reported in `errors` instead.
    """
    return RegistryValidationResult.model_validate(registry.validate())


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    )
)
def registry_resolve(
    profile: Annotated[
        str,
        Field(
            description=(
                "Name of a profile declared under the `profiles:` key in the "
                "registry manifest, e.g. \"default\". Run `registry_list_profiles` "
                "first if you are unsure which profiles "
                "exist."
            )
        ),
    ] = "default",
) -> RegistryResolveResult:
    """Resolve a profile into its effective instructions and skill metadata.

    Use this when an agent needs the complete, ready-to-use configuration for
    a named profile: the merged instructions text plus the list of skills
    (name and description) that profile enables. Use `registry_search`
    instead when you know a keyword but not which profile or document
    contains it; use `skill_run` afterward to actually execute one of the
    returned skills.

    Read-only. Raises an error if the profile is unknown, references a
    skill that does not exist, or its `skills` entry is not a list.

    Returns `{"profile": str, "instructions": str, "skills": [{"name": str,
    "description": str}, ...]}`.
    """
    selected = registry.profile(profile)
    configured_skills = selected.get("skills", [])
    available = {skill.name: skill for skill in registry.skills()}
    if not isinstance(configured_skills, list):
        raise RegistryError(f"Profile skills must be a list: {profile}")
    missing = [name for name in configured_skills if name not in available]
    if missing:
        raise RegistryError(f"Profile references unknown skills: {', '.join(missing)}")
    return RegistryResolveResult(
        profile=profile,
        instructions=registry.instructions(profile),
        skills=[
            SkillSummary(name=available[name].name, description=available[name].description)
            for name in configured_skills
        ],
    )


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    )
)
def registry_search(
    query: Annotated[
        str,
        Field(
            description=(
                "Case-insensitive substring to look for. Matching is a plain "
                "text `in` check against each document's full content (no "
                "wildcards, regex, or tokenization). Must not be empty or "
                "whitespace-only."
            )
        ),
    ],
) -> list[SearchMatch]:
    """Search instruction, skill, and prompt documents for a keyword.

    Use this read-only tool when you know a keyword or phrase but not which
    profile or document contains it. Use `registry_resolve` instead when you
    already know the profile name and need its complete effective
    configuration. Searches every `*.md` file under the registry's
    `instructions/`, `skills/`, and `prompts/` directories.

    Raises an error if `query` is empty after trimming whitespace.

    Returns a list of `{"path": str, "excerpt": str}` matches, one per
    matching file, ordered by path. An empty list means no document
    contained the query.
    """
    return [SearchMatch.model_validate(match) for match in registry.search(query)]


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=True,
    )
)
def skill_run(
    skill_name: Annotated[
        str,
        Field(
            description=(
                "Exact skill name matching a `skills/<name>/SKILL.md` "
                "directory that is registered under the manifest's "
                "`runners:` mapping. Use `registry_resolve` or "
                "`registry_search` to discover valid names; unregistered "
                "or unknown names are rejected before any code runs."
            )
        ),
    ],
    payload: Annotated[
        dict[str, Any],
        Field(
            description=(
                "JSON object of arguments passed through to the skill's "
                "runner function. The accepted fields are defined by each "
                "skill. Call skill_describe for its declared schema or consult "
                "SKILL.md (via the `skills://{name}/manifest` "
                "resource) for the expected shape. Must be a JSON object, "
                "not a list or scalar."
            )
        ),
    ],
) -> SkillRunResult:
    """Run one allow-listed skill directly, reloading it if its source changed.

    Use this to execute a single named skill once, synchronously, in the
    current process. Use `orchestration_route` instead when the skill must
    run against a specific agent target or be broadcast to every known
    agent. This tool never imports an arbitrary module name supplied by the
    caller: only runners declared in the manifest's allow list can execute.

    Side effects depend entirely on the skill being run; some skills read
    or write shared state, call other tools, or reach external systems.
    Raises an error if `skill_name` is not allow-listed, `payload` is not an
    object, or the skill implementation itself raises.

    Returns `{"skill": str, **<skill's own result fields>}`.
    """
    return SkillRunResult.model_validate(executor.run(skill_name, payload))


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=True,
    )
)
def orchestration_route(
    target: Annotated[
        AgentTarget,
        Field(
            description=(
                "Delivery target for the skill run. \"claude\", \"copilot\", "
                "and \"other\" each run the skill exactly once, addressed to "
                "that agent. \"broadcast\" runs the skill independently once "
                "per known agent (\"claude\", \"copilot\", \"other\"); one "
                "recipient's failure does not stop the others."
            )
        ),
    ],
    skill_name: Annotated[
        str,
        Field(
            description=(
                "Exact skill name matching a `skills/<name>/SKILL.md` "
                "directory that is registered under the manifest's "
                "`runners:` mapping, identical in meaning to the "
                "`skill_name` parameter of `skill_run`."
            )
        ),
    ],
    payload: Annotated[
        dict[str, Any],
        Field(
            description=(
                "JSON object of arguments passed through to the skill's "
                "runner function for every recipient. The accepted fields "
                "are defined by each skill's own SKILL.md document; consult "
                "that document (via the `skills://{name}/manifest` "
                "resource) for the expected shape. Must be a JSON object, "
                "not a list or scalar."
            )
        ),
    ],
) -> OrchestrationRouteResult:
    """Route one skill to an agent target, executing it once per recipient.

    Use this instead of `skill_run` whenever the caller needs to address a
    specific agent host or fan out to every known agent with `broadcast`.
    For a single target the skill runs once, synchronously, exactly like
    `skill_run`. For `broadcast` the skill runs independently for each known
    agent in-process; a failure for one recipient is captured and does not
    prevent execution for the others, and execution is not parallelized
    across recipients.

    Side effects depend entirely on the skill being run, same as
    `skill_run`. Raises an error only if `target` is not one of the
    supported values; per-recipient skill failures are captured in the
    response instead of raising.

    Returns `{"target": str, "recipients": [str, ...], "executions":
    {recipient: <skill result>, ...}, "errors": {recipient: str, ...},
    "delivery": "per-recipient-executions", "succeeded": [str, ...],
    "failed": [str, ...]}`.
    """
    return OrchestrationRouteResult.model_validate(
        orchestrator.route(target, skill_name, payload)
    )


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    )
)
def hook_list() -> HookListResult:
    """List canonical lifecycle events and their configured handlers.

    Read-only; makes no changes and has no parameters. Use this to discover
    which lifecycle events (e.g. `session_start`, `pre_tool_use`) exist and
    which handler references the registry runs for each before calling
    `hook_emit` to fire one. See `hook_emit` to actually dispatch an event.

    Returns `{"events": [{"event": str, "handlers": [str, ...]}, ...],
    "rootSessionsOnly": [str, ...]}`, where `rootSessionsOnly` lists events
    that are skipped when raised from a sub-agent session.
    """
    return HookListResult.model_validate(hooks.events())


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=True,
    )
)
def hook_emit(
    event: Annotated[
        str,
        Field(
            description=(
                "Lifecycle event name. Accepts the canonical snake_case "
                "names returned by `hook_list` (e.g. \"session_start\", "
                "\"pre_tool_use\") as well as the camelCase/PascalCase "
                "spellings used by Copilot and Claude Code hosts (e.g. "
                "\"SessionStart\"), which are normalized automatically."
            )
        ),
    ],
    payload: Annotated[
        dict[str, Any],
        Field(
            description=(
                "JSON object describing the event context, typically "
                "including a session identifier and agent type field so the "
                "dispatcher can normalize and deduplicate it. Serialized "
                "size must not exceed 64 KiB."
            )
        ),
    ],
) -> HookEmitResult:
    """Dispatch a lifecycle event from any host that cannot call hooks directly.

    Use this when a host or script needs to raise a lifecycle event (such as
    session start/end or a tool-use boundary) without the event arriving
    through the host's native hook mechanism. See `hook_list` first to see
    which events and handlers are configured.

    Idempotent per session: at most one record is stored per
    `(event, session_id)` pair, so repeat delivery of the same event for the
    same session is a no-op rather than re-running handlers. Events raised
    from a sub-agent are silently skipped for events marked
    `rootSessionsOnly` by `hook_list`, to avoid a session-summary hook
    spawning agents that summarize themselves. Handler failures are
    contained and never raise back to the caller. May have external side
    effects if a configured handler does (e.g. writing files, calling other
    tools).

    Returns a response shape both hosts understand, including whether the
    event was newly stored.
    """
    return HookEmitResult.model_validate(hooks.dispatch(event, payload))


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    )
)
def journal_recent(
    limit: Annotated[
        int,
        Field(
            ge=1,
            le=50,
            description=(
                "Maximum number of most-recent session summaries to return, "
                "from 1 to 50 inclusive."
            ),
        ),
    ] = 5,
) -> list[JournalEntry]:
    """Return recent session summaries recorded by session-end hooks.

    Read-only. Use this to see what prior sessions accomplished, most
    recent first, typically to give a new session continuity context. Each
    session appears at most once, written once by its `session_end` hook
    handler via `hook_emit`; there is no tool to add or edit entries
    directly.

    Raises an error if `limit` is outside 1-50.

    Returns a list of `{"sessionId": str, "summary": str, "tags": [str,
    ...], "createdAt": str}`, newest first. An empty list means no session
    has been journaled yet.
    """
    return [JournalEntry.model_validate(entry) for entry in state.recent_journal(limit)]


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    )
)
def state_get(
    namespace: Annotated[
        str,
        Field(
            min_length=1,
            max_length=128,
            description=(
                "Namespace the value was stored under, 1-128 characters. "
                "Namespaces are free-form strings (e.g. a project or agent "
                "name) used to keep unrelated keys from colliding."
            ),
        ),
    ],
    key: Annotated[
        str,
        Field(
            min_length=1,
            max_length=128,
            description="Key within the namespace, 1-128 characters.",
        ),
    ],
) -> StateGetResult:
    """Read a namespaced value from shared local state.

    Use this to fetch a value previously written with `state_put`. Read-only
    and safe to call speculatively; a missing key is not an error.

    Returns `{"namespace": str, "key": str, "value": <stored JSON value> |
    null}`. `value` is `null` both when nothing was ever stored at that
    namespace/key and when the stored value itself is JSON `null`; there is
    no separate "not found" signal.
    """
    return StateGetResult(
        namespace=namespace,
        key=key,
        value=state.get(namespace, key),
    )


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=False,
        destructive_hint=True,
        idempotent_hint=False,
        open_world_hint=False,
    )
)
def state_put(
    namespace: Annotated[
        str,
        Field(
            min_length=1,
            max_length=128,
            description=(
                "Namespace to store the value under, 1-128 characters. "
                "Namespaces are free-form strings (e.g. a project or agent "
                "name) used to keep unrelated keys from colliding."
            ),
        ),
    ],
    key: Annotated[
        str,
        Field(
            min_length=1,
            max_length=128,
            description="Key within the namespace, 1-128 characters.",
        ),
    ],
    value: Annotated[
        Any,
        Field(
            description=(
                "Any JSON-serializable value (object, array, string, "
                "number, boolean, or null) to store. Its JSON-serialized "
                "form must not exceed 64 KiB."
            )
        ),
    ],
) -> StatePutResult:
    """Write a namespaced value to shared local state and audit the mutation.

    This is an upsert: writing to an existing `(namespace, key)` pair
    silently overwrites the previous value rather than erroring or merging,
    so the prior value is unrecoverable once overwritten (unless a copy was
    read first with `state_get`). Calling it twice with the same arguments
    leaves state in the same end result (idempotent), but each call is
    still recorded as a separate entry in the local audit log. Local-only:
    no external systems are contacted.

    Raises an error if `namespace` or `key` are empty or exceed 128
    characters, or if the serialized `value` exceeds 64 KiB.
    """
    result = state.put(namespace, key, value)
    logger.info(
        "Updated shared state",
        extra={"fields": {"namespace": namespace, "key": key}},
    )
    return StatePutResult.model_validate(result)


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=False,
    )
)
def lifecycle_submit_candidate(
    name: Annotated[
        str,
        Field(
            min_length=1,
            max_length=128,
            description="Display name of the local runner candidate (1-128 characters).",
        ),
    ],
    source_path: Annotated[
        str,
        Field(
            min_length=1,
            description="Existing directory on the server to copy into quarantine. Use a dedicated source folder.",
        ),
    ],
    source_revision: Annotated[
        str,
        Field(
            min_length=1,
            description="Source revision label for tracking. Defaults to local and does not prove provenance.",
        ),
    ] = "local",
    runner_module: Annotated[
        str | None, Field(description="Optional proposed Python module name. Submission does not import it.")
    ] = None,
    runner_function: Annotated[
        str | None, Field(description="Optional proposed entry point within the runner module.")
    ] = None,
    environment_identity: Annotated[
        dict[str, Any], Field(description="JSON metadata describing the proposed runtime environment.")
    ] = {},
    requested_capabilities: Annotated[
        dict[str, Any],
        Field(description="JSON description of requested capabilities. Does not grant permissions."),
    ] = {},
) -> dict[str, Any]:
    """Copy a local runner directory into quarantine and return its candidate record.

    Each call creates a new ID. Avoid blind retries. Use lifecycle_status for
    existing records or authority_submit_candidate for service-owned review."""
    candidate = lifecycle.create_candidate(
        name=name,
        component_type="runner",
        source_revision=source_revision,
        source_path=Path(source_path),
        environment_identity=environment_identity,
        requested_capabilities=requested_capabilities,
        runner_module=runner_module,
        runner_function=runner_function,
    )
    return candidate.to_dict()


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=False,
    )
)
def lifecycle_record_validation(
    candidate_id: Annotated[
        str, Field(min_length=1, description="Local candidate ID returned by lifecycle_submit_candidate.")
    ],
    status: Annotated[
        str,
        Field(description="Unverified claim: Passed, Failed, Incomplete, Not run, or Not applicable"),
    ],
    evidence: Annotated[
        dict[str, Any],
        Field(
            description="JSON supporting the caller claim. This is unverified and cannot authorize activation."
        ),
    ] = {},
) -> dict[str, Any]:
    """Record an unverified claim for a local candidate and return its report.

    Each submission adds a record. Even a claimed pass remains Incomplete and
    ineligible. Use authority_request_validation for service-generated evidence."""
    return lifecycle.store_validation(candidate_id, status, evidence)


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    )
)
def lifecycle_status(
    candidate_id: Annotated[
        str, Field(min_length=1, description="Local candidate ID returned by lifecycle_submit_candidate.")
    ],
) -> dict[str, Any]:
    """Read the local candidate, report, approval and activation status without changes.

    Unknown IDs fail. For service-owned candidates use authority_status."""
    return lifecycle.status(candidate_id)


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    )
)
def lifecycle_activate(
    candidate_id: Annotated[
        str, Field(min_length=1, description="Local candidate ID returned by lifecycle_submit_candidate.")
    ],
) -> dict[str, Any]:
    """Disabled: generated publication and activation are unconditionally refused."""
    return lifecycle.publish(candidate_id, lifecycle.restriction_verifier).to_dict()


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=True,
    )
)
def lifecycle_execute(
    candidate_id: Annotated[
        str, Field(min_length=1, description="Local candidate ID returned by lifecycle_submit_candidate.")
    ],
    payload: Annotated[
        dict[str, Any],
        Field(
            description="Proposed JSON input. Generated execution is disabled and this input will not run."
        ),
    ],
) -> dict[str, Any]:
    """Disabled: generated execution is unconditionally refused."""
    return lifecycle.execute(candidate_id, payload)


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=False,
        destructive_hint=True,
        idempotent_hint=False,
        open_world_hint=False,
    )
)
def lifecycle_revoke(
    candidate_id: Annotated[
        str, Field(min_length=1, description="Local candidate ID returned by lifecycle_submit_candidate.")
    ],
) -> dict[str, Any]:
    """Revoke an existing local activation and return its revocation record.

    This changes local state. Check lifecycle_status first. A missing or
    already revoked activation fails, so verify status before retrying."""
    return lifecycle.revoke(candidate_id)


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=True,
    )
)
def authority_submit_candidate(
    candidate: Annotated[
        CandidateBundle,
        Field(
            description="Bounded inventory with name, source_revision and relative files containing Base64 bytes."
        ),
    ],
) -> dict[str, Any]:
    """Submit a bundle to the separately installed Windows Authority for review.

    Requires submission access. Retain the service candidate ID from the reply.
    Check status before retrying. For local directories use lifecycle_submit_candidate.
    """
    return submission_request({"operation": "submit", "candidate": candidate.model_dump(mode="json")})


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=False,
        open_world_hint=True,
    )
)
def authority_request_validation(
    candidate_id: Annotated[
        str,
        Field(description="Service candidate ID from authority_submit_candidate, not a local lifecycle ID."),
    ],
) -> dict[str, Any]:
    """Request a static validation job from the installed Windows Authority.

    Requires submission access. The reply acknowledges the request. Check
    authority_status for results before retrying. Caller verdicts are not accepted.
    """
    return submission_request({"operation": "validate", "candidate_id": candidate_id})


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=True,
    )
)
def authority_status(
    candidate_id: Annotated[
        str, Field(description="Service candidate ID returned by authority_submit_candidate.")
    ],
) -> dict[str, Any]:
    """Read service-owned evidence from the installed Windows Authority.

    Requires submission access. Returns the service reply without authorizing
    activation. For a local quarantine record use lifecycle_status.
    """
    return submission_request({"operation": "status", "candidate_id": candidate_id})


def main() -> None:
    configure_logging(DATA_DIR)
    validation = registry.validate()
    if not validation["valid"]:
        raise RegistryError("; ".join(validation["errors"]))
    logger.info(
        "Starting MCP server",
        extra={"fields": {"transport": "stdio", "registry": str(REGISTRY_ROOT)}},
    )
    mcp.run()


if __name__ == "__main__":
    main()
