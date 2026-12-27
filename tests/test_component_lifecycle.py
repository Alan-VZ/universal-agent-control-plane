import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from universal_agent_control_plane.component_lifecycle import (
    ComponentLifecycleStore,
    LifecycleError,
    inventory_digest,
    verify_pilot_restrictions_from_environment,
)
from universal_agent_control_plane.component_models import ComponentCandidate


@pytest.fixture
def candidate_store(tmp_path: Path) -> tuple[ComponentLifecycleStore, ComponentCandidate]:
    source = tmp_path / "candidate"
    source.mkdir()
    marker = tmp_path / "outside-inventory.txt"
    (source / "runner.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('imported')\n"
        "def run(payload):\n    return {'ok': True}\n",
        encoding="utf-8",
    )
    store = ComponentLifecycleStore(
        tmp_path / "lifecycle",
        restriction_verifier=lambda _: True,
    )
    candidate = store.create_candidate(
        name="probe",
        component_type="runner",
        source_revision="test",
        source_path=source,
        environment_identity={"platform": "windows"},
        requested_capabilities={"filesystem": "none", "network": "denied"},
        runner_module="runner.py",
        runner_function="run",
    )
    return store, candidate


def _seed_historical_records(
    store: ComponentLifecycleStore,
    candidate: ComponentCandidate,
    state: str = "Active",
    validation_status: str = "Passed",
) -> None:
    report = {"validation": {"status": validation_status, "evidence": {}}}
    with store._connect() as connection:
        connection.execute(
            "INSERT INTO validation_reports VALUES (?, ?, ?, ?, ?)",
            (candidate.id, validation_status, "{}", json.dumps(report), candidate.created_at),
        )
        connection.execute(
            "INSERT INTO approvals VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "old-approval", candidate.id, "caller-chosen", "Approved",
                candidate.content_digest, "{}", "{}", "pilot-v1", "Human",
                candidate.created_at,
            ),
        )
        for activation_id in ("old-activation-1", "old-activation-2"):
            connection.execute(
                "INSERT INTO activations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    activation_id, candidate.id, "old-approval", candidate.content_digest,
                    candidate.quarantine_path, state, "Not applicable",
                    candidate.created_at, candidate.updated_at,
                ),
            )
        connection.execute("UPDATE candidates SET state=? WHERE id=?", (state, candidate.id))


def _database_snapshot(store: ComponentLifecycleStore) -> list[str]:
    with store._connect() as connection:
        return list(connection.iterdump())


@pytest.mark.parametrize("evidence", [
    {}, {"scanner": "invented", "issues": []},
    {"complete": True, "openIssues": "malformed"},
])
def test_submitted_pass_is_unverified_and_does_not_advance_state(
    candidate_store: tuple[ComponentLifecycleStore, ComponentCandidate],
    evidence: dict,
) -> None:
    store, candidate = candidate_store
    report = store.store_validation(candidate.id, "Passed", evidence)
    assert report["validation"] == {
        "status": "Incomplete",
        "submittedStatus": "Passed",
        "provenance": "Unverified",
        "approvalEligible": False,
        "evidence": evidence,
    }
    assert report["changes"]["previous"] is None
    assert report["effects"]["read"] is None
    assert report["effects"]["send"] is None
    assert report["recovery"]["irreversibleEffects"] is None
    assert report["recovery"]["rollback"] == "Not implemented"
    assert store.report(candidate.id) == report
    current = store.candidate(candidate.id)
    assert current is not None and current.state == "Quarantined"
    with pytest.raises(LifecycleError, match="disabled"):
        store.approve(candidate.id, "invented", "invented", {}, "pilot", "invented", "invented")
    assert store.approval(candidate.id) is None


def test_non_object_evidence_is_explicitly_refused(
    candidate_store: tuple[ComponentLifecycleStore, ComponentCandidate],
) -> None:
    store, candidate = candidate_store
    with pytest.raises(LifecycleError, match="JSON object"):
        store.store_validation(candidate.id, "Passed", json.loads("[]"))
    assert store.report(candidate.id) is None


