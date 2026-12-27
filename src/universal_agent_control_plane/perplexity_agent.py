"""Web-grounded answers through the Perplexity Agent API."""

from __future__ import annotations

import os
from typing import Literal

from pydantic import BaseModel

Effort = Literal["fast", "low", "medium", "high", "xhigh", "ultra"]


class SearchSource(BaseModel):
    title: str
    url: str
    date: str | None = None
    last_updated: str | None = None


class Citation(BaseModel):
    url: str | None = None
    title: str | None = None
    start_index: int | None = None
    end_index: int | None = None


class PerplexityAnswer(BaseModel):
    answer: str
    response_id: str
    model: str
    sources: list[SearchSource]
    citations: list[Citation]


class PerplexityAgentError(RuntimeError):
    """A safe-to-display Agent API failure."""


def answer(
    question: str, effort: Effort = "low", previous_response_id: str | None = None
) -> PerplexityAnswer:
    """Ask the Agent API with web search enabled."""
    if not os.environ.get("PERPLEXITY_API_KEY"):
        raise PerplexityAgentError(
            "PERPLEXITY_API_KEY is unavailable to the UACP server process."
        )

    try:
        import perplexity
    except ImportError as exc:
        raise PerplexityAgentError("Install the optional perplexity extra to use this tool.") from exc
    try:
        with perplexity.Perplexity(timeout=120.0, max_retries=0) as client:
            response = client.responses.create(
                input=question,
                effort=effort,
                tools=[{"type": "web_search"}],
                instructions="Search the web before answering and cite sources.",
                extra_body=(
                    {"previous_response_id": previous_response_id}
                    if previous_response_id is not None
                    else None
                ),
            )
    except perplexity.APIStatusError as exc:
        message = f"Perplexity Agent API returned HTTP {exc.status_code}."
        if exc.status_code == 429:
            retry_after = exc.response.headers.get("Retry-After", "")
            if retry_after.isascii() and retry_after.isdigit() and len(retry_after) <= 8:
                message += f" Retry after {retry_after} seconds."
        raise PerplexityAgentError(message) from None
    except perplexity.APIConnectionError:
        raise PerplexityAgentError("Could not connect to the Perplexity Agent API.") from None
    except perplexity.PerplexityError:
        raise PerplexityAgentError("Perplexity Agent API request failed.") from None

    if response.status != "completed":
        raise PerplexityAgentError(
            f"Perplexity Agent API response was not completed ({response.status})."
        )
    answer_text = []
    sources = []
    citations = []
    for item in response.output:
        data = item if isinstance(item, dict) else item.model_dump()
        if data.get("type") == "search_results":
            sources.extend(SearchSource.model_validate(result) for result in data["results"])
        elif data.get("type") == "message":
            for content in data["content"]:
                if content.get("type") == "output_text":
                    answer_text.append(content["text"])
                citations.extend(
                    Citation.model_validate(annotation)
                    for annotation in content.get("annotations") or []
                    if annotation.get("type") == "url_citation"
                )
    text = "".join(answer_text)
    if not text:
        raise PerplexityAgentError("Perplexity Agent API returned no answer text.")

    return PerplexityAnswer(
        answer=text,
        response_id=response.id,
        model=response.model,
        sources=sources,
        citations=citations,
    )
