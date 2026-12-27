"""Core fixtures use synthetic SIDs; they do not prove Windows deployment authentication."""

import base64
import json
import sqlite3
from pathlib import Path

import pytest
from pydantic import ValidationError

from universal_agent_control_plane.authority import AuthorityApplication, AuthorityError, AuthorityStore
from universal_agent_control_plane.authority import SQLITE_BUSY_TIMEOUT_SECONDS
from universal_agent_control_plane.authority import Channel
from universal_agent_control_plane.authority_models import (
    AuthorityConfig, AuthorityPolicy, CandidateBundle, EvidenceRequest, InventoryFile,
    MAX_INVENTORY_BYTES, REQUEST_ADAPTER, ReviewRequest,
    ValidationEvidence,
)
from universal_agent_control_plane.component_validation import (
    canonical_digest, parse_skillspector_cli, validate_static_inventory, validator_toolchain_digest,
)

SUBMITTER = "S-1-5-21-101"
REVIEWER = "S-1-5-21-102"
VALIDATOR = "S-1-5-80-103"
AUTHORITY = "S-1-5-80-104"


def _file(path: str, content: bytes) -> InventoryFile:
    return InventoryFile(path=path, content_base64=base64.b64encode(content).decode("ascii"))


def _bundle(source: bytes = b"def run(payload):\n    return {'ok': True}\n") -> CandidateBundle:
    return CandidateBundle(
        name="harmless", source_revision="fixture",
        files=[_file("runner.py", source)], declared_environment={"python": "declared-only"},
        requested_capabilities={"network": "denied"},
    )


@pytest.fixture
def application(tmp_path: Path) -> AuthorityApplication:
    (tmp_path / "inventories").mkdir()
    config = AuthorityConfig(
        state_root=str(tmp_path), install_root="fixture-only",
        authority_sid=AUTHORITY, validator_sid=VALIDATOR,
        submitter_sids=[SUBMITTER], reviewer_sids=[REVIEWER],
        validator_toolchain_digest=validator_toolchain_digest(),
        policy=AuthorityPolicy(version="fixture-policy"),
    )
    return AuthorityApplication(AuthorityStore(config))


def _request(application: AuthorityApplication, channel: Channel, sid: str, **fields: object) -> dict:
    return application.handle(channel, sid, REQUEST_ADAPTER.validate_python(fields))


def _submit(application: AuthorityApplication, bundle: CandidateBundle) -> str:
    return _request(
        application, "submission", SUBMITTER, operation="submit",
        candidate=bundle.model_dump(mode="json"),
    )["candidate_id"]


def _validate(application: AuthorityApplication, candidate_id: str) -> dict:
    _request(application, "submission", SUBMITTER, operation="validate", candidate_id=candidate_id)
    job = _request(application, "validator", VALIDATOR, operation="claim")["job"]
    bundle = CandidateBundle.model_validate(job["candidate"])
    evidence = validate_static_inventory(job["job_id"], bundle, job["policy_digest"])
    _request(
        application, "validator", VALIDATOR,
        operation="evidence", evidence=evidence.model_dump(mode="json"),
    )
    return application.store.report(candidate_id)


def test_static_evidence_is_exact_content_bound_without_execution(
    application: AuthorityApplication, tmp_path: Path,
) -> None:
    marker = tmp_path / "should-not-exist"
    source = f"from pathlib import Path\nPath({str(marker)!r}).write_text('executed')\n".encode()
    candidate_id = _submit(application, _bundle(source))
    result = _validate(application, candidate_id)
    report = result["report"]
    assert report["validation"]["provenance"] == "AuthorityService"
    assert report["validation"]["status"] == "Incomplete"
    checks = {check["check_id"]: check["status"] for check in report["validation"]["evidence"]["checks"]}
    assert checks["python-syntax"] == "Passed"
    assert checks["skillspector"] == checks["behavior"] == checks["runtime"] == "Not run"
    assert report["approval_eligible"] is False and report["activation_eligible"] is False
    assert report["environment_verified"] is False and report["effects"] is None
    assert result["report_digest"] == canonical_digest(report)
    assert not marker.exists()