def test_evidence_submissions_preserve_historical_reports_and_prior_submissions(
    candidate_store: tuple[ComponentLifecycleStore, ComponentCandidate],
) -> None:
    store, candidate = candidate_store
    _seed_historical_records(store, candidate)
    with store._connect() as connection:
        historical = connection.execute("SELECT * FROM validation_reports").fetchall()
    store.store_validation(candidate.id, "Passed", {"scanner": "invented"})
    store.store_validation(candidate.id, "Failed", {"issues": ["submitted"]})
    with store._connect() as connection:
        assert connection.execute("SELECT * FROM validation_reports").fetchall() == historical
        claims = connection.execute(
            "SELECT submitted_status,evidence_json FROM validation_submissions ORDER BY rowid"
        ).fetchall()
    assert claims == [
        ("Passed", '{"scanner":"invented"}'),
        ("Failed", '{"issues":["submitted"]}'),
    ]
    status = store.status(candidate.id)
    assert status["candidate"]["state"] == "Active"
    assert status["report"]["validation"]["submittedStatus"] == "Failed"
    assert status["report"]["validation"]["status"] == "Incomplete"
    assert status["generatedLifecycle"]["enabled"] is False


@pytest.mark.parametrize("state,validation_status", [
    ("Active", "Passed"), ("Revoked", "Passed"), ("Active", "Failed"),
])
def test_historical_approvals_cannot_publish_or_execute_and_are_preserved(
    candidate_store: tuple[ComponentLifecycleStore, ComponentCandidate],
    state: str,
    validation_status: str,
) -> None:
    store, candidate = candidate_store
    _seed_historical_records(store, candidate, state, validation_status)
    snapshot = _database_snapshot(store)
    digest = inventory_digest(Path(candidate.quarantine_path))
    verifier = Mock(return_value=True)
    store.restriction_verifier = verifier
    for _ in range(2):
        with pytest.raises(LifecycleError, match="disabled"):
            store.publish(candidate.id, verifier)
        with pytest.raises(LifecycleError, match="disabled"):
            store.execute(candidate.id, {})
    verifier.assert_not_called()
    status = store.status(candidate.id)
    assert status["generatedLifecycle"]["enabled"] is False
    assert status["approval"]["id"] == "old-approval"
    assert status["report"]["validation"]["status"] == "Incomplete"
    assert status["report"]["validation"]["submittedStatus"] == validation_status
    assert _database_snapshot(store) == snapshot
    assert inventory_digest(Path(candidate.quarantine_path)) == digest
    assert not list(Path(candidate.quarantine_path).rglob("__pycache__"))
    assert not (store.data_dir.parent / "outside-inventory.txt").exists()
    assert not list(store.version_root.iterdir())


def test_forged_environment_cannot_verify_restrictions() -> None:
    verifier = verify_pilot_restrictions_from_environment({
        "UACP_PILOT_RESTRICTIONS_VERIFIED": "1",
        "UACP_PILOT_WORKER_IDENTITY": "invented",
        "UACP_PILOT_WORKER_ACL_PROOF": "invented",
    })
    assert verifier({"platform": "windows"}) is False


def _forged_environment(data_dir: Path) -> dict[str, str]:
    environment = dict(os.environ)
    environment.update({
        "UACP_DATA_DIR": str(data_dir),
        "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
        "UACP_APPROVAL_IDENTITY": "invented",
        "UACP_APPROVAL_TOKEN": "invented",
        "UACP_PILOT_RESTRICTIONS_VERIFIED": "1",
        "UACP_PILOT_WORKER_IDENTITY": "invented",
        "UACP_PILOT_WORKER_ACL_PROOF": "invented",
    })
    return environment


@pytest.mark.parametrize("command,arguments", [
    ("lifecycle-approve", ["--reviewer", "invented", "--approval-token", "invented"]),
    ("lifecycle-publish", []),
    ("lifecycle-execute", []),
    ("lifecycle-report", []),
    ("lifecycle-validate", ["Passed", "--evidence-json", "[]"]),
])
def test_cli_refusals_exit_nonzero(
    candidate_store: tuple[ComponentLifecycleStore, ComponentCandidate],
    command: str,
    arguments: list[str],
) -> None:
    store, candidate = candidate_store
    snapshot = _database_snapshot(store)
    completed = subprocess.run(
        [sys.executable, "-m", "universal_agent_control_plane.cli",
         command, candidate.id, *arguments],
        capture_output=True, text=True, timeout=20, check=False,
        env=_forged_environment(store.data_dir),
    )
    assert completed.returncode == 1, completed.stderr
    response = json.loads(completed.stdout)
    assert response["handled"] is False and response["error"]
    if command in {"lifecycle-approve", "lifecycle-publish", "lifecycle-execute"}:
        assert "disabled" in response["error"]
    assert _database_snapshot(store) == snapshot


