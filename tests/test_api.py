import pytest
from pathlib import Path
from fastapi.testclient import TestClient

from universal_agent_control_plane.api import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_health_and_skills(client: TestClient) -> None:
    health = client.get("/health")
    skills = client.get("/skills")
    assert health.status_code == 200
    assert health.json()["registry"]["valid"] is True
    assert skills.json()["skills"][0]["name"] == "example-skill"


def test_copilot_wrapper_and_orchestration(client: TestClient) -> None:
    skill = client.post(
        "/copilot/skill",
        json={"skill": "example-skill", "payload": {"name": "Alan"}},
    )
    routed = client.post(
        "/orchestrate",
        json={
            "target": "claude",
            "skill": "example-skill",
            "payload": {"name": "Alan"},
        },
    )
    assert skill.status_code == 200
    assert skill.json()["result"] == "Hello Alan, the shared skill is active."
    assert routed.json()["recipients"] == ["claude"]
    assert routed.json()["succeeded"] == ["claude"]
    assert routed.json()["executions"]["claude"]["result"] == (
        "Hello Alan, the shared skill is active."
    )


def test_unknown_skill_is_a_client_error(client: TestClient) -> None:
    response = client.post(
        "/execute",
        json={"skill": "not-installed", "payload": {}},
    )
    assert response.status_code == 400


def test_lifecycle_submit_and_status(
    tmp_path: Path, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import universal_agent_control_plane.api as api_module
    import universal_agent_control_plane.server as server_module
    from universal_agent_control_plane.component_lifecycle import (
        ComponentLifecycleStore,
    )

    source = tmp_path / "candidate"
    source.mkdir()
    (source / "runner.py").write_text(
        "def run(payload):\n    return {'ok': True}\n",
        encoding="utf-8",
    )
    isolated_lifecycle = ComponentLifecycleStore(
        tmp_path / "lifecycle-data",
        restriction_verifier=lambda _: False,
    )
    monkeypatch.setattr(api_module, "lifecycle", isolated_lifecycle)
    monkeypatch.setattr(server_module, "lifecycle", isolated_lifecycle)

    candidate = client.post(
        "/lifecycle/candidates",
        json={
            "name": "probe",
            "source_path": str(source),
            "source_revision": "test",
            "runner_module": "runner.py",
            "runner_function": "run",
        },
    )
    assert candidate.status_code == 200
    candidate_id = candidate.json()["id"]
    status = client.get(f"/lifecycle/candidates/{candidate_id}")
    assert status.status_code == 200
    assert status.json()["candidate"]["state"] == "Quarantined"
    assert status.json()["generatedLifecycle"]["enabled"] is False
    report = client.post(
        "/lifecycle/validate",
        json={"candidate_id": candidate_id, "status": "Passed", "evidence": {}},
    )
    assert report.status_code == 200
    assert report.json()["validation"]["status"] == "Incomplete"
    assert report.json()["validation"]["approvalEligible"] is False
    for endpoint in ("activate", "execute"):
        refused = client.post(
            f"/lifecycle/{endpoint}",
            json={"candidate_id": candidate_id},
        )
        assert refused.status_code == 400
        assert "disabled" in refused.json()["detail"]
