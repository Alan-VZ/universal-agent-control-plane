from __future__ import annotations

import copy
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import FrameType, SimpleNamespace
from typing import Any

import pytest

import acceptance_assertions as assertions
import native_service_host as host
import native_probe as probe
from universal_agent_control_plane import authority_windows as production

SHA = "1" * 40


@pytest.mark.parametrize("connect_error,read_error", (
    (535, None), (997, None),
    (997, "Named-pipe operation exceeded its deadline"), (997, "Named-pipe operation wait failed"),
))
def test_fake_endpoint_connection_race_collects_only_issued_io(
    monkeypatch: pytest.MonkeyPatch, connect_error: int, read_error: str | None,
) -> None:
    class NativeError(Exception):
        def __init__(self, code: int) -> None:
            self.winerror = code

    handle = SimpleNamespace(Close=lambda: None)
    collected: list[int] = []

    def connect(*arguments: Any) -> None:
        raise NativeError(connect_error)

    def finish(*arguments: Any) -> None:
        assert connect_error == 997, "Already-connected pipe has no pending connect operation"
        collected.append(connect_error)

    def read(*arguments: Any) -> bytes:
        if read_error:
            raise probe.AuthorityError(read_error)
        raise NativeError(109)

    native = SimpleNamespace(
        current_sid=lambda: "S-1-5-21-1", pipe_descriptor=lambda *args: None,
        pipe=SimpleNamespace(CreateNamedPipe=lambda *args: handle, ConnectNamedPipe=connect),
        types=SimpleNamespace(error=NativeError, OVERLAPPED=SimpleNamespace),
        event=SimpleNamespace(OpenEvent=lambda *args: handle, CreateEvent=lambda *args: handle,
                              SetEvent=lambda *args: None, WaitForSingleObject=lambda *args: 0),
        finish_io=finish, read=read,
    )
    monkeypatch.setattr(probe, "WindowsSecurity", lambda: native)
    if read_error:
        with pytest.raises(probe.AuthorityError, match=read_error):
            probe.fake_server({"client_sid": "S-1-5-21-2", "ready": "ready", "stop": "stop"})
        return
    result = probe.fake_server({"client_sid": "S-1-5-21-2", "ready": "ready", "stop": "stop"})
    assert result == {"candidate_bytes_received": 0, "passed": True}
    assert collected == ([997] if connect_error == 997 else [])


@pytest.mark.parametrize("detail,expected", (
    ("Named-pipe server has an unexpected Windows identity", True),
    ("Windows security/IPC operation failed (5)", False),
    ("Named-pipe operation wait failed", False),
))
def test_server_identity_refusal_requires_specific_authentication_result(detail: str, expected: bool) -> None:
    assert probe.refused({"stage": "server_identity", "error": "AuthorityError",
                          "detail": detail, "request_sent": False}) is expected


@pytest.fixture
def contract_fixture(tmp_path: Path) -> tuple[dict, Path]:
    # Synthetic contract data only: no identity, service or native evidence is established by these tests.
    proof = tmp_path / "proof.json"
    proof.write_text(json.dumps({"fixture": True}), encoding="utf-8")
    digest = hashlib.sha256(proof.read_bytes()).hexdigest()
    identities = {role: f"S-1-5-21-{index}" for index, role in enumerate(
        ("authority", "validator", "consumer", "other", "reviewer", "reviewer_other",
         "unconfigured", "coordinator"), 1)}
    rows = []
    for spec in assertions.catalog():
        rows.append({"id": spec.id, "host": spec.host, "expected_result": spec.expected_result,
                     "expected_sid": identities[spec.role], "observed_sid": identities[spec.role],
                     "outcome": "pass", "evidence": [
                         {"kind": kind, "path": "proof.json", "sha256": digest}
                         for kind in spec.required_evidence]})
    return {"sha": SHA, "baseline": assertions.BASELINE, "execution_kind": "native",
            "fixture_result": "success", "production_checkpoint_passed": True,
            "identities": identities, "assertions": rows}, tmp_path


def test_complete_contract_fixture_is_eligible_not_native_attestation(contract_fixture: tuple[dict, Path]) -> None:
    raw, root = contract_fixture
    assert assertions.validate_report(raw, root, SHA)["eligible_for_acceptance"]


@pytest.mark.parametrize("assertion_id", (
    "P05-cross-reviewer-challenge", "P05-unconfigured-submission",
    "P05-unconfigured-reviewer", "P05-unconfigured-validator",
))
@pytest.mark.parametrize("outcome", ("missing", "blocked"))
def test_new_identity_boundaries_are_mandatory(
    contract_fixture: tuple[dict, Path], assertion_id: str, outcome: str,
) -> None:
    raw, root = contract_fixture
    if outcome == "missing":
        raw["assertions"] = [row for row in raw["assertions"] if row["id"] != assertion_id]
    else:
        next(row for row in raw["assertions"] if row["id"] == assertion_id)["outcome"] = outcome
    assert not assertions.validate_report(raw, root, SHA)["eligible_for_acceptance"]