def test_python_parse_failure_is_authoritative_but_not_execution(application: AuthorityApplication) -> None:
    candidate_id = _submit(application, _bundle(b"def broken(:\n"))
    report = _validate(application, candidate_id)["report"]
    assert report["validation"]["status"] == "Failed"
    assert report["activation_eligible"] is False


def test_missing_python_source_does_not_get_a_passing_syntax_claim() -> None:
    bundle = CandidateBundle(
        name="text-only", source_revision="fixture", files=[_file("notes.txt", b"harmless")],
    )
    result = validate_static_inventory("fixture-job", bundle, "sha256:" + "1" * 64)
    check = next(check for check in result.checks if check.check_id == "python-syntax")
    assert check.status == "Incomplete"


@pytest.mark.parametrize("channel,sid,operation", [
    ("reviewer", SUBMITTER, "review_report"), ("validator", SUBMITTER, "claim"),
    ("submission", REVIEWER, "status"), ("reviewer", "S-1-5-21-999", "review_report"),
])
def test_synthetic_role_checks_refuse_wrong_authenticated_identity(
    application: AuthorityApplication, channel: Channel, sid: str, operation: str,
) -> None:
    candidate_id = _submit(application, _bundle())
    fields = {"operation": operation}
    if operation != "claim":
        fields["candidate_id"] = candidate_id
    with pytest.raises(AuthorityError, match="identity"):
        _request(application, channel, sid, **fields)


def test_caller_identity_and_passing_claim_fields_are_not_request_schema() -> None:
    for request in [
        {"operation": "claim", "authenticated_sid": VALIDATOR},
        {"operation": "validate", "candidate_id": "invented", "status": "Passed", "evidence": {}},
        {"operation": "approve", "reviewer": REVIEWER, "token": "invented"},
    ]:
        with pytest.raises(ValidationError):
            REQUEST_ADAPTER.validate_python(request)


@pytest.mark.parametrize("changed_field", [
    "content_digest", "declared_environment_digest", "policy_digest", "toolchain_digest",
])
def test_evidence_binding_mismatch_is_rejected(
    application: AuthorityApplication, changed_field: str,
) -> None:
    candidate_id = _submit(application, _bundle())
    application.store.request_validation(candidate_id, SUBMITTER)
    job = application.store.claim(VALIDATOR)["job"]
    evidence = validate_static_inventory(
        job["job_id"], CandidateBundle.model_validate(job["candidate"]), job["policy_digest"],
    ).model_dump(mode="json")
    evidence[changed_field] = "sha256:" + "0" * 64
    with pytest.raises(AuthorityError, match="does not match"):
        application.handle("validator", VALIDATOR, EvidenceRequest(
            operation="evidence", evidence=ValidationEvidence.model_validate(evidence),
        ))
    assert application.store.report(candidate_id)["report"]["validation"]["evidence"] is None


def test_validation_job_is_single_use_and_modified_inventory_is_refused(
    application: AuthorityApplication,
) -> None:
    candidate_id = _submit(application, _bundle())
    application.store.request_validation(candidate_id, SUBMITTER)
    job = application.store.claim(VALIDATOR)["job"]
    evidence = validate_static_inventory(
        job["job_id"], CandidateBundle.model_validate(job["candidate"]), job["policy_digest"],
    )
    application.store.accept_evidence(evidence, VALIDATOR)
    with pytest.raises(AuthorityError, match="unconsumed"):
        application.store.accept_evidence(evidence, VALIDATOR)
    path = application.store.inventory_root / candidate_id / "runner.py"
    path.write_bytes(b"changed")
    with pytest.raises(AuthorityError, match="digest changed"):
        application.store.report(candidate_id)


def _review_request(prepared: dict, candidate_id: str, decision: str = "Reject") -> ReviewRequest:
    return ReviewRequest.model_validate({
        "operation": "review", "candidate_id": candidate_id,
        "challenge_id": prepared["challenge_id"], "report_digest": prepared["report_digest"],
        "decision": decision, "reason": "Fixture review; not deployment acceptance",
    })


