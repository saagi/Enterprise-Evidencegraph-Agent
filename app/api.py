"""HTTP access to verified retrieval and evidence-grounded answers."""

import os
from collections.abc import AsyncIterator
from contextlib import ExitStack, asynccontextmanager
from threading import Lock

import httpx
from dotenv import dotenv_values
from fastapi import FastAPI, HTTPException, Request
from neo4j.exceptions import DriverError, Neo4jError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from app.answering import AnswerGenerationError, GroundedAnswer, generate_answer
from app.config import get_settings
from app.conversation import (
    ConversationContext,
    MessageIntent,
    classify_message,
    estimate_context_tokens,
)
from app.models.bge_embeddings import BGEEmbeddingError, BGEEmbeddingGateway
from app.models.factory import create_llm_gateway
from app.models.gemini_gateway import GeminiGatewayError
from app.models.openai_gateway import LLMGatewayError
from app.retrieval import SemanticSearchError, retrieve_passages, retrieve_question_graph
from app.storage.neo4j import Neo4jDatabase
from app.storage.neo4j_repositories import Neo4jGraphRepository
from app.storage.postgres import PostgresDatabase
from app.storage.qdrant import QdrantError, QdrantVectorStore
from app.storage.repositories import (
    PostgresArtifactRepository,
    PostgresEntityRepository,
    PostgresEvidenceRepository,
    PostgresRelationshipRepository,
)


class AskRequest(BaseModel):
    """A question, optional conversation context, and retrieval limit."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=5000, strict=True)
    limit: int = Field(
        default_factory=lambda: get_settings().final_passage_limit,
        ge=1,
        le=20,
        strict=True,
    )
    context: ConversationContext | None = None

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

            application.state.graph = None
            if settings.neo4j_password:
                neo4j = Neo4jDatabase(
                    uri=settings.neo4j_uri,
                    username=settings.neo4j_username,
                    password=settings.neo4j_password.get_secret_value(),
                    database=settings.neo4j_database,
                )
                resources.callback(neo4j.dispose)
                application.state.graph = Neo4jGraphRepository(neo4j)
                application.state.entities = PostgresEntityRepository(database)
                application.state.relationships = PostgresRelationshipRepository(database)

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
            DriverError,
            Neo4jError,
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
    """Classify messages and retrieve evidence for investigation requests."""
    state = request.app.state
    question = body.question
    context = body.context if body.context is not None else ConversationContext()
    max_tokens = state.settings.conversation_context_max_tokens
    if estimate_context_tokens(question, context) > max_tokens:
        raise HTTPException(
            status_code=422,
            detail=(
                "Conversation exceeds the context budget; "
                "shorten the question or start a new chat"
            ),
        )

    try:
        with create_llm_gateway(state.settings) as gateway:
            resolution = classify_message(
                question,
                context,
                gateway,
                max_tokens=max_tokens,
            )
    except (GeminiGatewayError, LLMGatewayError, ValidationError):
        raise HTTPException(
            status_code=502,
            detail="Message classification failed or returned an invalid result",
        ) from None
    except (httpx.HTTPError, OSError, ValueError):
        raise HTTPException(
            status_code=503,
            detail="Message classification is unavailable or incorrectly configured",
        ) from None

    if resolution.intent != MessageIntent.INVESTIGATION:
        if resolution.response is None:
            raise HTTPException(
                status_code=502,
                detail="Message classification returned an invalid response",
            )
        return GroundedAnswer(
            answer=resolution.response,
            insufficient_evidence=(
                resolution.intent == MessageIntent.CLARIFICATION
            ),
            citations=[],
        )

    if resolution.question is None:
        raise HTTPException(
            status_code=502,
            detail="Message classification returned an invalid investigation",
        )
    question = resolution.question

    try:
        question_graph = None
        if state.graph is not None:
            try:
                question_graph = retrieve_question_graph(
                    question,
                    entities=state.entities,
                    graph=state.graph,
                    relationships=state.relationships,
                )
            except ValueError as exc:
                # Malformed stored graph data is not an invalid user question.
                raise SemanticSearchError("Invalid graph evidence") from exc

        # Serialize retrieval around the shared CPU model.
        with state.retrieval_lock:
            passages = retrieve_passages(
                question,
                embedding=state.embedding,
                store=state.store,
                artifacts=state.artifacts,
                evidence=state.evidence,
                limit=body.limit,
                question_graph=question_graph,
            )
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail="Question could not be embedded; try a shorter question",
        ) from None
    except (
        SQLAlchemyError,
        DriverError,
        Neo4jError,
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
        return generate_answer(question, [])

    try:
        with create_llm_gateway(state.settings) as gateway:
            return generate_answer(question, passages, gateway)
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
