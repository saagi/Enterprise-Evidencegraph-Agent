"""Exercise fixture ingestion through PostgreSQL with isolated source IDs."""

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import delete, select

from app.domain.entity_registry import create_default_entity_registry
from app.domain.models import RelationshipType, Source
from app.domain.services import (
    EntityResolver,
    EventExtractor,
    EvidenceExtractor,
)
from app.ingestion.connectors import (
    GitHubPRConnector,
    JiraConnector,
    SourceConnector,
    SourceRecord,
)
from app.ingestion.orchestrator import IngestionOrchestrator
from app.ingestion.persistence import PostgresPersistenceService
from app.ingestion.processor import ArtifactProcessor
from app.storage.postgres import PostgresDatabase
from app.storage.repositories import (
    PostgresEntityRepository,
)
from app.storage.schema import (
    ArtifactRow,
    EntityRow,
    EventRow,
    EvidenceRow,
    RelationshipRow,
)
from scripts import ingest_fixtures

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://evidencegraph:evidencegraph@127.0.0.1:5432/evidencegraph",
)

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"


def load_fixture(source: str, filename: str) -> dict[str, Any]:
    path = FIXTURES_DIR / source / filename
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


@pytest.fixture
def database() -> Iterator[PostgresDatabase]:
    db = PostgresDatabase(DATABASE_URL)
    try:
        yield db
    finally:
        db.dispose()


def build_orchestrator(
    database: PostgresDatabase, connector: SourceConnector
) -> IngestionOrchestrator:
    entity_repo = PostgresEntityRepository(database)

    processor = ArtifactProcessor(
        entity_registry=create_default_entity_registry(),
        entity_resolver=EntityResolver(entity_repo),
        event_extractor=EventExtractor(),
        evidence_extractor=EvidenceExtractor(),
        relationship_extractor=None,
    )

    return IngestionOrchestrator(
        connector=connector,
        entity_repository=entity_repo,
        processor=processor,
        persistence=PostgresPersistenceService(database),
    )


def test_jira_ingestion_end_to_end(database: PostgresDatabase) -> None:
    payload = load_fixture("jira", "PAY-1842.json")

    # Use a unique Jira key to isolate this test from other runs.
    ticket_key = f"TEST-{uuid4().hex[:8].upper()}"

    payload["key"] = ticket_key

    if isinstance(payload.get("fields"), dict):
        payload["fields"]["summary"] = "Synthetic payment failure"

    record = SourceRecord(
        source=Source.JIRA,
        source_id=ticket_key,
        payload=payload,
        metadata={},
    )

    orchestrator = build_orchestrator(
        database,
        JiraConnector(),
    )

    entity_id = f"jira:{ticket_key}"
    artifact_id = f"artifact:jira:{ticket_key}"

    try:
        result = orchestrator.ingest(record)

        assert result.artifact_id == artifact_id
        assert any(entity.id == entity_id for entity in result.entities)

        with database.session() as session:
            assert session.get(EntityRow, entity_id) is not None
            assert session.get(ArtifactRow, artifact_id) is not None

            events = (
                session.query(EventRow)
                .filter(EventRow.entity_id == entity_id)
                .all()
            )
            assert len(events) >= 1

    finally:
        with database.session() as session:
            session.execute(
                delete(EventRow).where(EventRow.entity_id == entity_id)
            )
            session.execute(
                delete(EvidenceRow).where(
                    EvidenceRow.entity_ids.contains([entity_id])
                )
            )
            session.execute(
                delete(EntityRow).where(EntityRow.id == entity_id)
            )
            session.execute(
                delete(ArtifactRow).where(ArtifactRow.id == artifact_id)
            )