@pytest.mark.parametrize("role", ("reviewer_other", "unconfigured"))
def test_new_actual_identity_bindings_are_required(contract_fixture: tuple[dict, Path], role: str) -> None:
    raw, root = contract_fixture
    del raw["identities"][role]
    assert not assertions.validate_report(raw, root, SHA)["eligible_for_acceptance"]


@pytest.fixture
def reviewer_proof() -> dict[str, Any]:
    report = {"candidate_id": "candidate"}
    digest = probe.canonical_digest(report)
    prepared = {"report": report, "report_digest": digest, "challenge_id": "challenge-a",
                "challenge_expires_at": "2099-01-01T00:00:00+00:00"}
    request = {"operation": "review", "candidate_id": "candidate", "challenge_id": "challenge-a",
               "report_digest": digest, "decision": "RequestChanges", "reason": "Synthetic acceptance review"}
    before = {"passed": True, "challenge": {
        "id": "challenge-a", "candidate_id": "candidate", "reviewer_sid": "reviewer-a",
        "report_digest": digest, "expires_at": prepared["challenge_expires_at"], "consumed": 0,
    }, "decisions": [{"id": "earlier", "candidate_id": "candidate", "reason": "preserve this record"}]}
    after = copy.deepcopy(before)
    after["challenge"]["consumed"] = 1
    after["decisions"].append({"id": "new", "candidate_id": "candidate", "reviewer_sid": "reviewer-a",
                              "report_digest": digest, "decision": "RequestChanges", "reason": request["reason"]})
    return {
        "owner_sid": "reviewer-a", "other_sid": "reviewer-b",
        "owner_token": {"sid": "reviewer-a"}, "other_token": {"sid": "reviewer-b"},
        "owner_submission_token": {"sid": "reviewer-a"}, "other_authorized_token": {"sid": "reviewer-b"},
        "prepared": prepared, "authorized_other": {**prepared, "challenge_id": "challenge-b"},
        "request": request, "before": before, "rejected": copy.deepcopy(before), "after": after,
        "foreign_reply": {"request_sent": True, "response": {
            "ok": False, "error": "Review challenge is stale, consumed or does not match the reviewer/report"}},
        "owner_reply": {"request_sent": True, "response": {
            "ok": True, "result": {"decision_id": "new", "activation_eligible": False, "approval_eligible": False}}},
    }


def test_cross_reviewer_proof_requires_rejection_then_original_owner_admission(
    reviewer_proof: dict[str, Any],
) -> None:
    assert probe.reviewer_binding(reviewer_proof) == {"passed": True, "decision_id": "new"}


@pytest.mark.parametrize("mutation", (
    "different-request", "wrong-token", "unauthorized-other", "wrong-refusal", "consumed-on-rejection",
    "decision-on-rejection", "owner-refused", "old-decision-changed", "wrong-new-owner", "not-consumed",
    "multiple-decisions",
))
def test_cross_reviewer_proof_rejects_incomplete_boundary_evidence(
    reviewer_proof: dict[str, Any], mutation: str,
) -> None:
    if mutation == "different-request":
        reviewer_proof["request"]["report_digest"] = "wrong"
    elif mutation == "wrong-token":
        reviewer_proof["other_token"]["sid"] = "reviewer-a"
    elif mutation == "unauthorized-other":
        reviewer_proof["authorized_other"]["report_digest"] = "wrong"
    elif mutation == "wrong-refusal":
        reviewer_proof["foreign_reply"] = {"winerror": 5, "stage": "connect", "request_sent": False}
    elif mutation == "consumed-on-rejection":
        reviewer_proof["rejected"]["challenge"]["consumed"] = 1
    elif mutation == "decision-on-rejection":
        reviewer_proof["rejected"]["decisions"].append({"id": "unexpected"})
    elif mutation == "owner-refused":
        reviewer_proof["owner_reply"]["response"]["ok"] = False
    elif mutation == "old-decision-changed":
        reviewer_proof["after"]["decisions"][0]["reason"] = "changed"
    elif mutation == "wrong-new-owner":
        reviewer_proof["after"]["decisions"][-1]["reviewer_sid"] = "reviewer-b"
    elif mutation == "not-consumed":
        reviewer_proof["after"]["challenge"]["consumed"] = 0
    elif mutation == "multiple-decisions":
        reviewer_proof["after"]["decisions"].append({
            **reviewer_proof["after"]["decisions"][-1], "id": "second-new-decision",
        })
    with pytest.raises(probe.AuthorityError):
        probe.reviewer_binding(reviewer_proof)


