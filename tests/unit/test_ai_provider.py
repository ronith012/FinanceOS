"""FOS-030: adapter timeout/cancel/error/token-usage contract, tested
without any network access, via the deterministic FakeProvider."""
import threading

import pytest

from financeos.domain.ai_provider import (
    AIRequest,
    FakeProvider,
    ProviderCancelledError,
    ProviderError,
    ProviderTimeoutError,
)


def _request(question: str, context_text: str = "[c1] dataset=Example record=csv:row:1 Revenue=100 USD") -> AIRequest:
    return AIRequest(
        provider_id="fake-deterministic",
        model_id="fake-v1",
        question=question,
        context_text=context_text,
        context_hash="deadbeef",
    )


def test_complete_returns_claim_citing_available_context():
    provider = FakeProvider()
    response = provider.complete(_request("What is the revenue?"))
    assert response.claims
    assert response.claims[0].citation_ids == ["c1"]
    assert response.prompt_tokens >= 0
    assert response.completion_tokens >= 0


def test_complete_with_no_citations_in_context_returns_no_claims():
    provider = FakeProvider()
    response = provider.complete(_request("What is the revenue?", context_text=""))
    assert response.claims == []
    assert response.answer


def test_timeout_trigger_raises_without_network():
    provider = FakeProvider()
    with pytest.raises(ProviderTimeoutError):
        provider.complete(_request("__TIMEOUT__ what is the revenue?"))


def test_error_trigger_raises_provider_error():
    provider = FakeProvider()
    with pytest.raises(ProviderError) as excinfo:
        provider.complete(_request("__ERROR__ what is the revenue?"))
    assert excinfo.value.code == "provider_error"


def test_cancel_event_raises_cancelled_error():
    provider = FakeProvider()
    cancel_event = threading.Event()
    cancel_event.set()
    with pytest.raises(ProviderCancelledError):
        provider.complete(_request("what is the revenue?"), cancel_event=cancel_event)
