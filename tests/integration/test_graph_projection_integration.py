import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event, Lock
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app import api, retrieval
from app.answering import generate_answer
from app.config import get_settings
from app.conversation import MessageIntent, MessageResolution
from app.domain.entity_registry import create_default_entity_registry
from app.domain.models import (
    CanonicalArtifact,
    Entity,
    EntityType,
    Relationship,
    RelationshipType,
    Source,
)
from app.domain.services import (
    EntityResolver,
    EventExtractor,
    EvidenceExtractor,
    ExtractedRelationship,
    RelationshipExtractionOutput,
    RelationshipExtractor,
)
from app.ingestion.connectors import JiraConnector, SourceRecord
from app.ingestion.orchestrator import IngestionOrchestrator
from app.ingestion.persistence import GraphProjectionError, PostgresPersistenceService
from app.ingestion.processor import ArtifactProcessor, ProcessingResult
from app.models.gemini_gateway import GeminiGatewayError
from app.storage.graph_projection import PostgresGraphProjection
from app.storage.neo4j import Neo4jDatabase
from app.storage.neo4j_repositories import Neo4jEntityRepository, Neo4jGraphRepository
from app.storage.postgres import PostgresDatabase
from app.storage.repositories import (
    PostgresArtifactRepository,
    PostgresEntityRepository,
    PostgresEvidenceRepository,
    PostgresRelationshipRepository,
)
from app.storage.schema import ArtifactRow, EntityRow, EventRow, EvidenceRow, RelationshipRow


@pytest.fixture
def records():
    token = uuid4().hex
    timestamp = datetime.now(UTC)
    source_id = f"SYNC-{int(token[:12], 16)}"
    repo = f"acme/sync-{token}"
    entities = [
        Entity(
            id=f"jira:{source_id}",
            type=EntityType.JIRA_TICKET,
            name="Synchronization test",
            source=Source.JIRA,
            source_id=source_id,
            created_at=timestamp,
            updated_at=timestamp,
        ),
        Entity(
            id=f"github:{repo}:pr:829",
            type=EntityType.GITHUB_PR,
            name="Related PR",
            source=Source.GITHUB,
            source_id=f"{repo}:pr:829",
            created_at=timestamp,
            updated_at=timestamp,
            metadata={"repository": repo},
        ),
    ]
    artifact = CanonicalArtifact(
        id=f"artifact:jira:{source_id}",
        source=Source.JIRA,
        source_id=source_id,
        artifact_type="jira_ticket",
        title="Synchronization test",
        content={},
        created_at=timestamp,
        updated_at=timestamp,
    )
    relationship = Relationship(
        id=f"relationship:{token}",
        source_entity_id=entities[0].id,
        relationship_type=RelationshipType.IMPLEMENTED_BY,
        target_entity_id=entities[1].id,
        confidence=0.95,
        provenance={"artifact_id": artifact.id},
        created_at=timestamp,
        observed_at=timestamp,
    )
    return artifact, entities, relationship


@pytest.fixture
def postgres(records):
    database = PostgresDatabase(
        os.getenv(
            "DATABASE_URL",
            "postgresql+psycopg://evidencegraph:evidencegraph@127.0.0.1:5432/evidencegraph",
        )
    )
    RelationshipRow.__table__.create(database.engine, checkfirst=True)
    _, entities, _ = records
    ids = [entity.id for entity in entities]
    try:
        yield database
    finally:
        with database.session() as session:
            session.execute(delete(RelationshipRow).where(RelationshipRow.source_entity_id.in_(ids)))
            session.execute(delete(EventRow).where(EventRow.entity_id.in_(ids)))
            for entity_id in ids:
                session.execute(
                    delete(EvidenceRow).where(EvidenceRow.entity_ids.contains([entity_id]))
                )
            session.execute(delete(EntityRow).where(EntityRow.id.in_(ids)))
            artifact_ids = [f"artifact:{entity_id}" for entity_id in ids]
            session.execute(delete(ArtifactRow).where(ArtifactRow.id.in_(artifact_ids)))
        database.dispose()