def test_prepare_review_does_not_consume_or_change_the_cross_account_request(
    monkeypatch: pytest.MonkeyPatch, reviewer_proof: dict[str, Any],
) -> None:
    calls: list[tuple[str, dict[str, Any]]] = []

    def accept(channel: str, request: dict[str, Any]) -> dict[str, Any]:
        calls.append((channel, request))
        return reviewer_proof["prepared"]

    monkeypatch.setattr(probe, "accepted", accept)
    result = probe.prepare_review({"candidate_id": "candidate"})
    assert calls == [("reviewer", {"operation": "review_report", "candidate_id": "candidate"})]
    assert result["request"] == reviewer_proof["request"]


@pytest.mark.parametrize("stage,code,sent,expected", (
    ("connect", 5, False, True), ("server_identity", 5, False, False),
    ("response", 5, True, False), ("connect", 2, False, False),
))
def test_unconfigured_denial_requires_native_connect_access_denied(
    monkeypatch: pytest.MonkeyPatch, stage: str, code: int, sent: bool, expected: bool,
) -> None:
    reply = {"stage": stage, "winerror": code, "request_sent": sent}
    monkeypatch.setattr(probe, "exchange", lambda channel, request: reply)
    plan = {"channel": "validator", "request": {"operation": "claim"}}
    if expected:
        assert probe.unconfigured_request(plan) == {"reply": reply, "passed": True}
    else:
        with pytest.raises(probe.AuthorityError, match="Unconfigured connection was not denied"):
            probe.unconfigured_request(plan)