@pytest.mark.parametrize(
    ("key", "number", "reverse_type", "cue"),
    [
        ("PAY-1842", 829, RelationshipType.IMPLEMENTED_BY, "Fixes"),
        ("ORD-2204", 905, RelationshipType.IMPLEMENTED_BY, "Resolves"),
        ("REP-3102", 906, RelationshipType.DISCUSSED_IN, "Proposed workaround for"),
    ],
)
def test_github_ingestion_end_to_end(
    database: PostgresDatabase, key: str, number: int, reverse_type: RelationshipType, cue: str
) -> None:
    """Persist the precise claim and its source without promoting a rejected fix."""
    ticket_key = f"TEST-{uuid4().int}"
    ticket = load_fixture("jira", f"{key}.json")
    ticket["key"] = ticket_key
    jira_record = SourceRecord(
        source=Source.JIRA, source_id=ticket_key, payload=ticket, metadata={}
    )
    payload = load_fixture("github", f"PR-{number}.json")
    repo = f"acme/test-{uuid4().hex}"
    pr_number = payload["number"]
    payload["base"]["repo"]["full_name"] = repo
    payload["body"] = payload["body"].replace(key, ticket_key.lower())
    # Keep links to other PRs isolated from any previously loaded demo data.
    payload["body"] = payload["body"].replace("acme/order-service", repo)
    if not payload["merged"]:
        payload["body"] += f"\nFixes {ticket_key}."

    record = SourceRecord(
        source=Source.GITHUB,
        source_id=f"{repo}:pr:{pr_number}",
        payload=payload,
        metadata={},
    )

    orchestrator = build_orchestrator(
        database,
        GitHubPRConnector(),
    )

    entity_id = f"github:{repo}:pr:{pr_number}"
    artifact_id = f"artifact:{entity_id}"
    ticket_id = f"jira:{ticket_key}"
    ids = [entity_id, ticket_id]

    try:
        build_orchestrator(database, JiraConnector()).ingest(jira_record)
        # A title match and a different key sharing its prefix are insufficient.
        earlier = record.model_copy(
            update={"payload": {**payload, "title": ticket_key, "body": f"See {ticket_key}0."}}
        )
        assert orchestrator.ingest(earlier).relationships == []

        first = orchestrator.ingest(record)
        result = orchestrator.ingest(record)

        assert result.artifact_id == artifact_id
        assert any(entity.id == entity_id for entity in result.entities)

        with database.session() as session:
            assert session.get(EntityRow, entity_id) is not None
            assert session.get(ArtifactRow, artifact_id) is not None

            links = session.scalars(
                select(RelationshipRow).where(RelationshipRow.source_entity_id.in_(ids))
            ).all()
            expected = {
                (entity_id, RelationshipType.REFERENCES.value, ticket_id): ticket_key.lower(),
                (ticket_id, reverse_type.value, entity_id): f"{cue} {ticket_key.lower()}",
            }
            assert len(links) == len(expected)
            assert {r.id for r in links} == {r.id for r in first.relationships}
            assert {r.id for r in links} == {r.id for r in result.relationships}
            for link in links:
                origin = link.provenance
                assert origin["artifact_id"] == artifact_id
                assert origin["source_path"] == "/content/body"
                excerpt = payload["body"][origin["start_offset"] : origin["end_offset"]]
                triple = (link.source_entity_id, link.relationship_type, link.target_entity_id)
                assert excerpt == origin["evidence_text"] == expected[triple]

            events = (
                session.query(EventRow)
                .filter(EventRow.entity_id == entity_id)
                .all()
            )
            assert len(events) >= 1

            # GitHub events must not be attributed to Jira.
            assert all(
                event.entity_id == entity_id
                for event in events
            )

    finally:
        _remove_test_records(database, ids)


def test_fixture_loader_resolves_mutual_pr_links_on_first_run(
    database: PostgresDatabase, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Both directions must exist before a second load can mask a missing forward link."""
    repo = f"acme/test-{uuid4().hex}"
    records = []
    for number, target in ((904, 905), (905, 904)):
        payload = load_fixture("github", f"PR-{number}.json")
        payload["base"]["repo"]["full_name"] = repo
        payload["body"] = f"Related change in https://github.com/{repo}/pull/{target}."
        record = SourceRecord(
            source=Source.GITHUB, source_id=f"{repo}:pr:{number}", payload=payload, metadata={}
        )
        records.append((GitHubPRConnector(), record))

    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)
    monkeypatch.setattr(ingest_fixtures, "_load_fixtures", lambda root: records)
    ids = [f"github:{record.source_id}" for _, record in records]
    try:
        for _ in range(2):
            assert ingest_fixtures.main() == 0
            report = json.loads(capsys.readouterr().out)
            assert report["processed_artifacts"] == report["relationships"] == 2
            assert report["relationships_by_type"] == {"mentions": 2}
            with database.session() as session:
                rows = session.scalars(
                    select(RelationshipRow).where(RelationshipRow.source_entity_id.in_(ids))
                ).all()
                assert {row.id for row in rows} == {
                    f"relationship:{ids[0]}:mentions:{ids[1]}",
                    f"relationship:{ids[1]}:mentions:{ids[0]}",
                }
    finally:
        _remove_test_records(database, ids)


def _remove_test_records(database: PostgresDatabase, ids: list[str]) -> None:
    with database.session() as session:
        session.execute(delete(RelationshipRow).where(RelationshipRow.source_entity_id.in_(ids)))
        session.execute(delete(EventRow).where(EventRow.entity_id.in_(ids)))
        for owner_id in ids:
            session.execute(delete(EvidenceRow).where(EvidenceRow.entity_ids.contains([owner_id])))
        session.execute(delete(EntityRow).where(EntityRow.id.in_(ids)))
        artifact_ids = [f"artifact:{owner_id}" for owner_id in ids]
        session.execute(delete(ArtifactRow).where(ArtifactRow.id.in_(artifact_ids)))
