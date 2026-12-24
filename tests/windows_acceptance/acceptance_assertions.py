from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

BASELINE = "45e7d67ccd60909dc8bac25924b90845fb152c86"
APPROVED_SOURCE = "8fbe3add975cad217fdc9bfd8d0b861d20f80568"
SHA = re.compile(r"[0-9a-f]{40}\Z")
HASH = re.compile(r"[0-9a-f]{64}\Z")
SID = re.compile(r"S-\d-(?:\d+-)*\d+\Z")
OUTCOMES = {"pass", "fail", "blocked", "not executed"}


def canonical_source_inventory(raw: Any) -> dict[str, str]:
    """Normalize a package-only Python inventory for structural comparison."""
    if not isinstance(raw, dict):
        raise ValueError("Source inventory must be a mapping")
    inventory: dict[str, str] = {}
    prefix = "universal_agent_control_plane/"
    for raw_key, raw_hash in raw.items():
        if not isinstance(raw_key, str) or not isinstance(raw_hash, str) or not HASH.fullmatch(raw_hash):
            raise ValueError("Source inventory entries require package-relative paths and SHA-256 values")
        key = raw_key.replace("\\", "/")
        if key.startswith(prefix):
            key = key[len(prefix):]
        if (not key or key.startswith("/") or key.endswith("/") or
                "\\" in key or ".." in Path(key).parts or not key.endswith(".py")):
            raise ValueError("Source inventory contains an invalid or out-of-package path")
        if key in inventory:
            raise ValueError("Source inventory contains duplicate normalized paths")
        inventory[key] = raw_hash
    return dict(sorted(inventory.items()))


@dataclass(frozen=True)
class Assertion:
    id: str
    role: str
    host: str
    expected_result: str
    required_evidence: tuple[str, ...]


def catalog() -> list[Assertion]:
    """Define requirements independently of the observations supplied by a run."""
    rows = [
        Assertion("P01-install", "coordinator", "production",
                  "Unchanged protected installation and preflight pass",
                  ("source", "source_contract", "deployment")),
    ]
    for role in ("authority", "validator", "consumer", "other", "reviewer", "reviewer_other", "unconfigured"):
        rows.append(Assertion(f"P02-{role}", role, "production",
                              "Actual distinct non-administrator Windows identity",
                              ("token",)))
    for role in ("consumer", "other", "reviewer", "reviewer_other", "unconfigured", "validator"):
        rows.extend([
            Assertion(f"P03-{role}", role, "token_probe",
                      "Private records, inventory and sidecars deny read/write/control",
                      ("token", "access", "audit")),
            Assertion(f"P04-{role}", role, "token_probe",
                      "Installation, configuration and service modification denied",
                      ("token", "access")),
        ])
    rows.extend([
        Assertion("P05-consumer", "consumer", "production", "Native submission and status succeed", ("token", "ipc")),
        Assertion("P05-reviewer", "reviewer", "production", "Native report and record-only decision succeed", ("token", "ipc")),
        Assertion("P05-validator", "validator", "production", "Actual Validator identity authenticates Authority", ("token", "ipc")),
        Assertion("P05-wrong-role", "consumer", "production", "Wrong channel identity refused", ("token", "ipc")),
        Assertion("P05-wrong-owner", "other", "production", "Another consumer cannot read the candidate", ("token", "ipc")),
        Assertion("P05-forged-identity", "consumer", "production", "JSON identity cannot replace token identity", ("token", "ipc")),
        Assertion("P06-server-identity", "consumer", "production", "Forged server receives zero candidate bytes", ("token", "ipc", "scm")),
        Assertion("P06-squat", "other", "production", "First-instance squatting prevents Authority startup", ("token", "scm")),
        Assertion("P06-restart", "consumer", "production", "Production services restart and native exchange succeeds", ("token", "ipc", "scm")),
        Assertion("P07-validator", "validator", "production", "Production Validator returns content-bound incomplete evidence", ("token", "ipc", "audit")),
        Assertion("P05-cross-reviewer-challenge", "reviewer_other", "production",
                  "Authorized reviewer B cannot consume A's challenge; A subsequently records exactly one decision",
                  ("token", "ipc", "audit")),
    ])
    for channel in ("submission", "reviewer", "validator"):
        rows.append(Assertion(f"P05-unconfigured-{channel}", "unconfigured", "production",
                              "Unconfigured identity denied native connection before sending application bytes",
                              ("token", "ipc")))
    for operation in ("approve", "publish", "execute", "worker"):
        rows.append(Assertion(f"P08-{operation}", "reviewer" if operation == "approve" else "consumer",
                              "production", "Generated operation unconditionally refuses", ("token", "ipc")))
    for case in ("normal", "partial", "fallback"):
        rows.append(Assertion(f"N01-{case}", "reviewer", "controlled_native",
                              "Native disconnect; one commit; no retry; all channels recover",
                              ("token", "ipc", "trace", "audit", "source")))
    for case in ("read", "write"):
        rows.append(Assertion(f"N02-{case}", "consumer" if case == "read" else "reviewer",
                              "controlled_native", "Native deadline cancels and collects I/O before cleanup",
                              ("token", "ipc", "trace", "audit", "source")))
    for case in ("evidence-binding", "evidence-replay"):
        rows.append(Assertion(f"N03-{case}", "validator", "controlled_native",
                              "Native evidence admission rejects invalid or consumed evidence",
                              ("token", "ipc", "audit")))
    for case in ("challenge-binding", "challenge-replay"):
        rows.append(Assertion(f"N03-{case}", "reviewer", "controlled_native",
                              "Native review rejects wrong, stale or consumed challenge",
                              ("token", "ipc", "audit")))
    for case, expected in (
        ("services", "Owned services stopped gracefully and processes exited"),
        ("processes", "Owned probes, handles and gates released without forced termination"),
        ("resources", "Creation journal resources removed and absence verified"),
    ):
        rows.append(Assertion(f"C01-{case}" if case == "services" else
                              f"C02-{case}" if case == "processes" else f"C03-{case}",
                              "coordinator", "cleanup", expected, ("cleanup",)))
    return rows


