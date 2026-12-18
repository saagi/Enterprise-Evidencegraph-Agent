"""HTTP access to verified retrieval and evidence-grounded answers."""

import os
from collections.abc import AsyncIterator
from contextlib import ExitStack, asynccontextmanager
from threading import Lock

import httpx
from dotenv import dotenv_values
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from app.answering import AnswerGenerationError, GroundedAnswer, generate_answer
from app.config import get_settings
from app.models.bge_embeddings import BGEEmbeddingError, BGEEmbeddingGateway
from app.models.factory import create_llm_gateway
from app.models.gemini_gateway import GeminiGatewayError
from app.models.openai_gateway import LLMGatewayError
from app.retrieval import SemanticSearchError, retrieve_passages
from app.storage.postgres import PostgresDatabase
from app.storage.qdrant import QdrantError, QdrantVectorStore
from app.storage.repositories import (
    PostgresArtifactRepository,
    PostgresEvidenceRepository,
)


class AskRequest(BaseModel):
    """A question and the maximum number of passages to retrieve."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=5000, strict=True)
    limit: int = Field(default=5, ge=1, le=20, strict=True)

    @field_validator("question")
    @classmethod
    def validate_question(cls, value: str) -> str:
        """Reject whitespace-only questions."""
        if not value.strip():
            raise ValueError("Question must not be blank")
        return value.strip()


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Initialize shared resources and release them on shutdown."""
    with ExitStack() as resources:
        try:
            settings = get_settings()
            local_env = dotenv_values(".env")
            database_url = (
                os.getenv("DATABASE_URL")
                or local_env.get("DATABASE_URL")
                or "postgresql+psycopg://evidencegraph:evidencegraph@127.0.0.1:5432/evidencegraph"
            )
            url = make_url(database_url).update_query_dict({"connect_timeout": "5"})
            database = PostgresDatabase(url.render_as_string(hide_password=False))
            resources.callback(database.dispose)
            with database.engine.connect():
                pass

            store = QdrantVectorStore(settings)
            resources.callback(store.close)
            store.ensure_collection()

            embedding = BGEEmbeddingGateway(revision=settings.bge_model_revision)
            application.state.settings = settings
            application.state.store = store
            application.state.embedding = embedding
            application.state.artifacts = PostgresArtifactRepository(database)
            application.state.evidence = PostgresEvidenceRepository(database)
            application.state.retrieval_lock = Lock()
        except (
            SQLAlchemyError,
            QdrantError,
            BGEEmbeddingError,
            httpx.HTTPError,
            OSError,
            ValueError,
        ):
            raise RuntimeError(
                "API startup failed; check services, configuration, and model cache"
            ) from None

        yield


app = FastAPI(title="Enterprise EvidenceGraph Agent", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    """Report process liveness without calling external services."""
    return {"status": "ok"}


@app.post("/ask", response_model=GroundedAnswer)
def ask(body: AskRequest, request: Request) -> GroundedAnswer:
    """Retrieve verified passages and generate an answer with source references."""
    state = request.app.state
    try:
        # Serialize retrieval around the shared CPU model.
        with state.retrieval_lock:
            passages = retrieve_passages(
                body.question,
                embedding=state.embedding,
                store=state.store,
                artifacts=state.artifacts,
                evidence=state.evidence,
                limit=body.limit,
            )
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail="Question could not be embedded; try a shorter question",
        ) from None
    except (
        SQLAlchemyError,
        SemanticSearchError,
        QdrantError,
        BGEEmbeddingError,
        httpx.HTTPError,
        OSError,
    ):
        raise HTTPException(
            status_code=503,
            detail="Evidence retrieval is unavailable",
        ) from None

    if not passages:
        return generate_answer(body.question, [])

    try:
        with create_llm_gateway(state.settings) as gateway:
            return generate_answer(body.question, passages, gateway)
    except (AnswerGenerationError, GeminiGatewayError, LLMGatewayError):
        raise HTTPException(
            status_code=502,
            detail="Answer generation failed or returned invalid source references",
        ) from None
    except (httpx.HTTPError, OSError, ValueError):
        raise HTTPException(
            status_code=503,
            detail="Answer provider is unavailable or incorrectly configured",
        ) from None