@pytest.fixture
def projection(postgres, records):
    local_env = dotenv_values(Path(__file__).resolve().parents[2] / ".env")
    password = os.getenv("NEO4J_PASSWORD") or local_env.get("NEO4J_PASSWORD")
    if not password:
        pytest.skip("NEO4J_PASSWORD is required for live projection tests")
    database = Neo4jDatabase(
        os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687"),
        os.getenv("NEO4J_USERNAME", "neo4j"),
        password,
        database=os.getenv("NEO4J_DATABASE", "neo4j"),
    )
    entities = Neo4jEntityRepository(database)
    graph = Neo4jGraphRepository(database)
    _, endpoints, relationship = records
    ids = [entity.id for entity in endpoints]
    try:
        graph.ensure_schema()
        yield SimpleNamespace(
            entities=entities,
            graph=graph,
            database=database,
            replay=PostgresGraphProjection(postgres, entities, graph),
        )
    finally:
        with database.session() as session:
            # Remove only edges incident to these UUID-scoped test nodes.
            session.run(
                "MATCH (entity:Entity) WHERE entity.id IN $ids DETACH DELETE entity",
                ids=ids,
            ).consume()
            session.run(
                "MATCH (identity:RelationshipIdentity {id: $id}) DELETE identity",
                id=relationship.id,
            ).consume()
            # The extractor uses its own canonical relationship ID in the end-to-end case.
            session.run(
                "MATCH (identity:RelationshipIdentity) "
                "WHERE identity.source_entity_id IN $ids DELETE identity",
                ids=ids,
            ).consume()
        database.dispose()


def test_postgres_failure_never_starts_graph_projection(postgres, records):
    artifact, entities, relationship = records
    replay = MagicMock()
    result = ProcessingResult(
        artifact_id=artifact.id,
        entities=entities,
        relationships=[relationship.model_copy(update={"target_entity_id": "missing:sync"})],
    )

    with pytest.raises(IntegrityError):
        PostgresPersistenceService(postgres, replay).persist(artifact, result)

    replay.replay.assert_not_called()
    assert PostgresRelationshipRepository(postgres).get(relationship.id) is None


def test_graph_failure_leaves_postgres_committed_and_replay_recovers(
    postgres, projection, records
):
    artifact, entities, relationship = records
    failing_graph = MagicMock(wraps=projection.graph)
    failing_graph.save_relationship.side_effect = RuntimeError("Simulated Neo4j failure")
    replay = PostgresGraphProjection(postgres, projection.entities, failing_graph)
    result = ProcessingResult(
        artifact_id=artifact.id, entities=entities, relationships=[relationship]
    )

    with pytest.raises(GraphProjectionError, match="PostgreSQL ingestion committed"):
        PostgresPersistenceService(postgres, replay).persist(artifact, result)

    assert PostgresRelationshipRepository(postgres).get(relationship.id) == relationship
    assert projection.entities.get(entities[0].id) == entities[0]
    assert projection.graph.get_neighbors(entities[0].id) == []

    projection.replay.replay()
    projection.replay.replay()

    assert projection.graph.get_neighbors(entities[0].id) == [entities[1]]
    with projection.database.session() as session:
        record = session.run(
            "MATCH ()-[edge {id: $id}]->() RETURN count(edge) AS count",
            id=relationship.id,
        ).single(strict=True)
        assert record["count"] == 1


def test_projection_reads_preserved_postgres_creation_times(postgres, projection, records):
    artifact, entities, relationship = records
    result = ProcessingResult(
        artifact_id=artifact.id, entities=entities, relationships=[relationship]
    )
    PostgresPersistenceService(postgres).persist(artifact, result)
    later = relationship.created_at + timedelta(days=1)
    refreshed = result.model_copy(
        update={
            "entities": [entity.model_copy(update={"created_at": later}) for entity in entities],
            "relationships": [relationship.model_copy(update={"created_at": later})],
        }
    )

    PostgresPersistenceService(postgres, projection.replay).persist(artifact, refreshed)

    assert projection.entities.get(entities[0].id).created_at == entities[0].created_at
    with projection.database.session() as session:
        record = session.run(
            "MATCH ()-[edge {id: $id}]->() RETURN edge.created_at AS created_at",
            id=relationship.id,
        ).single(strict=True)
        assert record["created_at"].to_native() == relationship.created_at


