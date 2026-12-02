"""Focused Gemini gateway tests without live API calls."""

import json

import httpx
import pytest
from pydantic import BaseModel

from app.config import Settings
from app.models.gemini_gateway import GeminiGateway, GeminiGatewayError


class AnswerOutput(BaseModel):
    """Minimal structured output for adapter tests."""

    answer: str


def make_settings() -> Settings:
    return Settings(
        _env_file=None,
        gemini_api_key="synthetic-test-key",
        gemini_model="test-model",
    )


def test_generate_structured_sends_schema_and_returns_validated_output() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "candidates": [{
                    "finishReason": "STOP",
                    "content": {
                        "parts": [{"text": '{"answer": "PR 829 fixes it."}'}],
                    },
                }],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        gateway = GeminiGateway(make_settings(), client=client)
        result = gateway.generate_structured(
            system_prompt="Use the supplied evidence.",
            user_prompt="Which PR fixes the issue?",
            output_model=AnswerOutput,
        )

    assert result == AnswerOutput(answer="PR 829 fixes it.")
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert str(request.url) == (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "test-model:generateContent"
    )
    assert request.headers["x-goog-api-key"] == "synthetic-test-key"
    assert "synthetic-test-key" not in str(request.url)

    payload = json.loads(request.content)
    assert payload["systemInstruction"] == {
        "parts": [{"text": "Use the supplied evidence."}],
    }
    assert payload["contents"] == [{
        "role": "user",
        "parts": [{"text": "Which PR fixes the issue?"}],
    }]
    assert payload["generationConfig"] == {
        "candidateCount": 1,
        "responseMimeType": "application/json",
        "responseJsonSchema": AnswerOutput.model_json_schema(),
    }


def test_generate_structured_rejects_output_that_violates_schema() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "candidates": [{
                    "finishReason": "STOP",
                    "content": {"parts": [{"text": '{"unexpected": "value"}'}]},
                }],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        gateway = GeminiGateway(make_settings(), client=client)
        with pytest.raises(
            GeminiGatewayError,
            match="output did not match the requested schema",
        ):
            gateway.generate_structured(
                system_prompt="Use the supplied evidence.",
                user_prompt="Which PR fixes the issue?",
                output_model=AnswerOutput,
            )


def test_api_failure_is_sanitized_without_retrying() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            429,
            json={"error": {"message": "synthetic-test-key private source text"}},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        gateway = GeminiGateway(make_settings(), client=client)
        with pytest.raises(GeminiGatewayError) as error:
            gateway.generate_structured(
                system_prompt="Use the supplied evidence.",
                user_prompt="Which PR fixes the issue?",
                output_model=AnswerOutput,
            )

    assert str(error.value) == "Gemini request failed (HTTP 429)"
    assert "synthetic-test-key" not in str(error.value)
    assert "private source text" not in str(error.value)
    assert len(requests) == 1
