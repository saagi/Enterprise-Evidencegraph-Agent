"""Index canonical PostgreSQL records and search their source-backed passages."""

import argparse
import json
import os
from collections.abc import Sequence
from typing import Any

from dotenv import dotenv_values
from neo4j.exceptions import DriverError, Neo4jError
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
from app.storage.schema import ArtifactRow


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
    parser.add_argument(
        "--graph", action="store_true", help="Include verified one-hop links in query results"
    )
    parser.add_argument("--limit", type=int, help="Maximum number of final passages")
    args = parser.parse_args(argv)
    if args.answer and args.query is None:
        parser.error("--answer requires --query")
    if args.graph and args.query is None:
        parser.error("--graph requires --query")
    if not args.index_all and not args.index_artifact and args.query is None:
        parser.error("Provide --index-all, --index-artifact, or --query")
    if args.query is not None and not args.query.strip():
        parser.error("--query must not be blank")
    if args.limit is not None and args.limit < 1:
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
            question_graph = None
            if args.graph:
                stage = "graph lookup"
                if not settings.neo4j_password:
                    raise SemanticSearchError("Set NEO4J_PASSWORD to use --graph")
                neo4j = Neo4jDatabase(
                    uri=settings.neo4j_uri,
                    username=settings.neo4j_username,
                    password=settings.neo4j_password.get_secret_value(),
                    database=settings.neo4j_database,
                )
                try:
                    question_graph = retrieve_question_graph(
                        args.query,
                        entities=PostgresEntityRepository(database),
                        graph=Neo4jGraphRepository(neo4j),
                        relationships=PostgresRelationshipRepository(database),
                    )
                finally:
                    neo4j.dispose()

            stage = "search and canonical passage retrieval"
            report["matches"] = retrieve_passages(
                args.query,
                embedding=embedding,
                store=store,
                artifacts=artifacts,
                evidence=evidence,
                limit=args.limit if args.limit is not None else settings.final_passage_limit,
                question_graph=question_graph,
            )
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
    except (SQLAlchemyError, DriverError, Neo4jError, OSError, ValueError):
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
