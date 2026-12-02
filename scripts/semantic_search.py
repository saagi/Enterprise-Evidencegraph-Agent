"""Index canonical PostgreSQL records and search their source-backed passages."""

import argparse
import hashlib
import json
import os
import re
from collections.abc import Sequence
from typing import Any

from dotenv import dotenv_values
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from transformers import AutoTokenizer

from app.answering import AnswerGenerationError, generate_answer
from app.config import get_settings
from app.domain.models import Source
from app.ingestion.chunking import ArtifactChunker
from app.models.bge_embeddings import BGEEmbeddingError, BGEEmbeddingGateway
from app.models.factory import create_llm_gateway
from app.models.gemini_gateway import GeminiGatewayError
from app.models.openai_gateway import LLMGatewayError
from app.storage.postgres import PostgresDatabase
from app.storage.qdrant import QdrantError, QdrantVectorStore
from app.storage.repositories import (
    PostgresArtifactRepository,
    PostgresEvidenceRepository,
)
from app.storage.schema import ArtifactRow


class SemanticSearchError(RuntimeError):
    """A safe explanation of missing or inconsistent canonical search data."""


def _index(
    artifact_ids: Sequence[str],
    artifacts: PostgresArtifactRepository,
    evidence: PostgresEvidenceRepository,
    embedding: BGEEmbeddingGateway,
    store: QdrantVectorStore,
    revision: str,
) -> int:
    tokenizer = AutoTokenizer.from_pretrained(
        BGEEmbeddingGateway.model,
        revision=revision,
        local_files_only=True,
    )
    chunker = ArtifactChunker(tokenizer)
    chunks = []

    for artifact_id in dict.fromkeys(artifact_ids):
        artifact = artifacts.get_artifact(artifact_id)
        if artifact is None:
            raise SemanticSearchError("Artifact not found; ingest canonical data first")

        owner_id = f"{artifact.source.value}:{artifact.source_id}"
        owned_evidence = []
        for item in evidence.get_evidence_for_entity(owner_id):
            if item.location is None or not item.location.artifact_id:
                raise SemanticSearchError("Evidence lacks explicit artifact ownership")
            if item.location.artifact_id == artifact.id:
                owned_evidence.append(item)
        chunks.extend(chunker.chunk(artifact, owned_evidence))

    if not chunks:
        raise SemanticSearchError("Selected artifacts contain no supported text")

    vectors = embedding.embed_documents([chunk.embedding_input for chunk in chunks])
    return len(store.upsert(chunks, vectors))


def _hydrate(
    match: dict[str, Any],
    artifacts: PostgresArtifactRepository,
    evidence: PostgresEvidenceRepository,
) -> dict[str, Any]:
    payload = match["payload"]
    artifact = artifacts.get_artifact(payload["artifact_id"])
    if artifact is None:
        raise SemanticSearchError("Search result refers to a missing canonical artifact")

    path = payload.get("source_path")
    evidence_id = payload.get("evidence_id")
    original: object = None
    section_name = ""

    if evidence_id is not None:
        if not isinstance(evidence_id, str) or path != "/content":
            raise SemanticSearchError("Invalid evidence reference in search result")
        item = evidence.get_evidence(evidence_id)
        if (
            item is None
            or item.source != artifact.source
            or item.location is None
            or item.location.artifact_id != artifact.id
        ):
            raise SemanticSearchError("Search result evidence ownership is invalid")
        original = item.content
        section_name = item.evidence_type.value
    elif artifact.source == Source.JIRA and path == "/content/description":
        original = artifact.content.get("description")
        section_name = "Description"
    elif artifact.source == Source.GITHUB and path == "/content/body":
        original = artifact.content.get("body")
        section_name = "Body"
    elif artifact.source == Source.JIRA and isinstance(path, str):
        comment_path = re.fullmatch(r"/content/comments/(\d+)/body", path)
        comments = artifact.content.get("comments")
        if comment_path and isinstance(comments, list):
            index = int(comment_path.group(1))
            if index < len(comments) and isinstance(comments[index], dict):
                original = comments[index].get("body")
                section_name = "Comment"

    start = payload.get("start_offset")
    end = payload.get("end_offset")
    if (
        not isinstance(original, str)
        or type(start) is not int
        or type(end) is not int
        or not 0 <= start < end <= len(original)
    ):
        raise SemanticSearchError("Search result has invalid source location or offsets")

    passage = original[start:end]
    embedding_input = (
        f"Source: {artifact.source.value}\n"
        f"Title: {artifact.title or ''}\n"
        f"Section: {section_name}\n\n"
        f"{passage}"
    )
    if (
        hashlib.sha256(passage.encode()).hexdigest() != payload.get("text_hash")
        or hashlib.sha256(embedding_input.encode()).hexdigest() != payload.get("input_hash")
    ):
        raise SemanticSearchError(
            "Search result is stale; canonical content changed since indexing"
        )

    return {
        "artifact_id": artifact.id,
        "evidence_id": evidence_id,
        "source": artifact.source.value,
        "title": artifact.title,
        "source_path": path,
        "start_offset": start,
        "end_offset": end,
        "score": match["score"],
        "text": passage,
    }


