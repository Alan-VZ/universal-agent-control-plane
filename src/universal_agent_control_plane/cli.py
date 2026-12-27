from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config_paths import configured_path
from .global_install import GlobalInstaller


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="uacp",
        description="Manage the Universal Agent Control Plane",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)
    install = subcommands.add_parser(
        "install-global",
        help="Install global instructions, skills, and MCP configuration",
    )
    install.add_argument(
        "--skip-claude-mcp",
        action="store_true",
        help="Do not run Claude CLI MCP registration",
    )
    install.add_argument(
        "--dry-run",
        action="store_true",
        help="Show intended destinations and conflicts without writing files",
    )
    sync = subcommands.add_parser(
        "sync-global",
        help="Reconcile managed global files and links with the registry",
    )
    sync.add_argument(
        "--dry-run",
        action="store_true",
        help="Show intended destinations and conflicts without writing files",
    )
    subcommands.add_parser(
        "status",
        help="Check global instruction, skill, and MCP installation",
    )
    subcommands.add_parser(
        "doctor",
        help="Alias for status with installation diagnostics",
    )
    subcommands.add_parser(
        "uninstall-global",
        help="Remove only content and links managed by UACP",
    )
    lifecycle_submit = subcommands.add_parser(
        "lifecycle-submit",
        help="Submit one runner candidate into quarantine",
    )
    lifecycle_submit.add_argument("name")
    lifecycle_submit.add_argument("source_path")
    lifecycle_submit.add_argument("--source-revision", default="local")
    lifecycle_submit.add_argument("--runner-module")
    lifecycle_submit.add_argument("--runner-function")
    lifecycle_submit.add_argument("--environment-json", default="{}")
    lifecycle_submit.add_argument("--capabilities-json", default="{}")

    lifecycle_validate = subcommands.add_parser(
        "lifecycle-validate",
        help="Submit unverified validation evidence for inspection",
    )
    lifecycle_validate.add_argument("candidate_id")
    lifecycle_validate.add_argument(
        "status",
        choices=["Passed", "Failed", "Incomplete", "Not run", "Not applicable"],
    )
    lifecycle_validate.add_argument("--evidence-json", default="{}")

    lifecycle_status = subcommands.add_parser(
        "lifecycle-status",
        help="Read candidate lifecycle status",
    )
    lifecycle_status.add_argument("candidate_id")

    lifecycle_report = subcommands.add_parser(
        "lifecycle-report",
        help="Read a candidate standard review report",
    )
    lifecycle_report.add_argument("candidate_id")

    lifecycle_approve = subcommands.add_parser(
        "lifecycle-approve",
        help="Disabled: trusted administrative approval is not implemented",
    )
    lifecycle_approve.add_argument("candidate_id")
    lifecycle_approve.add_argument("--reviewer")
    lifecycle_approve.add_argument("--approval-token")
    lifecycle_approve.add_argument("--granted-capabilities-json", default="{}")
    lifecycle_approve.add_argument("--policy-version", default="pilot-v1")

    lifecycle_publish = subcommands.add_parser(
        "lifecycle-publish",
        help="Disabled: generated publication and activation are unavailable",
    )
    lifecycle_publish.add_argument("candidate_id")

    lifecycle_execute = subcommands.add_parser(
        "lifecycle-execute",
        help="Disabled: restricted generated execution is not implemented",
    )
    lifecycle_execute.add_argument("candidate_id")
    lifecycle_execute.add_argument("--payload-json", default="{}")

    lifecycle_revoke = subcommands.add_parser(
        "lifecycle-revoke",
        help="Revoke an active lifecycle candidate",
    )
    lifecycle_revoke.add_argument("candidate_id")
    hook = subcommands.add_parser(
        "hook",
        help="Dispatch a lifecycle event read as JSON on stdin",
    )
    hook.add_argument("event", help="Canonical or host event name, such as session_end")
    return parser


def _run_hook(event: str) -> dict[str, object]:
    """Dispatch a hook delivered on stdin by a host command hook.

    A command hook must never break the session that fired it, so any
    failure is reported as data and the process still exits successfully.
    """
    from .hooks import HookDispatcher, HookError
    from .server import executor, registry, state

    raw = sys.stdin.read().strip()
    try:
        payload = json.loads(raw) if raw else {}
    except json.JSONDecodeError as exc:
        return {"handled": False, "error": f"Invalid JSON on stdin: {exc}"}
    if not isinstance(payload, dict):
        return {"handled": False, "error": "Hook payload must be a JSON object"}
    try:
        return HookDispatcher(registry, executor, state).dispatch(event, payload)
    except (HookError, ValueError, OSError) as exc:
        return {"handled": False, "error": str(exc)}


def _lifecycle_store(project_root: Path):
    from .component_lifecycle import ComponentLifecycleStore

    data_dir = configured_path("UACP_DATA_DIR", project_root / ".data")
    return ComponentLifecycleStore(data_dir)


def _json_argument(value: str, label: str) -> dict[str, object]:
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{label} must be valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"{label} must be a JSON object")
    return parsed


def main() -> None:
    arguments = build_parser().parse_args()
    if arguments.command == "hook":
        print(json.dumps(_run_hook(arguments.event), ensure_ascii=True))
        return

    project_root = Path(__file__).resolve().parents[2]
    if arguments.command.startswith("lifecycle-"):
        from .component_lifecycle import GENERATED_LIFECYCLE_DISABLED, LifecycleError

        try:
            if arguments.command in {
                "lifecycle-approve", "lifecycle-publish", "lifecycle-execute"
            }:
                raise LifecycleError(GENERATED_LIFECYCLE_DISABLED)
            lifecycle = _lifecycle_store(project_root)
            if arguments.command == "lifecycle-submit":
                result = lifecycle.create_candidate(
                    name=arguments.name,
                    component_type="runner",
                    source_revision=arguments.source_revision,
                    source_path=Path(arguments.source_path),
                    environment_identity=_json_argument(
                        arguments.environment_json,
                        "environment JSON",
                    ),
                    requested_capabilities=_json_argument(
                        arguments.capabilities_json,
                        "capabilities JSON",
                    ),
                    runner_module=arguments.runner_module,
                    runner_function=arguments.runner_function,
                ).to_dict()
            elif arguments.command == "lifecycle-validate":
                result = lifecycle.store_validation(
                    arguments.candidate_id,
                    arguments.status,
                    _json_argument(arguments.evidence_json, "evidence JSON"),
                )
            elif arguments.command == "lifecycle-status":
                result = lifecycle.status(arguments.candidate_id)
            elif arguments.command == "lifecycle-report":
                report = lifecycle.report(arguments.candidate_id)
                if report is None:
                    raise LifecycleError("Candidate does not have a review report")
                result = report
            elif arguments.command == "lifecycle-revoke":
                result = lifecycle.revoke(arguments.candidate_id)
            else:
                raise LifecycleError(f"Unsupported lifecycle command: {arguments.command}")
        except (LifecycleError, ValueError, OSError) as exc:
            print(json.dumps({"handled": False, "error": str(exc)}, ensure_ascii=True))
            raise SystemExit(1) from exc
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return

    installer = GlobalInstaller(project_root, Path(sys.executable))
    if arguments.command in {"install-global", "sync-global"}:
        if arguments.dry_run:
            result = installer.plan()
        else:
            configure_claude = (
                arguments.command == "install-global"
                and not getattr(arguments, "skip_claude_mcp", False)
            )
            result = installer.install(configure_claude_mcp=configure_claude)
    elif arguments.command == "uninstall-global":
        result = installer.uninstall()
    else:
        result = installer.status()
    print(json.dumps(result, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