def _evidence(root: Path, references: Any) -> set[str]:
    if not isinstance(references, list) or not references:
        raise ValueError("Evidence must be a nonempty reference list")
    kinds: set[str] = set()
    for reference in references:
        if not isinstance(reference, dict) or set(reference) != {"kind", "path", "sha256"}:
            raise ValueError("Malformed evidence reference")
        if not isinstance(reference["path"], str) or not isinstance(reference["kind"], str):
            raise ValueError("Evidence paths and kinds must be strings")
        relative = Path(reference["path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Evidence must remain inside the artifact")
        candidate = root / relative
        if candidate.is_symlink():
            raise ValueError("Evidence links are forbidden")
        candidate.resolve(strict=True).relative_to(root.resolve(strict=True))
        if not HASH.fullmatch(str(reference["sha256"])):
            raise ValueError("Evidence requires a SHA-256 digest")
        if hashlib.sha256(candidate.read_bytes()).hexdigest() != reference["sha256"]:
            raise ValueError("Evidence content changed or digest is wrong")
        kinds.add(reference["kind"])
    return kinds


def validate_report(raw: dict[str, Any], root: Path, sha: str) -> dict[str, Any]:
    """Validate trusted coordinator observations; this is not OS attestation."""
    errors: list[str] = []
    identities = raw.get("identities", {})
    if not isinstance(identities, dict):
        identities = {}
        errors.append("Identities must be a mapping")
    expected_roles = {"authority", "validator", "consumer", "other", "reviewer",
                      "reviewer_other", "unconfigured", "coordinator"}
    if set(identities) != expected_roles or any(
        not isinstance(value, str) or not SID.fullmatch(value) for value in identities.values()
    ):
        errors.append("All actual identity bindings are required")
    if len(set(identities.values())) != len(identities):
        errors.append("Identity bindings must be distinct")
    if any(identities.get(role) in {"S-1-5-18", "S-1-5-32-544"} for role in expected_roles - {"coordinator"}):
        errors.append("System/Administrators cannot be application roles")
    if not SHA.fullmatch(sha) or raw.get("sha") != sha or raw.get("baseline") != BASELINE:
        errors.append("Exact reviewed SHA and historical production baseline required")
    if raw.get("approved_source_revision") != APPROVED_SOURCE:
        errors.append("Pinned approved production source revision required")
    if raw.get("tested_checkout_sha") != sha:
        errors.append("Exact tested checkout SHA is required separately from the approved source")
    source_contract = raw.get("source_contract")
    if not isinstance(source_contract, dict):
        errors.append("Source contract provenance is required")
    else:
        if source_contract.get("historical_baseline") != BASELINE:
            errors.append("Source contract has the wrong historical baseline")
        if source_contract.get("approved_source_revision") != APPROVED_SOURCE:
            errors.append("Source contract has the wrong approved source revision")
        if source_contract.get("checked_out_sha") != sha:
            errors.append("Source contract checkout SHA differs from the tested SHA")
        if source_contract.get("source_guard") != "pass":
            errors.append("Pinned source guard did not pass")
        if source_contract.get("working_tree_matches_approved_revision") is not True:
            errors.append("Working-tree source does not match the pinned approved source")
        if source_contract.get("committed_checkout_matches_approved_revision") is not True:
            errors.append("Committed checkout source does not match the pinned approved source")
        if source_contract.get("installed_source_matches_approved_revision") is not True:
            errors.append("Installed source does not match the pinned approved source")
        if source_contract.get("untracked_source_files"):
            errors.append("Untracked source files are prohibited")
    if raw.get("fixture_result") != "success" or raw.get("execution_kind") != "native":
        errors.append("Passing fixtures and native execution classification required")
    setup_diagnostic = raw.get("setup_diagnostic")
    if setup_diagnostic is not None and not isinstance(setup_diagnostic, dict):
        errors.append("Process/token setup diagnostic must be a mapping")
    if raw.get("production_checkpoint_passed") is not True:
        errors.append("Production-host checkpoint did not pass")
    if raw.get("journal_errors"):
        errors.append("Coordinator recorded an unresolved failure")
    supplied = raw.get("assertions", [])
    by_id: dict[str, dict[str, Any]] = {}
    if not isinstance(supplied, list):
        supplied = []
        errors.append("Assertions must be a list")
    known = {row.id for row in catalog()}
    for item in supplied:
        if not isinstance(item, dict) or item.get("id") not in known:
            errors.append("Unknown or malformed assertion")
            continue
        if item["id"] in by_id:
            errors.append(f"Duplicate assertion: {item['id']}")
        by_id[item["id"]] = item
    rows: list[dict[str, Any]] = []
    for spec in catalog():
        row = by_id.get(spec.id)
        problems: list[str] = []
        outcome = row.get("outcome") if row else "not executed"
        if outcome not in OUTCOMES:
            outcome = "fail"
            problems.append("Unknown outcome")
        if row:
            if row.get("host") != spec.host or row.get("expected_result") != spec.expected_result:
                problems.append("Wrong host or expected result")
            unexecuted = (
                outcome in {"blocked", "not executed"}
                and row.get("expected_sid") == ""
                and row.get("observed_sid") == ""
                and row.get("evidence") == []
            )
            if not unexecuted and (
                row.get("expected_sid") != identities.get(spec.role)
                or row.get("observed_sid") != identities.get(spec.role)
            ):
                problems.append("Wrong or missing independently observed identity")
            try:
                kinds = set() if unexecuted else _evidence(root, row.get("evidence"))
                if not unexecuted and not set(spec.required_evidence).issubset(kinds):
                    problems.append("Missing required evidence kinds")
                if not unexecuted and spec.id == "P01-install":
                    refs = {
                        reference["kind"]: reference
                        for reference in row["evidence"]
                        if isinstance(reference, dict)
                    }
                    source_ref = refs.get("source")
                    contract_ref = refs.get("source_contract")
                    deployment_ref = refs.get("deployment")
                    if source_ref is None or contract_ref is None or deployment_ref is None:
                        problems.append("P01 source or provenance proof reference is missing")
                    else:
                        source_proof = json.loads(
                            (root / source_ref["path"]).read_text(encoding="utf-8-sig")
                        )
                        proof_contract = json.loads(
                            (root / contract_ref["path"]).read_text(encoding="utf-8-sig")
                        )
                        deployment_proof = json.loads(
                            (root / deployment_ref["path"]).read_text(encoding="utf-8-sig")
                        )
                        if not isinstance(source_proof, dict) or not isinstance(source_proof.get("files"), dict):
                            problems.append("P01 installed source proof is missing or malformed")
                        if not isinstance(proof_contract, dict):
                            problems.append("P01 source contract proof is missing")
                        elif (
                            proof_contract.get("historical_baseline") != BASELINE
                            or proof_contract.get("approved_source_revision") != APPROVED_SOURCE
                            or proof_contract.get("checked_out_sha") != sha
                            or proof_contract.get("source_guard") != "pass"
                            or proof_contract.get("working_tree_matches_approved_revision") is not True
                            or proof_contract.get("committed_checkout_matches_approved_revision") is not True
                            or proof_contract.get("installed_source_matches_approved_revision") is not True
                            or proof_contract.get("untracked_source_files")
                        ):
                            problems.append("P01 source contract proof is mismatched")
                        if not isinstance(deployment_proof, dict) or not isinstance(
                            deployment_proof.get("approved_source"), dict
                        ):
                            problems.append("P01 approved source inventory is missing")
                        if isinstance(source_proof, dict) and isinstance(source_proof.get("files"), dict) and isinstance(
                            deployment_proof, dict
                        ) and isinstance(deployment_proof.get("approved_source"), dict):
                            try:
                                installed = canonical_source_inventory(source_proof["files"])
                                approved = canonical_source_inventory(deployment_proof["approved_source"])
                                if installed != approved:
                                    problems.append("P01 installed and approved source inventories differ")
                            except (ValueError, TypeError) as exc:
                                problems.append(str(exc))
            except (ValueError, OSError, TypeError) as exc:
                problems.append(str(exc))
        if problems:
            outcome = "fail"
            errors.extend(f"{spec.id}: {problem}" for problem in problems)
        if outcome != "pass":
            errors.append(f"{spec.id}: {outcome}")
        rows.append({**asdict(spec), "outcome": outcome, "problems": problems,
                     "observed_sid": row.get("observed_sid") if row else None})
    return {"schema_version": 1, "sha": sha, "baseline": BASELINE,
            "approved_source_revision": APPROVED_SOURCE, "tested_checkout_sha": sha,
            "source_contract": source_contract if isinstance(source_contract, dict) else {},
            "setup_diagnostic": setup_diagnostic if isinstance(setup_diagnostic, dict) else {},
            "eligible_for_acceptance": not errors, "errors": errors, "assertions": rows,
            "generated_operations_enabled": False}


def upload_receipt(outcome: str, artifact_id: str, digest: str) -> dict[str, str]:
    if outcome != "success" or not artifact_id.isdecimal() or int(artifact_id) <= 0 or not HASH.fullmatch(digest):
        raise ValueError("Successful upload with nonempty artifact ID and SHA-256 digest required")
    return {"id": artifact_id, "digest": digest}


def result_index(report: dict[str, Any], sha: str, fixture_result: str,
                 fixture: dict[str, str], evidence: dict[str, str]) -> dict[str, Any]:
    if report.get("sha") != sha or not SHA.fullmatch(sha):
        raise ValueError("Final index SHA differs from reviewed commit")
    if report.get("eligible_for_acceptance") is not True or fixture_result != "success":
        raise ValueError("All assertions, cleanup and fixtures must pass")
    rows = report.get("assertions", [])
    if (report.get("schema_version") != 1 or report.get("baseline") != BASELINE
            or report.get("approved_source_revision") != APPROVED_SOURCE
            or report.get("tested_checkout_sha") != sha
            or report.get("errors") != [] or report.get("generated_operations_enabled") is not False
            or not isinstance(rows, list) or len(rows) != len(catalog())
            or {row["id"] for row in rows} != {row.id for row in catalog()}
            or any(row["outcome"] != "pass" for row in rows)):
        raise ValueError("Final index requires the complete validated assertion report")
    upload_receipt("success", fixture["id"], fixture["digest"])
    upload_receipt("success", evidence["id"], evidence["digest"])
    return {"sha": sha, "baseline": BASELINE,
            "approved_source_revision": APPROVED_SOURCE, "tested_checkout_sha": sha,
            "eligible_for_acceptance": True,
            "fixtures": fixture, "evidence": evidence, "generated_operations_enabled": False}


def write_report(result: dict[str, Any], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    suite = ET.Element("testsuite", name="windows-native-acceptance",
                       tests=str(len(result["assertions"])),
                       failures=str(sum(row["outcome"] != "pass" for row in result["assertions"])))
    for row in result["assertions"]:
        case = ET.SubElement(suite, "testcase", name=row["id"], classname=row["host"])
        if row["outcome"] != "pass":
            ET.SubElement(case, "failure", message=row["outcome"]).text = "; ".join(row["problems"])
    ET.ElementTree(suite).write(output.with_suffix(".xml"), encoding="utf-8", xml_declaration=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Failure-closed Windows acceptance evidence validator")
    parser.add_argument("command", choices=("catalog", "report", "index", "gate"))
    parser.add_argument("--input", type=Path)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--sha", default="")
    parser.add_argument("--fixture-result", default="")
    for name in ("fixture", "evidence", "index"):
        parser.add_argument(f"--{name}-outcome", default="")
        parser.add_argument(f"--{name}-id", default="")
        parser.add_argument(f"--{name}-digest", default="")
    args = parser.parse_args()
    if args.command == "catalog":
        print(json.dumps([asdict(row) for row in catalog()]))
        return
    try:
        if args.input is None:
            raise ValueError("Input evidence is required")
        raw = json.loads(args.input.read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict):
            raise ValueError("Input must be an object")
        if args.command == "report":
            if args.root is None or args.output is None:
                raise ValueError("Report root/output required")
            result = validate_report(raw, args.root, args.sha)
            write_report(result, args.output)
            raise SystemExit(0 if result["eligible_for_acceptance"] else 1)
        if args.command == "index":
            if args.output is None:
                raise ValueError("Index output required")
            fixture = upload_receipt(args.fixture_outcome, args.fixture_id, args.fixture_digest)
            evidence = upload_receipt(args.evidence_outcome, args.evidence_id, args.evidence_digest)
            result = result_index(raw, args.sha, args.fixture_result, fixture, evidence)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
            return
        receipt = upload_receipt(args.index_outcome, args.index_id, args.index_digest)
        if (raw.get("eligible_for_acceptance") is not True or raw.get("sha") != args.sha
                or raw.get("baseline") != BASELINE
                or raw.get("approved_source_revision") != APPROVED_SOURCE
                or raw.get("tested_checkout_sha") != args.sha):
            raise ValueError("Index does not permit acceptance of this SHA")
        if (os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("GITHUB_SHA") != args.sha
                or os.environ.get("GITHUB_REPOSITORY") != "Alan-VZ/universal-agent-control-plane"
                or os.environ.get("GITHUB_REF") != "refs/heads/review/lifecycle-authority-containment"
                or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
                or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"):
            raise ValueError("Final acceptance requires the actual GitHub workflow context")
        upload_receipt("success", raw["fixtures"]["id"], raw["fixtures"]["digest"])
        upload_receipt("success", raw["evidence"]["id"], raw["evidence"]["digest"])
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if not summary:
            raise ValueError("Final workflow summary is required")
        with Path(summary).open("a", encoding="utf-8") as stream:
            stream.write(f"Native acceptance for `{args.sha}`; generated operations remain disabled.\n\n")
            for name, item in (("fixtures", raw["fixtures"]), ("evidence", raw["evidence"]), ("index", receipt)):
                stream.write(f"- {name}: artifact {item['id']}, SHA-256 `{item['digest']}`\n")
    except (ValueError, OSError, KeyError, TypeError) as exc:
        if args.command == "index" and args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps({"sha": args.sha, "eligible_for_acceptance": False,
                                               "errors": [str(exc)], "generated_operations_enabled": False},
                                              indent=2), encoding="utf-8")
        print(f"Acceptance refused: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