def main(argv: Sequence[str] | None = None) -> int:
    """Index artifacts, search verified passages, and optionally generate an answer."""
    parser = argparse.ArgumentParser(description=__doc__)
    indexing = parser.add_mutually_exclusive_group()
    indexing.add_argument(
        "--index-all",
        action="store_true",
        help="Index all canonical Jira/GitHub artifacts from PostgreSQL",
    )
    indexing.add_argument(
        "--index-artifact",
        action="append",
        default=[],
        help="Canonical artifact ID to index; repeat for multiple artifacts",
    )
    parser.add_argument("--query", help="Question to search against indexed passages")
    parser.add_argument(
        "--answer",
        action="store_true",
        help="Generate a cited answer from retrieved passages using the configured LLM",
    )
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args(argv)
    if args.answer and args.query is None:
        parser.error("--answer requires --query")
    if not args.index_all and not args.index_artifact and args.query is None:
        parser.error("Provide --index-all, --index-artifact, or --query")
    if args.query is not None and not args.query.strip():
        parser.error("--query must not be blank")
    if args.limit < 1:
        parser.error("--limit must be positive")

    database: PostgresDatabase | None = None
    store: QdrantVectorStore | None = None
    stage = "configuration"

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

        stage = "PostgreSQL connection"
        with database.engine.connect():
            pass
        artifacts = PostgresArtifactRepository(database)
        evidence = PostgresEvidenceRepository(database)

        artifact_ids = args.index_artifact
        if args.index_all:
            stage = "canonical artifact discovery"
            with database.session() as session:
                artifact_ids = list(session.scalars(
                    select(ArtifactRow.id)
                    .where(ArtifactRow.source.in_([
                        Source.JIRA.value,
                        Source.GITHUB.value,
                    ]))
                    .order_by(ArtifactRow.id)
                ))
            if not artifact_ids and args.query is None:
                print(json.dumps({"indexed_chunks": 0, "matches": []}, indent=2))
                return 0

        stage = "Qdrant collection"
        store = QdrantVectorStore(settings)
        store.ensure_collection()

        stage = "BGE model loading"
        embedding = BGEEmbeddingGateway(revision=settings.bge_model_revision)
        report: dict[str, Any] = {"indexed_chunks": 0, "matches": []}

        if artifact_ids:
            stage = "indexing"
            report["indexed_chunks"] = _index(
                artifact_ids,
                artifacts,
                evidence,
                embedding,
                store,
                settings.bge_model_revision,
            )

        if args.query is not None:
            stage = "search"
            matches = store.search(embedding.embed_query(args.query), limit=args.limit)
            stage = "canonical passage retrieval"
            report["matches"] = [
                _hydrate(match, artifacts, evidence) for match in matches
            ]
            report["query"] = args.query

            if args.answer:
                stage = "answer generation"
                if report["matches"]:
                    with create_llm_gateway(settings) as gateway:
                        answer = generate_answer(args.query, report["matches"], gateway)
                else:
                    answer = generate_answer(args.query, [])
                report["answer"] = answer.model_dump(mode="json")

        print(json.dumps(report, indent=2))
        return 0
    except (
        SemanticSearchError,
        BGEEmbeddingError,
        QdrantError,
        AnswerGenerationError,
        GeminiGatewayError,
        LLMGatewayError,
    ) as exc:
        print(json.dumps({"stage": stage, "error": str(exc)}))
        return 1
    except (SQLAlchemyError, OSError, ValueError):
        print(json.dumps({
            "stage": stage,
            "error": (
                "Operation failed; check services, configuration, "
                "model cache, and LLM settings"
            ),
        }))
        return 1
    finally:
        if store is not None:
            store.close()
        if database is not None:
            database.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