def test_direct_worker_refuses_without_importing_or_reading_input(
    candidate_store: tuple[ComponentLifecycleStore, ComponentCandidate],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from universal_agent_control_plane import component_worker

    store, candidate = candidate_store
    request = {
        "protocolVersion": 1, "activationId": "invented",
        "inventoryRoot": candidate.quarantine_path,
        "moduleFile": str(Path(candidate.quarantine_path) / "runner.py"),
        "functionName": "run", "payload": {},
    }
    completed = subprocess.run(
        [sys.executable, "-m", "universal_agent_control_plane.component_worker"],
        input=json.dumps(request), capture_output=True, text=True, timeout=20,
        check=False, env=_forged_environment(store.data_dir),
    )
    assert completed.returncode == 1, completed.stderr
    assert json.loads(completed.stdout)["success"] is False
    assert "disabled" in json.loads(completed.stdout)["error"]
    assert not (store.data_dir.parent / "outside-inventory.txt").exists()
    stdin = Mock()
    monkeypatch.setattr(sys, "stdin", stdin)
    with pytest.raises(SystemExit) as exc:
        component_worker.main()
    assert exc.value.code == 1
    stdin.read.assert_not_called()
    assert json.loads(capsys.readouterr().out)["success"] is False


@pytest.mark.parametrize("transport", ["mcp", "rest"])
def test_transport_handlers_refuse_generated_operations_and_mark_evidence_unverified(
    candidate_store: tuple[ComponentLifecycleStore, ComponentCandidate],
    monkeypatch: pytest.MonkeyPatch,
    transport: str,
) -> None:
    import universal_agent_control_plane.api as api
    import universal_agent_control_plane.server as server
    from fastapi import HTTPException

    store, candidate = candidate_store
    _seed_historical_records(store, candidate)
    monkeypatch.setattr(server, "lifecycle", store)
    monkeypatch.setattr(api, "lifecycle", store)
    snapshot = _database_snapshot(store)
    if transport == "mcp":
        with pytest.raises(LifecycleError, match="disabled"):
            server.lifecycle_activate(candidate.id)
        with pytest.raises(LifecycleError, match="disabled"):
            server.lifecycle_execute(candidate.id, {})
        assert _database_snapshot(store) == snapshot
        report = server.lifecycle_record_validation(candidate.id, "Passed", {})
    else:
        with pytest.raises(HTTPException) as activation_error:
            api.lifecycle_activate(api.LifecycleCandidateActionRequest(candidate_id=candidate.id))
        with pytest.raises(HTTPException) as execution_error:
            api.lifecycle_execute(api.LifecycleExecuteRequest(candidate_id=candidate.id))
        for error in (activation_error, execution_error):
            assert error.value.status_code == 400
            assert "disabled" in error.value.detail
        assert _database_snapshot(store) == snapshot
        report = api.lifecycle_validate(
            api.LifecycleValidationRequest(candidate_id=candidate.id, status="Passed")
        )
    assert report["validation"]["status"] == "Incomplete"
    assert report["validation"]["approvalEligible"] is False
    assert store.status(candidate.id)["generatedLifecycle"]["enabled"] is False


def test_revoke_all_active_rows(candidate_store):
    store, candidate = candidate_store
    _seed_historical_records(store, candidate)
    store.revoke(candidate.id)
    assert store.active_activation(candidate.id) is None


def test_quarantine_cannot_copy_itself(candidate_store, tmp_path):
    store, _ = candidate_store
    with pytest.raises(LifecycleError, match="quarantine destination"):
        store.create_candidate(
            name="probe", component_type="runner", source_revision="test",
            source_path=tmp_path, environment_identity={}, requested_capabilities={},
            runner_module="runner.py", runner_function="run",
        )
