from __future__ import annotations

import json

import httpx
import pytest

from universal_agent_control_plane import perplexity_agent


def _client_with_transport(monkeypatch, handler):
    import perplexity

    client_type = perplexity.Perplexity
    monkeypatch.setenv("PERPLEXITY_API_KEY", "test-placeholder")

    def create_client(**kwargs):
        return client_type(
            **kwargs,
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        )

    monkeypatch.setattr(perplexity, "Perplexity", create_client)


def test_answer_sends_web_search_and_returns_sources(monkeypatch):
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "created_at": 1,
                "id": "resp_test",
                "model": "test/model",
                "object": "response",
                "status": "completed",
                "output": [
                    {
                        "type": "search_results",
                        "results": [
                            {
                                "id": 1,
                                "title": "Example",
                                "url": "https://example.com",
                                "snippet": "Example snippet",
                            }
                        ],
                    },
                    {
                        "type": "message",
                        "id": "msg_test",
                        "role": "assistant",
                        "status": "completed",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "An answer.",
                                "annotations": [
                                    {
                                        "type": "url_citation",
                                        "url": "https://example.com",
                                        "title": "Example",
                                    }
                                ],
                            }
                        ],
                    },
                ],
            },
        )

    _client_with_transport(monkeypatch, respond)
    result = perplexity_agent.answer("Find an example", "low", "resp_previous")
    assert len(requests) == 1
    assert requests[0].url.path in ("/v1/agent", "/v1/responses")
    body = json.loads(requests[0].content)
    assert body["input"] == "Find an example"
    assert body["effort"] == "low"
    assert body["tools"] == [{"type": "web_search"}]
    assert body["previous_response_id"] == "resp_previous"
    assert result.answer == "An answer."
    assert result.response_id == "resp_test"
    assert result.sources[0].url == "https://example.com"
    assert result.citations[0].url == "https://example.com"


def test_missing_optional_sdk(monkeypatch):
    import sys

    monkeypatch.setenv("PERPLEXITY_API_KEY", "test-placeholder")
    monkeypatch.setitem(sys.modules, "perplexity", None)
    with pytest.raises(perplexity_agent.PerplexityAgentError, match="optional perplexity extra"):
        perplexity_agent.answer("Question")


def test_missing_key_fails_before_network(monkeypatch):
    monkeypatch.delenv("PERPLEXITY_API_KEY", raising=False)
    with pytest.raises(perplexity_agent.PerplexityAgentError, match="unavailable"):
        perplexity_agent.answer("Question")


def test_rate_limit_surfaces_retry_after_without_provider_body(monkeypatch):
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(
            429,
            headers={"Retry-After": "17"},
            json={"error": {"message": "provider error detail"}},
        )

    _client_with_transport(monkeypatch, respond)
    with pytest.raises(perplexity_agent.PerplexityAgentError) as caught:
        perplexity_agent.answer("Question")
    assert str(caught.value) == "Perplexity Agent API returned HTTP 429. Retry after 17 seconds."
    assert len(requests) == 1


@pytest.mark.parametrize("status", ["failed", "completed"])
def test_incomplete_or_empty_response_is_an_error(monkeypatch, status):
    def respond(request):
        return httpx.Response(
            200,
            json={
                "created_at": 1,
                "id": "resp_test",
                "model": "test/model",
                "object": "response",
                "status": status,
                "output": [],
            },
        )

    _client_with_transport(monkeypatch, respond)
    with pytest.raises(perplexity_agent.PerplexityAgentError):
        perplexity_agent.answer("Question")
