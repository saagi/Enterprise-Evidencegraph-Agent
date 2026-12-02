"""Gemini implementation of the provider-independent structured LLM contract."""

from urllib.parse import quote

import httpx
from pydantic import ValidationError

from app.config import Settings
from app.models.gateway import StructuredOutputT


class GeminiGatewayError(RuntimeError):
    """A sanitized Gemini failure without credentials or source content."""


class GeminiGateway:
    """Generate validated structured output through Gemini's REST API.

    Construction makes no requests. The configured model must support
    generateContent and JSON-schema output. No retries or fallback models
    are selected automatically.
    """

    _BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        settings: Settings,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        secret = settings.gemini_api_key
        if secret is None or not secret.get_secret_value().strip():
            raise ValueError("GEMINI_API_KEY is required")
        model = settings.gemini_model
        if model is None or not model.strip():
            raise ValueError("GEMINI_MODEL is required")

        self._model = model.strip().removeprefix("models/")
        if not self._model:
            raise ValueError("GEMINI_MODEL must identify a model")
        self._api_key = secret.get_secret_value()
        self._timeout = settings.llm_timeout_seconds
        self._owns_client = client is None
        self._client = client if client is not None else httpx.Client()

    def close(self) -> None:
        """Close the HTTP client if this adapter created it."""
        if self._owns_client:
            self._client.close()

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        output_model: type[StructuredOutputT],
    ) -> StructuredOutputT:
        """Request JSON-schema output and validate it against the supplied model."""
        if not all(
            isinstance(prompt, str) and prompt.strip()
            for prompt in (system_prompt, user_prompt)
        ):
            raise ValueError("System and user prompts must not be blank")

        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{
                "role": "user",
                "parts": [{"text": user_prompt}],
            }],
            "generationConfig": {
                "candidateCount": 1,
                "responseMimeType": "application/json",
                "responseJsonSchema": output_model.model_json_schema(),
            },
        }
        try:
            response = self._client.post(
                f"{self._BASE_URL}/{quote(self._model, safe='')}:generateContent",
                headers={"x-goog-api-key": self._api_key},
                json=payload,
                timeout=self._timeout,
                follow_redirects=False,
            )
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as exc:
            raise GeminiGatewayError(
                f"Gemini request failed (HTTP {exc.response.status_code})"
            ) from None
        except (httpx.HTTPError, ValueError):
            raise GeminiGatewayError(
                "Gemini request failed or returned invalid JSON"
            ) from None

        text = self._response_text(body)
        try:
            return output_model.model_validate_json(text)
        except ValidationError:
            raise GeminiGatewayError(
                "Gemini output did not match the requested schema"
            ) from None

    @staticmethod
    def _response_text(body: object) -> str:
        if not isinstance(body, dict):
            raise GeminiGatewayError("Gemini returned an invalid response object")

        feedback = body.get("promptFeedback")
        if isinstance(feedback, dict) and feedback.get("blockReason"):
            raise GeminiGatewayError("Gemini blocked the request")

        candidates = body.get("candidates")
        if (
            not isinstance(candidates, list)
            or len(candidates) != 1
            or not isinstance(candidates[0], dict)
        ):
            raise GeminiGatewayError("Gemini returned no valid response candidate")

        candidate = candidates[0]
        if candidate.get("finishReason") != "STOP":
            raise GeminiGatewayError("Gemini returned an incomplete or blocked response")

        content = candidate.get("content")
        parts = content.get("parts") if isinstance(content, dict) else None
        if not isinstance(parts, list) or not parts:
            raise GeminiGatewayError("Gemini returned no response content")

        texts = []
        for part in parts:
            if not isinstance(part, dict):
                raise GeminiGatewayError("Gemini returned invalid response content")
            if part.get("thought") is True:
                continue
            text = part.get("text")
            if not isinstance(text, str):
                raise GeminiGatewayError("Gemini returned non-text response content")
            texts.append(text)

        result = "".join(texts)
        if not result.strip():
            raise GeminiGatewayError("Gemini returned an empty response")
        return result
