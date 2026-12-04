"""U22–U26: the Claude call's shape and error mapping, with a mocked client (no network)."""

import base64
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from app import config
from app.extractor import ClaudeExtractor, Extraction, ExtractionFailed
from tests.factories import good

REQ = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def status_error(cls, code):
    return cls("boom", response=httpx2.Response(code, request=REQ), body=None)


class FakeMessages:
    def __init__(self, outcome):
        self.outcome, self.kwargs = outcome, None

    def parse(self, **kwargs):
        self.kwargs = kwargs
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def extractor(outcome):
    return ClaudeExtractor(client=SimpleNamespace(messages=FakeMessages(outcome)))


def test_request_shape():  # U22
    ex = extractor(SimpleNamespace(stop_reason="end_turn", parsed_output=good()))
    result = ex.extract(b"%PDF-1.7 fake")
    kw = ex.client.messages.kwargs
    doc = kw["messages"][0]["content"][0]
    assert doc["type"] == "document"
    assert doc["source"] == {"type": "base64", "media_type": "application/pdf",
                             "data": base64.standard_b64encode(b"%PDF-1.7 fake").decode()}
    assert kw["output_format"] is Extraction
    assert kw["model"] == config.CLAUDE_MODEL
    assert isinstance(result, Extraction)


def test_real_client_has_no_retries_and_a_timeout(monkeypatch):  # U22
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "test-key-not-real")
    client = ClaudeExtractor().client
    assert client.max_retries == 0
    assert client.timeout == config.LLM_TIMEOUT_S


@pytest.mark.parametrize("err", [
    anthropic.APITimeoutError(request=REQ),
    anthropic.APIConnectionError(request=REQ),
    status_error(anthropic.InternalServerError, 500),
    status_error(anthropic.APIStatusError, 529),
    status_error(anthropic.RateLimitError, 429),
])
def test_transient_errors_retryable(err):  # U23
    with pytest.raises(ExtractionFailed) as e:
        extractor(err).extract(b"%PDF-")
    assert e.value.code == "extraction_failed" and e.value.retryable


@pytest.mark.parametrize("err", [
    status_error(anthropic.AuthenticationError, 401),
    status_error(anthropic.NotFoundError, 404),
    status_error(anthropic.BadRequestError, 400),
])
def test_configuration_errors_not_retryable(err):  # U23
    with pytest.raises(ExtractionFailed) as e:
        extractor(err).extract(b"%PDF-")
    assert e.value.code == "extraction_unavailable" and not e.value.retryable


def test_max_tokens_retryable():  # U24
    with pytest.raises(ExtractionFailed) as e:
        extractor(SimpleNamespace(stop_reason="max_tokens", parsed_output=None)).extract(b"%PDF-")
    assert e.value.code == "extraction_failed" and e.value.retryable


def test_refusal_not_retryable():  # U25
    with pytest.raises(ExtractionFailed) as e:
        extractor(SimpleNamespace(stop_reason="refusal", parsed_output=None)).extract(b"%PDF-")
    assert e.value.code == "extraction_refused" and not e.value.retryable


def test_error_message_has_no_document_text():  # U26
    secret = b"%PDF- Marie Curie 12/05/1900"
    for outcome in (anthropic.APITimeoutError(request=REQ), SimpleNamespace(stop_reason="refusal", parsed_output=None)):
        with pytest.raises(ExtractionFailed) as e:
            extractor(outcome).extract(secret)
        assert "Marie" not in str(e.value) and "1900" not in e.value.message


def test_any_other_sdk_error_is_handled_not_a_500():  # final review
    err = anthropic.APIResponseValidationError(response=httpx2.Response(200, request=REQ), body=None)
    with pytest.raises(ExtractionFailed) as e:
        extractor(err).extract(b"%PDF-")
    assert e.value.code == "extraction_failed" and e.value.retryable


def test_conflicts_only_accepts_real_field_names():  # final review
    assert good(conflicts=["patient_dob"]).conflicts == ["patient_dob"]
    with pytest.raises(ValueError):
        good(conflicts=["dob"])