def test_jira_pr_url_ingestion_persists_and_projects_relationship(postgres, projection, records):
    artifact, entities, _ = records
    source, target = entities
    repository = PostgresEntityRepository(postgres)
    repository.save(target)
    repo = target.metadata["repository"]
    url = f"https://github.com/{repo}/pull/829"
    gateway = MagicMock()
    gateway.generate_structured.return_value = RelationshipExtractionOutput(
        relationships=[
            ExtractedRelationship(
                source_mention=source.source_id,
                target_mention=url,
                relationship_type=RelationshipType.IMPLEMENTED_BY,
                confidence=0.95,
                evidence_text=f"Fix implemented in {url}",
            )
        ]
    )
    processor = ArtifactProcessor(
        create_default_entity_registry(),
        EntityResolver(repository),
        EventExtractor(),
        EvidenceExtractor(),
        RelationshipExtractor(gateway),
    )
    orchestrator = IngestionOrchestrator(
        JiraConnector(), repository, processor,
        PostgresPersistenceService(postgres, projection.replay),
    )
    record = SourceRecord(
        source=Source.JIRA,
        source_id=source.source_id,
        payload={
            "fields": {
                "summary": f"{source.source_id} investigation",
                "description": f"Fix implemented in {url}",
                "status": {"name": "In Progress"},
                "created": artifact.created_at.isoformat(),
                "updated": artifact.updated_at.isoformat(),
            }
        },
        metadata={},
    )

    result = orchestrator.ingest(record)
    result = orchestrator.ingest(record)

    assert len(result.relationships) == 1
    relationship = result.relationships[0]
    assert relationship.target_entity_id == target.id
    assert PostgresRelationshipRepository(postgres).get(relationship.id) == relationship
    assert projection.graph.get_neighbors(source.id) == [target]
    with postgres.session() as session:
        assert session.scalar(
            select(func.count()).select_from(RelationshipRow)
            .where(RelationshipRow.source_entity_id == source.id)
        ) == 1


def test_question_traverses_only_current_canonical_links(postgres, projection, records):
    """A stale projection must never supply a claim for a question about a ticket or PR."""
    artifact, entities, fix = records
    ticket, pr = entities
    repo = pr.metadata["repository"]
    reference = fix.model_copy(update={
        "id": f"{fix.id}:reference",
        "source_entity_id": pr.id,
        "target_entity_id": ticket.id,
        "relationship_type": RelationshipType.REFERENCES,
        "provenance": {"artifact_id": f"artifact:{pr.id}", "evidence_text": ticket.source_id},
    })
    PostgresPersistenceService(postgres, projection.replay).persist(
        artifact,
        ProcessingResult(
            artifact_id=artifact.id, entities=entities, relationships=[reference, fix]
        ),
    )
    relationships = PostgresRelationshipRepository(postgres)

    def lookup(question: str) -> retrieval.QuestionGraph:
        return retrieval.retrieve_question_graph(
            question,
            entities=PostgresEntityRepository(postgres),
            graph=projection.graph,
            relationships=relationships,
        )

    result = lookup(f"Can we close {ticket.source_id.lower()}? What about PR #829?")
    assert result.seeds == [ticket]
    assert result.neighbors == [pr]
    assert result.relationships == [fix, reference]

    result = lookup(f"Explain https://github.com/{repo}/pull/829")
    assert result.seeds == [pr]
    assert result.neighbors == [ticket]
    assert result.relationships == [fix, reference]

    result = lookup(f"Compare {repo} PR #829 with {ticket.source_id} and {repo}#829")
    assert result.seeds == [pr, ticket]
    assert result.neighbors == []
    assert result.relationships == [fix, reference]
    assert lookup(f"PR #829 or {repo}#830?").seeds == []

    # Change one canonical claim and remove the other without replaying Neo4j.
    relationships.save(fix.model_copy(update={"provenance": {"evidence_text": "revised"}}))
    with postgres.session() as session:
        session.execute(delete(RelationshipRow).where(RelationshipRow.id == reference.id))
    result = lookup(ticket.source_id)
    assert result.seeds == [ticket]
    assert result.neighbors == []
    assert result.relationships == []


type LinkedTicket = tuple[str, CanonicalArtifact, CanonicalArtifact, Relationship]


