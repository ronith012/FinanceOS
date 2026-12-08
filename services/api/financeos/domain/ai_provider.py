"""AI provider adapter contract and a deterministic fake provider (FOS-030).

No real network provider ships in this slice (see docs/known-limitations.md
for the deferred FOS-032 scope). This protocol plus `FakeProvider` exist so
the timeout/cancel/error/token-usage adapter contract is fully exercised in
tests without contacting any network provider (06-security-testing.md:
"Provider tests use deterministic fakes").
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from typing import Protocol


class ProviderError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class ProviderTimeoutError(ProviderError):
    def __init__(self, message: str = "provider request timed out"):
        super().__init__("timeout", message)


class ProviderCancelledError(ProviderError):
    def __init__(self, message: str = "provider request was cancelled"):
        super().__init__("cancelled", message)


@dataclass
class AIRequest:
    provider_id: str
    model_id: str
    question: str
    context_text: str
    context_hash: str
    max_tokens: int = 32000


@dataclass
class AIClaim:
    text: str
    citation_ids: list[str] = field(default_factory=list)


@dataclass
class AIProviderResponse:
    answer: str
    claims: list[AIClaim]
    prompt_tokens: int
    completion_tokens: int


class AIProvider(Protocol):
    provider_id: str
    model_id: str

    def complete(
        self, request: AIRequest, cancel_event: threading.Event | None = None
    ) -> AIProviderResponse: ...


class FakeProvider:
    """Deterministic provider for tests and offline use; never performs
    network I/O. Magic substrings in the question let callers exercise the
    timeout/cancel/error paths without any real provider:
    "__TIMEOUT__", "__ERROR__"."""

    provider_id = "fake-deterministic"
    model_id = "fake-v1"

    def complete(
        self, request: AIRequest, cancel_event: threading.Event | None = None
    ) -> AIProviderResponse:
        if cancel_event is not None and cancel_event.is_set():
            raise ProviderCancelledError()
        if "__TIMEOUT__" in request.question:
            raise ProviderTimeoutError()
        if "__ERROR__" in request.question:
            raise ProviderError("provider_error", "simulated provider failure")

        citation_ids = re.findall(r"\[(c\d+)\]", request.context_text)
        prompt_tokens = len(request.context_text) // 4
        if not citation_ids:
            answer = "The provided context contains no matching data to answer this question."
            return AIProviderResponse(
                answer=answer, claims=[], prompt_tokens=prompt_tokens, completion_tokens=len(answer) // 4
            )

        answer = f"Based on the provided context, here is what the data shows for: {request.question.strip()}"
        return AIProviderResponse(
            answer=answer,
            claims=[AIClaim(text=answer, citation_ids=citation_ids)],
            prompt_tokens=prompt_tokens,
            completion_tokens=len(answer) // 4,
        )