def test_authenticated_review_is_separate_from_approval_and_is_single_use(
    application: AuthorityApplication,
) -> None:
    candidate_id = _submit(application, _bundle())
    prepared = application.store.review_report(candidate_id, REVIEWER)
    request = _review_request(prepared, candidate_id)
    result = application.handle("reviewer", REVIEWER, request)
    assert result["decision"] == "Reject" and result["activation_eligible"] is False
    with pytest.raises(AuthorityError, match="stale, consumed"):
        application.handle("reviewer", REVIEWER, request)
    prepared = application.store.review_report(candidate_id, REVIEWER)
    with pytest.raises(AuthorityError, match="disabled"):
        application.handle("reviewer", REVIEWER, _review_request(prepared, candidate_id, "Approve"))
    decisions = application.store.report(candidate_id)["review_decisions"]
    assert [item["decision"] for item in decisions] == ["Reject"]


def test_sqlite_request_failure_preserves_transaction_rollback(
    application: AuthorityApplication, monkeypatch: pytest.MonkeyPatch,
) -> None:
    candidate_id = _submit(application, _bundle())
    original = application.store._audit

    def fail_after_insert(*args: object, **kwargs: object) -> None:
        original(*args, **kwargs)
        raise sqlite3.OperationalError("injected audit failure")

    monkeypatch.setattr(application.store, "_audit", fail_after_insert)
    with pytest.raises(sqlite3.OperationalError, match="injected audit failure"):
        application.store.review_report(candidate_id, REVIEWER)

    with application.store._connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM challenges").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM audit WHERE action='review.prepare'").fetchone()[0] == 0


def test_sqlite_busy_timeout_leaves_authority_response_margin(
    application: AuthorityApplication, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import universal_agent_control_plane.authority as authority

    original = authority.sqlite3.connect
    calls = []

    def connect(database: object, timeout: float) -> sqlite3.Connection:
        calls.append((database, timeout))
        return original(database)

    monkeypatch.setattr(authority.sqlite3, "connect", connect)

    with application.store._connect():
        pass

    assert calls == [(application.store.database, SQLITE_BUSY_TIMEOUT_SECONDS)]
    assert 0 < SQLITE_BUSY_TIMEOUT_SECONDS < 5


def test_sqlite_submit_failure_removes_uncommitted_inventory(
    application: AuthorityApplication, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        application.store, "_audit",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            sqlite3.OperationalError("injected submit failure"),
        ),
    )

    with pytest.raises(sqlite3.OperationalError, match="injected submit failure"):
        application.store.submit(_bundle(), SUBMITTER)

    assert list(application.store.inventory_root.iterdir()) == []
    with application.store._connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM candidates").fetchone()[0] == 0


def test_new_validation_request_invalidates_prepared_review(application: AuthorityApplication) -> None:
    candidate_id = _submit(application, _bundle())
    prepared = application.store.review_report(candidate_id, REVIEWER)
    application.store.request_validation(candidate_id, SUBMITTER)
    with pytest.raises(AuthorityError, match="stale"):
        application.handle("reviewer", REVIEWER, _review_request(prepared, candidate_id))


def test_changed_policy_keeps_old_evidence_inspectable_but_not_current(
    application: AuthorityApplication,
) -> None:
    candidate_id = _submit(application, _bundle())
    _validate(application, candidate_id)
    config_values = application.config.model_dump(mode="json")
    config_values["policy"] = {"version": "new-policy", "required_checks": ["inventory"]}
    replacement = AuthorityStore(AuthorityConfig.model_validate(config_values))
    report = replacement.report(candidate_id)["report"]
    assert report["validation"]["evidence"] is not None
    assert report["validation"]["evidence_current"] is False
    assert report["validation"]["status"] == "Incomplete"
    assert report["approval_eligible"] is False


@pytest.mark.parametrize("path", ["..\\outside.py", "C:\\outside.py", "a:stream", "CON.py",
                                 "trailing.\\runner.py", "\\absolute.py", "a//b.py"])
def test_unsafe_windows_inventory_names_are_rejected(path: str) -> None:
    with pytest.raises(ValidationError):
        _file(path, b"harmless")


def test_inventory_collisions_and_exact_byte_limit() -> None:
    for files in [[_file("Runner.py", b""), _file("runner.py", b"")],
                  [_file("a", b""), _file("a\\runner.py", b"")]]:
        with pytest.raises(ValidationError, match="collision"):
            CandidateBundle(name="test", source_revision="fixture", files=files)
    _bundle(b"x" * MAX_INVENTORY_BYTES)
    with pytest.raises(ValidationError, match="byte limit"):
        _bundle(b"x" * (MAX_INVENTORY_BYTES + 1))