@pytest.fixture
def linked_ticket(
    postgres: PostgresDatabase,
    projection: SimpleNamespace,
    records: tuple[CanonicalArtifact, list[Entity], Relationship],
) -> LinkedTicket:
    """Store a ticket whose linked PR is the only source for the CI failure."""
    artifact, entities, fix = records
    ticket, pr = entities
    question = f"Can we close {ticket.source_id}?"
    body = f"Regression coverage for {ticket.source_id}. CI times out waiting for a webhook."
    pr_artifact = artifact.model_copy(update={
        "id": f"artifact:{pr.id}", "source": pr.source, "source_id": pr.source_id,
        "artifact_type": "github_pr", "title": pr.name, "content": {"body": body},
    })
    artifact = artifact.model_copy(update={
        "content": {"description": "Duplicate payments", "comments": [{"body": "Still open"}]},
    })
    start = body.index(ticket.source_id)
    reference = fix.model_copy(update={
        "source_entity_id": pr.id, "target_entity_id": ticket.id,
        "relationship_type": RelationshipType.REFERENCES,
        "provenance": {
            "artifact_id": pr_artifact.id, "source_path": "/content/body",
            "start_offset": start, "end_offset": start + len(ticket.source_id),
            "evidence_text": ticket.source_id, "method": "explicit_jira_reference",
        },
    })
    artifacts = PostgresArtifactRepository(postgres)
    artifacts.upsert(pr_artifact)
    PostgresPersistenceService(postgres, projection.replay).persist(
        artifact, ProcessingResult(
            artifact_id=artifact.id, entities=entities, relationships=[reference]
        ),
    )
    return question, artifact, pr_artifact, reference


