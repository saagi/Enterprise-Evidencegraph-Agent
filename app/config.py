from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_environment: str = "development"

    llm_provider: str = "openai"
    llm_model: str = "gpt-5-mini"

    llm_api_key: str | None = Field(
        default=None,
        repr=False,
    )

    llm_timeout_seconds: float = 30.0
    llm_max_retries: int = 2

    conversation_context_max_tokens: int = Field(
        default=8000,
        gt=0,
        description="Estimated conversation token budget using four characters per token",
    )

    gemini_api_key: SecretStr | None = Field(default=None, repr=False)
    gemini_model: str | None = Field(default=None, min_length=1)

    cohere_api_key: SecretStr | None = Field(default=None, repr=False)
    embedding_model: str = "embed-v5.0-fast"
    embedding_dimensions: int = Field(default=1024, ge=1)
    embedding_timeout_seconds: float = Field(default=30.0, gt=0)

    bge_model_revision: str = Field(
        default="5c38ec7c405ec4b44b94cc5a9bb96e735b38267a",
        pattern=r"^[0-9a-f]{40}$",
    )

    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_collection: str = Field(
        default="evidencegraph_bge_small_v1",
        pattern=r"^[a-zA-Z0-9_-]+$",
    )
    qdrant_timeout_seconds: float = Field(default=30.0, gt=0)

    vector_candidate_limit: int = Field(default=15, ge=1)
    final_passage_limit: int = Field(default=5, ge=1, le=20)

    neo4j_uri: str = "bolt://127.0.0.1:7687"
    neo4j_username: str = "neo4j"
    neo4j_password: SecretStr | None = Field(default=None, repr=False)
    neo4j_database: str = "neo4j"


@lru_cache
def get_settings() -> Settings:
    """Return the cached application settings."""

    return Settings()
