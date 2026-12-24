Worked for 1m 48s


The five-file CI correction passes my independent review and is ready to publish to the existing correction branch. I found no remaining blocker in the changes addressing the missing Git history and finalization bootstrap state.

I independently ran 32 focused tests: all passed, with 192 deselected. That selection covered pinned-source resolution, shallow local repositories, finalization outcomes, startup-helper scope, invalid admission, and separate provenance evidence. It included runtime-dependent cases under Windows PowerShell 5.1 and installed PowerShell 7.6.6. This is a separate result from Copilot’s broader 50-test selection.

The review confirmed:
- Ordinary CI obtains full history and explicitly fetches and verifies the fixed approved-source commit.
- The resolver retains the approved revision rather than substituting HEAD. Its shallow-checkout positive and negative tests use local temporary repositories.
- The helper bootstrap extracts exactly one top-level assignment for each required coordinator variable, without executing coordinator startup.
- The diff remains limited to the five reported files. Production src is unchanged, and git diff --check passed.
One test-scope distinction should remain visible: the finalization orchestration test now uses a simple JSON-writing stub to test independent write attempts and error propagation. Separate, retained integration scenarios exercise finalization through the real publication writer. The stubbed test’s success is not evidence of filesystem security or native deployment acceptance.

You can send Copilot:
Independent review of the five-file CI correction passed.

Commit and push only these five reviewed files to harness/windows-acceptance-correction, updating existing PR #4. Preserve unrelated work.

Let ordinary CI run on the updated PR. Do not start a duplicate manual run if the automatic run already covers the required configuration. Report the correction commit, the exact SHA tested by CI—including whether GitHub tested a PR merge commit—all matrix results, and retained Windows diagnostic artifacts.

If CI fails, stop and report the failure without fix-forward changes or reruns.

Keep PR #4 open and unmerged until those results have been reviewed. No native acceptance dispatch, provisioning, permission changes, merge into main, or generated-operation enablement is authorized.

After the updated PR checks pass, the remaining sequence is to merge into the review branch and validate its exact resulting SHA before considering another native acceptance run.

I made no repository or remote changes during this review. Native acceptance remains blocked.import pytest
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
