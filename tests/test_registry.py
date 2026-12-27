from pathlib import Path

import pytest

from universal_agent_control_plane.registry import Registry, RegistryError


REGISTRY_ROOT = Path(__file__).resolve().parents[1] / "registry"


def test_registry_is_valid() -> None:
    result = Registry(REGISTRY_ROOT).validate()
    assert result == {"valid": True, "errors": []}


def test_default_profile_resolves_instruction_and_skill() -> None:
    registry = Registry(REGISTRY_ROOT)
    assert "Unified Agent Instructions" in registry.instructions()
    assert [skill.name for skill in registry.skills()] == [
        "example-skill", "video-transcripts", "video-understanding",
    ]
    assert "video-transcripts" in registry.profile()["skills"]
    assert "video-transcripts" in registry.instructions()
    assert "video-understanding" in registry.profile()["skills"]
    assert "video-understanding" in registry.instructions()


def test_video_transcript_skill_is_discoverable_guidance_only() -> None:
    registry = Registry(REGISTRY_ROOT)
    document = registry.skill_document("video-transcripts")
    assert "YouTube" in document
    assert any(
        result["path"] == "skills/video-transcripts/SKILL.md"
        for result in registry.search("YouTube")
    )
    with pytest.raises(RegistryError, match="no allow-listed runner"):
        registry.runner_for("video-transcripts")


def test_video_understanding_skill_has_local_helper_and_no_runner() -> None:
    registry = Registry(REGISTRY_ROOT)
    document = registry.skill_document("video-understanding")
    assert "MultiVSR" in document and "Translate" in document
    assert (REGISTRY_ROOT / "skills/video-understanding/media.py").is_file()
    with pytest.raises(RegistryError, match="no allow-listed runner"):
        registry.runner_for("video-understanding")


def test_search_returns_matching_documents() -> None:
    results = Registry(REGISTRY_ROOT).search("deterministic")
    assert results
    assert results[0]["path"] == "instructions/global.md"


def test_path_traversal_is_rejected() -> None:
    registry = Registry(REGISTRY_ROOT)
    with pytest.raises(RegistryError, match="Invalid skill name"):
        registry.skill_document("../manifest.yaml")
