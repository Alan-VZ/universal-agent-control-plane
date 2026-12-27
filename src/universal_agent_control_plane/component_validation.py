from __future__ import annotations

import ast
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from .authority_models import CandidateBundle, CheckResult, MAX_FRAME_BYTES, ValidationEvidence


def canonical_digest(value: Any) -> str:
    encoded = json.dumps(
        value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def bundle_digest(bundle: CandidateBundle) -> str:
    manifest = [
        {"path": entry.path, "sha256": hashlib.sha256(entry.content()).hexdigest(),
         "size": len(entry.content())}
        for entry in sorted(bundle.files, key=lambda entry: entry.path)
    ]
    return canonical_digest(manifest)


def validator_toolchain_digest() -> str:
    """Identify this validator implementation and its interpreter, not a runner environment."""
    return canonical_digest({
        "validator": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "schemas": hashlib.sha256(
            Path(__file__).with_name("authority_models.py").read_bytes()
        ).hexdigest(),
        "interpreter": hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest(),
        "python": list(sys.version_info[:3]),
    })


def validate_static_inventory(
    job_id: str, bundle: CandidateBundle, policy_digest: str,
) -> ValidationEvidence:
    """Parse inventory bytes without importing or executing candidate code."""
    errors: list[str] = []
    python_files = 0
    for entry in bundle.files:
        if entry.path.lower().endswith(".py"):
            python_files += 1
            try:
                ast.parse(entry.content(), filename=entry.path)
            except (SyntaxError, ValueError, UnicodeError, RecursionError) as exc:
                errors.append(f"{entry.path}: {type(exc).__name__}")
    checks = [
        CheckResult(check_id="inventory", status="Passed", detail="Bounded, normalized inventory"),
        CheckResult(
            check_id="python-syntax",
            status="Failed" if errors else ("Passed" if python_files else "Incomplete"),
            detail="; ".join(errors)[:4096] if errors else (
                "Python sources parsed; not executed" if python_files else "No Python source supplied"
            ),
        ),
        CheckResult(check_id="skillspector", status="Not run", detail="Scanner execution not accepted"),
        CheckResult(check_id="behavior", status="Not run", detail="Generated tests are not executed"),
        CheckResult(check_id="runtime", status="Not run", detail="Restricted runtime is unavailable"),
    ]
    return ValidationEvidence(
        job_id=job_id, content_digest=bundle_digest(bundle),
        declared_environment_digest=canonical_digest(bundle.declared_environment),
        policy_digest=policy_digest, toolchain_digest=validator_toolchain_digest(), checks=checks,
    )


def parse_skillspector_cli(raw: bytes, exit_code: int) -> CheckResult:
    """Parse captured CLI output only; parsing does not establish evidence provenance."""
    def incomplete(detail: str) -> CheckResult:
        return CheckResult(check_id="skillspector", status="Incomplete", detail=detail)

    if exit_code != 0:
        return incomplete("Scanner did not exit successfully")
    if not raw or len(raw) > MAX_FRAME_BYTES:
        return incomplete("Scanner output is empty or exceeds the frame limit")
    try:
        report = json.loads(raw)
    except (json.JSONDecodeError, UnicodeError, RecursionError):
        return incomplete("Scanner output is not valid JSON")
    if not isinstance(report, dict) or "findings" in report:
        return incomplete("Expected CLI report, not MCP findings")
    completeness = report.get("analysis_completeness")
    metadata = report.get("metadata")
    risk = report.get("risk_assessment")
    issues = report.get("issues")
    if (
        report.get("execution_successful") is not True
        or not isinstance(completeness, dict) or completeness.get("is_complete") is not True
        or not isinstance(metadata, dict) or metadata.get("llm_requested") is not False
        or not isinstance(risk, dict) or not isinstance(risk.get("recommendation"), str)
        or not isinstance(risk.get("max_issue_severity"), str)
        or not isinstance(issues, list)
    ):
        return incomplete("Missing or malformed success/completeness/mode/findings evidence")
    if issues:
        return CheckResult(
            check_id="skillspector", status="Failed",
            detail="Findings require review; aggregate score cannot override findings",
        )
    if risk["recommendation"] != "SAFE" or risk["max_issue_severity"] != "NONE":
        return incomplete("Scanner risk summary does not establish an empty passing scan")
    return CheckResult(
        check_id="skillspector", status="Passed",
        detail="Static CLI checks passed; provenance and full lifecycle eligibility are separate",
    )
