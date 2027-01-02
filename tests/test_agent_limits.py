from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from universal_agent_control_plane import AGENT_INSTRUCTIONS, server
from universal_agent_control_plane.tool_mcp import GatewayMCPServer


def test_shared_stop_rules():
    gateway = GatewayMCPServer(SimpleNamespace(version="1"))
    assert gateway.instructions == server.mcp.instructions == AGENT_INSTRUCTIONS
    assert "priced-token ceiling" in AGENT_INSTRUCTIONS
    repo = Path(__file__).resolve().parents[1]
    rules = (repo / "AGENTS.md").read_text(encoding="utf8")
    section = rules.split("## Bounded work and cost control")[1].split("See [Agent cost")[0]
    assert section.strip() in server.effective_instructions("default")
    copilot = (repo / ".github/copilot-instructions.md").read_text(encoding="utf8")
    for policy in (section, copilot):
        assert "verified free or subscription-included capacity" in policy
        assert "Resume only after verifying renewed capacity" in policy
        assert "Never auto-purchase" in policy
    assert "report-only" in server.review_code("pass")


def test_original_plan_and_active_verification_links():
    import hashlib

    docs = Path(__file__).resolve().parents[1] / "docs"
    plan = docs / "UACP_WINDOWS_ACCEPTANCE_PROPOSAL.md"
    data = plan.read_bytes().replace(b"\r\n", b"\n")
    fingerprint = hashlib.sha256(data).hexdigest()
    record = (docs / "VERIFICATION.md").read_text(encoding="utf8")
    assert fingerprint in record
    assert plan.name in record
    assert "VERIFICATION.md" in (docs / "PROJECT_HANDOFF.md").read_text(encoding="utf8")


def test_paid_limit_is_atomic_and_persistent(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DATA_DIR", tmp_path)
    monkeypatch.setenv("UACP_PERPLEXITY_DAILY_LIMIT", "2")

    def attempt(_):
        try:
            server._reserve_paid_call()
            return True
        except ValueError as exc:
            assert "limit reached" in str(exc)
            return False

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(attempt, range(8))) == 2
    assert not attempt(9)


def test_zero_overage_default(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DATA_DIR", tmp_path)
    monkeypatch.delenv("UACP_PERPLEXITY_DAILY_LIMIT", raising=False)
    monkeypatch.setattr(server, "perplexity_agent_answer", lambda *a: pytest.fail("provider called"))
    with pytest.raises(ValueError, match="disabled"):
        server.perplexity_answer("test")
    assert not list(tmp_path.iterdir())
    assert "$0 beyond" in server.mcp.instructions
    assert "$0 beyond" in server.effective_instructions("default")


@pytest.mark.parametrize("value", ["0", "-1", "unlimited", "", "1000000"])
def test_disabled_or_invalid_limit_blocks_provider(value, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DATA_DIR", tmp_path)
    monkeypatch.setenv("UACP_PERPLEXITY_DAILY_LIMIT", value)
    monkeypatch.setattr(server, "perplexity_agent_answer", lambda *a: pytest.fail("provider called"))
    with pytest.raises(ValueError):
        server.perplexity_answer("test")


def test_failed_attempt_counts_and_storage_errors_block(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DATA_DIR", tmp_path)
    monkeypatch.setenv("UACP_PERPLEXITY_DAILY_LIMIT", "1")

    def failed(*args):
        raise TimeoutError

    monkeypatch.setattr(server, "perplexity_agent_answer", failed)
    with pytest.raises(TimeoutError):
        server.perplexity_answer("test")
    with pytest.raises(ValueError, match="limit reached"):
        server.perplexity_answer("test")
    monkeypatch.setattr(server, "DATA_DIR", tmp_path / "missing")
    with pytest.raises(RuntimeError, match="counter unavailable"):
        server.perplexity_answer("test")