def test_linked_passage_survives_vector_duplicates_and_a_missing_vector(
    postgres: PostgresDatabase,
    projection: SimpleNamespace,
    linked_ticket: LinkedTicket,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A PR's blocker must reach the final results once, even outside the vector shortlist."""
    question, artifact, pr_artifact, reference = linked_ticket
    body = pr_artifact.content["body"]
    artifacts = PostgresArtifactRepository(postgres)
    graph = retrieval.retrieve_question_graph(
        question, entities=PostgresEntityRepository(postgres), graph=projection.graph,
        relationships=PostgresRelationshipRepository(postgres),
    )
    embedding = MagicMock()
    embedding.tokenizer.return_value = {"input_ids": [1, 2, 3]}
    store = MagicMock()
    monkeypatch.setattr(get_settings(), "vector_candidate_limit", 4)
    monkeypatch.setattr(get_settings(), "final_passage_limit", 2)

    def match(
        owner: CanonicalArtifact, path: str, section: str, text: str, score: float
    ) -> dict[str, Any]:
        prefix = f"Source: {owner.source.value}\nTitle: {owner.title}\nSection: {section}\n\n"
        return {"score": score, "payload": {
            "artifact_id": owner.id, "source_path": path, "start_offset": 0,
            "end_offset": len(text), "text_hash": hashlib.sha256(text.encode()).hexdigest(),
            "input_hash": hashlib.sha256((prefix + text).encode()).hexdigest(),
        }}

    top = match(artifact, "/content/description", "Description", "Duplicate payments", 0.9)
    comment = match(artifact, "/content/comments/0/body", "Comment", "Still open", 0.8)
    low = match(pr_artifact, "/content/body", "Body", body, 0.4)
    store.search.return_value = [top, top, comment, low]

    def search(
        *, question_graph: retrieval.QuestionGraph | None = None, limit: int | None = None
    ) -> list[dict[str, Any]]:
        return retrieval.retrieve_passages(
            question, embedding=embedding, store=store, artifacts=artifacts,
            evidence=PostgresEvidenceRepository(postgres), question_graph=question_graph,
            limit=limit,
        )

    baseline = search()
    assert [p["text"] for p in baseline] == ["Duplicate payments", "Still open"]
    assert store.search.call_args.kwargs["limit"] == 4
    gateway = MagicMock()
    gateway.generate_structured.return_value = SimpleNamespace(
        answer="Still open.", insufficient_evidence=False, citation_labels=["P2"]
    )
    generate_answer(question, baseline, gateway)
    prompt = json.loads(gateway.generate_structured.call_args.kwargs["user_prompt"])
    assert "relationships" not in prompt

    for include_pr in (True, False):
        store.search.return_value = [top, top, comment] + ([low] if include_pr else [])
        combined = search(question_graph=graph)
        assert [p["text"] for p in combined] == ["Duplicate payments", body]
        linked = combined[1]
        assert linked["artifact_id"] == pr_artifact.id
        assert body[linked["start_offset"]:linked["end_offset"]] == linked["text"]
        assert linked["relationships"] == [reference.model_dump(mode="json")]
        assert linked["score"] == (0.4 if include_pr else None)

        gateway.generate_structured.return_value = SimpleNamespace(
            answer="CI times out waiting for a webhook.",
            insufficient_evidence=False,
            citation_labels=["P2"],
        )
        answer = generate_answer(question, combined, gateway)
        prompt = json.loads(gateway.generate_structured.call_args.kwargs["user_prompt"])
        assert [p["text"] for p in prompt["passages"]].count(body) == 1
        assert prompt["relationships"] == [{
            "source_entity_id": reference.source_entity_id,
            "relationship_type": "references",
            "target_entity_id": reference.target_entity_id,
            "passage_labels": ["P1", "P2"],
        }]
        (citation,) = answer.citations
        assert citation.artifact_id == pr_artifact.id
        assert citation.text == body[citation.start_offset:citation.end_offset]

    assert len(search(question_graph=graph, limit=1)) == 1
    search(limit=6)
    assert store.search.call_args.kwargs["limit"] == 6
    # A reingested body can invalidate an old upsert-only link in both stores.
    artifacts.upsert(pr_artifact.model_copy(update={"content": {"body": "Unrelated change"}}))
    assert search(question_graph=graph) == baseline


@pytest.mark.parametrize("follow_up", [False, True], ids=["direct", "follow-up"])
def test_ask_cites_linked_pr_missing_from_vector_results(
    linked_ticket: LinkedTicket, monkeypatch: pytest.MonkeyPatch, follow_up: bool
) -> None:
    """The API must use the resolved ticket to recover evidence absent from vector search."""
    question, ticket, pr, reference = linked_ticket
    payload: dict[str, object] = {"question": question}
    if follow_up:
        payload = {
            "question": "Can we close it?",
            "context": {"original_question": f"What happened to {ticket.source_id}?"},
        }
    replies = [
        MessageResolution(
            intent=MessageIntent.INVESTIGATION,
            question=question,
            response=None,
        ),
        SimpleNamespace(
            answer="CI times out waiting for a webhook.",
            insufficient_evidence=False,
            citation_labels=["P1"],
        ),
    ]
    gateway = MagicMock()
    gateway.generate_structured.side_effect = replies
    embedding = MagicMock()
    embedding.tokenizer.return_value = {"input_ids": [1, 2, 3]}
    store = MagicMock()
    store.search.return_value = []
    monkeypatch.setattr(api, "create_llm_gateway", lambda settings: nullcontext(gateway))
    monkeypatch.setattr(api, "BGEEmbeddingGateway", lambda revision: embedding)
    monkeypatch.setattr(api, "QdrantVectorStore", lambda settings: store)

    with TestClient(api.app) as client:
        response = client.post("/ask", json=payload)

    assert response.status_code == 200
    (citation,) = response.json()["citations"]
    assert citation["artifact_id"] == pr.id
    assert citation["text"] == pr.content["body"]
    embedding.embed_query.assert_called_once_with(question)
    assert gateway.generate_structured.call_count == 2
    classification = gateway.generate_structured.call_args_list[0]
    assert classification.kwargs["output_model"] is MessageResolution
    classification_input = json.loads(classification.kwargs["user_prompt"])
    assert classification_input["question"] == payload["question"]
    if follow_up:
        assert classification_input["context"]["original_question"] == (
            f"What happened to {ticket.source_id}?"
        )
    prompt = json.loads(gateway.generate_structured.call_args.kwargs["user_prompt"])
    assert prompt["question"] == question
    assert prompt["relationships"][0]["source_entity_id"] == reference.source_entity_id


@pytest.mark.parametrize(
    ("question", "intent", "reply"),
    [
        ("Hi", MessageIntent.GREETING, "Hello! How can I help?"),
        ("Thanks!", MessageIntent.ACKNOWLEDGEMENT, "You're welcome!"),
        (
            "What can you do?",
            MessageIntent.CAPABILITIES,
            "I can investigate Jira issues and GitHub pull requests.",
        ),
        (
            "What is the capital of France?",
            MessageIntent.OUT_OF_SCOPE,
            "I specialize in internal engineering investigations.",
        ),
        (
            "What happened to that one?",
            MessageIntent.CLARIFICATION,
            "Which issue are you referring to?",
        ),
    ],
    ids=[
        "greeting",
        "acknowledgement",
        "capabilities",
        "out-of-scope",
        "clarification",
    ],
)
def test_ask_skips_retrieval_for_non_investigation_messages(
    monkeypatch: pytest.MonkeyPatch,
    question: str,
    intent: MessageIntent,
    reply: str,
) -> None:
    """Conversational requests must never retrieve or expose internal evidence."""
    gateway = MagicMock()
    gateway.generate_structured.return_value = MessageResolution(
        intent=intent,
        question=None,
        response=reply,
    )
    graph_lookup = MagicMock()
    passage_search = MagicMock()

    monkeypatch.setattr(api, "create_llm_gateway", lambda settings: nullcontext(gateway))
    monkeypatch.setattr(api, "retrieve_question_graph", graph_lookup)
    monkeypatch.setattr(api, "retrieve_passages", passage_search)
    monkeypatch.setattr(api, "BGEEmbeddingGateway", MagicMock())
    monkeypatch.setattr(api, "QdrantVectorStore", MagicMock())

    with TestClient(api.app) as client:
        response = client.post("/ask", json={"question": question})

    assert response.status_code == 200
    assert response.json() == {
        "answer": reply,
        "insufficient_evidence": intent == MessageIntent.CLARIFICATION,
        "citations": [],
    }
    gateway.generate_structured.assert_called_once()
    graph_lookup.assert_not_called()
    passage_search.assert_not_called()


def test_invalid_classification_prevents_retrieval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reject invalid classification output before accessing evidence."""
    gateway = MagicMock()
    gateway.generate_structured.side_effect = GeminiGatewayError(
        "Invalid structured classification"
    )
    graph_lookup = MagicMock()
    passage_search = MagicMock()

    monkeypatch.setattr(api, "create_llm_gateway", lambda settings: nullcontext(gateway))
    monkeypatch.setattr(api, "retrieve_question_graph", graph_lookup)
    monkeypatch.setattr(api, "retrieve_passages", passage_search)
    monkeypatch.setattr(api, "BGEEmbeddingGateway", MagicMock())
    monkeypatch.setattr(api, "QdrantVectorStore", MagicMock())

    with TestClient(api.app) as client:
        response = client.post("/ask", json={"question": "Investigate PAY-1901"})

    assert response.status_code == 502
    assert response.json() == {
        "detail": "Message classification failed or returned an invalid result"
    }
    graph_lookup.assert_not_called()
    passage_search.assert_not_called()


def test_concurrent_replay_waits_and_projects_latest_committed_snapshot(
    postgres, projection, records
):
    artifact, entities, relationship = records
    PostgresPersistenceService(postgres).persist(
        artifact,
        ProcessingResult(artifact_id=artifact.id, entities=entities, relationships=[relationship]),
    )
    entered = Event()
    release = Event()
    second_started = Event()
    overlapping_write = Event()
    guard = Lock()
    first_call = True

    def save(entity):
        nonlocal first_call
        with guard:
            should_pause = first_call
            first_call = False
        if should_pause:
            entered.set()
            if not release.wait(timeout=10):
                raise RuntimeError("Replay test timed out waiting for release")
        elif not release.is_set():
            overlapping_write.set()
        projection.entities.save(entity)

    pausing_entities = MagicMock(wraps=projection.entities)
    pausing_entities.save.side_effect = save
    replay = PostgresGraphProjection(postgres, pausing_entities, projection.graph)

    def second_replay():
        second_started.set()
        replay.replay()

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(replay.replay)
        try:
            assert entered.wait(timeout=10)
            updated = entities[0].model_copy(update={"name": "Committed during first replay"})
            PostgresEntityRepository(postgres).save(updated)
            second = pool.submit(second_replay)
            assert second_started.wait(timeout=10)
            assert not overlapping_write.wait(timeout=0.25)
        finally:
            release.set()
        first.result(timeout=10)
        second.result(timeout=10)

    assert projection.entities.get(updated.id) == updated
    assert projection.graph.get_neighbors(updated.id) == [entities[1]]
