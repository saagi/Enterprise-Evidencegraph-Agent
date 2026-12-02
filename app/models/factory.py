"""Select and manage the configured LLM gateway."""

from collections.abc import Iterator
from contextlib import contextmanager

from app.config import Settings
from app.models.gateway import LLMGateway
from app.models.gemini_gateway import GeminiGateway
from app.models.openai_gateway import OpenAIGateway


@contextmanager
def create_llm_gateway(settings: Settings) -> Iterator[LLMGateway]:
    """Yield the configured gateway and close it when the caller finishes."""
    provider = settings.llm_provider.strip().lower()
    gateway: OpenAIGateway | GeminiGateway

    if provider == "openai":
        gateway = OpenAIGateway(settings)
    elif provider == "gemini":
        gateway = GeminiGateway(settings)
    else:
        raise ValueError(
            "Unsupported LLM_PROVIDER; expected 'openai' or 'gemini'"
        )

    try:
        yield gateway
    finally:
        gateway.close()