def test_review_state_scopes_complete_records_without_modifying_database(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    database = tmp_path / "authority.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.executescript("""
            CREATE TABLE challenges (id TEXT, candidate_id TEXT, reviewer_sid TEXT, consumed INTEGER);
            CREATE TABLE review_decisions (id TEXT, candidate_id TEXT, reviewer_sid TEXT, reason TEXT);
            INSERT INTO challenges VALUES ('a','candidate','reviewer-a',0),('b','other','reviewer-b',0);
            INSERT INTO review_decisions VALUES ('old','candidate','reviewer-a','unchanged'),
                                                ('unrelated','other','reviewer-b','not in this snapshot');
        """)
    before = database.read_bytes()
    monkeypatch.setattr(probe, "AUTHORITY_DATABASE", database)
    result = probe.review_state({"challenge_id": "a", "candidate_id": "candidate"})
    assert result["challenge"] == {"id": "a", "candidate_id": "candidate", "reviewer_sid": "reviewer-a", "consumed": 0}
    assert result["decisions"] == [{"id": "old", "candidate_id": "candidate",
                                   "reviewer_sid": "reviewer-a", "reason": "unchanged"}]
    with pytest.raises(probe.AuthorityError, match="Scoped review challenge is missing"):
        probe.review_state({"challenge_id": "b", "candidate_id": "candidate"})
    assert database.read_bytes() == before


@pytest.mark.parametrize("mutation", (
    "missing", "duplicate", "unknown", "identity", "host", "missing-proof", "wrong-hash",
    "blocked", "not executed", "failed-cleanup", "fixture-failed", "checkpoint", "journal",
    "wrong-sha", "wrong-baseline",
))
def test_incomplete_or_invalid_observations_never_accept(
    contract_fixture: tuple[dict, Path], mutation: str,
) -> None:
    raw, root = contract_fixture
    raw = copy.deepcopy(raw)
    row = raw["assertions"][0]
    if mutation == "missing":
        raw["assertions"].pop()
    elif mutation == "duplicate":
        raw["assertions"].append(copy.deepcopy(row))
    elif mutation == "unknown":
        row["id"] = "invented-check"
    elif mutation == "identity":
        row["observed_sid"] = "S-1-5-18"
    elif mutation == "host":
        row["host"] = "fixture"
    elif mutation == "missing-proof":
        row["evidence"].pop()
    elif mutation == "wrong-hash":
        row["evidence"][0]["sha256"] = "0" * 64
    elif mutation in {"blocked", "not executed"}:
        row["outcome"] = mutation
    elif mutation == "failed-cleanup":
        raw["assertions"][-1]["outcome"] = "fail"
    elif mutation == "fixture-failed":
        raw["fixture_result"] = "failure"
    elif mutation == "checkpoint":
        raw["production_checkpoint_passed"] = False
    elif mutation == "journal":
        raw["journal_errors"] = ["Native prerequisite unverified"]
    elif mutation == "wrong-sha":
        raw["sha"] = "2" * 40
    elif mutation == "wrong-baseline":
        raw["baseline"] = "2" * 40
    assert not assertions.validate_report(raw, root, SHA)["eligible_for_acceptance"]


def test_evidence_cannot_escape_artifact(contract_fixture: tuple[dict, Path]) -> None:
    raw, root = contract_fixture
    raw["assertions"][0]["evidence"][0]["path"] = "..\\outside.json"
    assert not assertions.validate_report(raw, root, SHA)["eligible_for_acceptance"]


@pytest.mark.parametrize("outcome,artifact_id,digest", (
    ("failure", "1", "a" * 64), ("skipped", "1", "a" * 64),
    ("success", "", "a" * 64), ("success", "0", "a" * 64),
    ("success", "1", ""), ("success", "1", "not-a-digest"),
))
def test_failed_or_missing_upload_receipts_refuse(outcome: str, artifact_id: str, digest: str) -> None:
    with pytest.raises(ValueError):
        assertions.upload_receipt(outcome, artifact_id, digest)


def test_index_requires_report_and_both_core_receipts(contract_fixture: tuple[dict, Path]) -> None:
    raw, root = contract_fixture
    report = assertions.validate_report(raw, root, SHA)
    receipt = assertions.upload_receipt("success", "1", "a" * 64)
    result = assertions.result_index(report, SHA, "success", receipt, receipt)
    assert result["sha"] == SHA
    assert "index" not in result
    report["eligible_for_acceptance"] = False
    with pytest.raises(ValueError):
        assertions.result_index(report, SHA, "success", receipt, receipt)


def test_gate_wait_fits_remaining_deadline() -> None:
    assert host.wait_budget(5.0, 4.8) == 0
    assert host.wait_budget(5.0, 3.0) == 1.75
    assert host.wait_budget(None, 100.0) == 2.0


def test_partial_gate_precedes_timeout_calculation(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [0.0]
    monkeypatch.setattr(production.time, "monotonic", lambda: now[0])
    calls: list[float] = []

    class FixtureTransport(production.WindowsSecurity):
        def __init__(self) -> None:
            self.fixture = True

        def write(self, handle: Any, data: bytes, timeout: float) -> None:
            calls.append(timeout)

    line = host.remaining_line(production.write_frame)

    def trace(frame: FrameType, event: str, argument: Any) -> Any:
        if frame.f_code is production.write_frame.__code__ and event == "line":
            if frame.f_lineno == line and frame.f_locals.get("offset") == 65536:
                now[0] += 2.0
        return trace

    previous = sys.gettrace()
    try:
        sys.settrace(trace)
        production.write_frame(FixtureTransport(), object(), {"result": "x" * 70000})
    finally:
        sys.settrace(previous)
    assert calls == [5.0, 3.0]


def test_report_emits_failed_junit_for_missing_checks(tmp_path: Path) -> None:
    result = assertions.validate_report({}, tmp_path, SHA)
    output = tmp_path / "report.json"
    assertions.write_report(result, output)
    assert not json.loads(output.read_text())["eligible_for_acceptance"]
    assert "<failure" in output.with_suffix(".xml").read_text()


def test_incomplete_validated_report_cannot_be_indexed(contract_fixture: tuple[dict, Path]) -> None:
    raw, root = contract_fixture
    report = assertions.validate_report(raw, root, SHA)
    report["assertions"].pop()
    receipt = assertions.upload_receipt("success", "1", "a" * 64)
    with pytest.raises(ValueError, match="complete"):
        assertions.result_index(report, SHA, "success", receipt, receipt)


@pytest.mark.parametrize("change", (
    {}, {"AUTHORIZED": "false"}, {"REVIEWED_SHA": "2" * 40},
    {"EVENT_REF": "refs/heads/main"}, {"EVENT_REPOSITORY": "other/repository"}, {"STAGE": "unknown"},
))
def test_actual_manual_validation_script_is_failure_closed(change: dict[str, str]) -> None:
    import yaml
    root = Path(__file__).resolve().parents[2]
    workflow = yaml.safe_load((root / ".github" / "workflows" / "ci.yml").read_text())
    command = workflow["jobs"]["validate_dispatch"]["steps"][0]["run"]
    script = command.split("<<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]
    environment = {**os.environ, "STAGE": "windows-acceptance", "REVIEWED_SHA": SHA,
                   "AUTHORIZED": "true", "EVENT_SHA": SHA,
                   "EVENT_REF": "refs/heads/review/lifecycle-authority-containment",
                   "EVENT_REPOSITORY": "Alan-VZ/universal-agent-control-plane", **change}
    result = subprocess.run([sys.executable, "-c", script], env=environment, capture_output=True,
                            text=True, check=False)
    assert (result.returncode == 0) is (not change)