@pytest.mark.parametrize("character", ["x", "\u6e2c", "\U0001f600"])
@pytest.mark.parametrize("offset", [-1, 0, 1])
def test_metadata_limit_counts_exact_wire_bytes(character: str, offset: int) -> None:
    metadata = {"declared_environment": {"label": ""}, "requested_capabilities": {}}
    overhead = len(json.dumps(metadata, ensure_ascii=True, allow_nan=False).encode("utf-8"))
    available = 16 * 1024 + offset - overhead
    width = len(json.dumps(character, ensure_ascii=True)) - 2
    metadata["declared_environment"]["label"] = (
        character * (available // width) + "x" * (available % width)
    )
    assert len(json.dumps(metadata, ensure_ascii=True, allow_nan=False).encode("utf-8")) == (
        16 * 1024 + offset
    )
    values = _bundle().model_dump(mode="json")
    values.update(metadata)
    if offset > 0:
        with pytest.raises(ValidationError, match="metadata.*byte limit"):
            CandidateBundle.model_validate(values)
    else:
        assert CandidateBundle.model_validate(values).declared_environment == (
            metadata["declared_environment"]
        )


@pytest.mark.parametrize("value", [float("nan"), float("inf"), {"not-json"}, object()])
def test_non_json_or_non_finite_metadata_is_refused(value: object) -> None:
    values = _bundle().model_dump(mode="json")
    values["requested_capabilities"] = {"value": value}
    with pytest.raises(ValidationError, match="metadata.*finite JSON"):
        CandidateBundle.model_validate(values)


@pytest.mark.parametrize("length", [8000, 8192])
def test_metadata_budget_is_shared_between_both_fields(length: int) -> None:
    values = _bundle().model_dump(mode="json")
    values["declared_environment"] = {"label": "x" * length}
    values["requested_capabilities"] = {"label": "x" * length}
    if length == 8192:
        with pytest.raises(ValidationError, match="metadata.*byte limit"):
            CandidateBundle.model_validate(values)
    else:
        CandidateBundle.model_validate(values)


def test_unsupported_overlapping_identity_configuration(application: AuthorityApplication) -> None:
    values = application.config.model_dump(mode="json")
    values["reviewer_sids"] = [SUBMITTER]
    with pytest.raises(ValidationError, match="must differ"):
        AuthorityConfig.model_validate(values)


def test_scanner_parser_never_confuses_scores_or_claims_with_complete_evidence() -> None:
    safe = {
        "execution_successful": True, "analysis_completeness": {"is_complete": True},
        "metadata": {"llm_requested": False},
        "risk_assessment": {"recommendation": "SAFE", "max_issue_severity": "NONE"},
        "issues": [],
    }
    assert parse_skillspector_cli(json.dumps(safe).encode(), 0).status == "Passed"
    assert parse_skillspector_cli(json.dumps(safe).encode(), 1).status == "Incomplete"
    assert parse_skillspector_cli(b"{}", 0).status == "Incomplete"
    safe["issues"] = [{"severity": "HIGH"}]
    assert parse_skillspector_cli(json.dumps(safe).encode(), 0).status == "Failed"
    safe["issues"] = []
    safe["findings"] = []
    assert parse_skillspector_cli(json.dumps(safe).encode(), 0).status == "Incomplete"


def test_skip_pending_jobs_for_old_policy(application):
    first = _submit(application, _bundle())
    _request(application, "submission", SUBMITTER, operation="validate", candidate_id=first)
    application.store.policy_digest = "sha256:" + "a" * 64
    assert application.store.claim(VALIDATOR) == {"job": None}
    second = _submit(application, _bundle(b"x = 2"))
    _validate(application, second)
    assert application.store.claim(VALIDATOR) == {"job": None}


def test_case_alias_of_inventory_parent_is_rejected():
    data = _bundle().model_dump()
    data["files"] = [_file("pkg/a.py", b"a"), _file("PKG/b.py", b"b")]
    with pytest.raises(ValidationError, match="directory case collision"):
        CandidateBundle.model_validate(data)
