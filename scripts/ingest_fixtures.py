"""Load synthetic Jira and GitHub fixtures into canonical PostgreSQL storage."""

import json
import os
from collections import Counter
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from app.domain.entity_registry import GITHUB_PR_URL_PATTERN, create_default_entity_registry
from app.domain.models import Source
from app.domain.services import EntityResolver, EventExtractor, EvidenceExtractor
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
from app.storage.repositories import PostgresEntityRepository


def _load_fixtures(root: Path) -> list[tuple[SourceConnector, SourceRecord]]:
    """Read and normalize every fixture before database writes begin."""
    records: list[tuple[SourceConnector, SourceRecord]] = []
    identities: set[str] = set()

    for source, connector, directory in (
        (Source.JIRA, JiraConnector(), "jira"),
        (Source.GITHUB, GitHubPRConnector(), "github"),
    ):
        for path in sorted((root / directory).glob("*.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            if source == Source.JIRA:
                source_id = payload["key"]
            else:
                repository = payload["base"]["repo"]["full_name"]
                source_id = f"{repository}:pr:{payload['number']}"

            record = SourceRecord(
                source=source,
                source_id=source_id,
                payload=payload,
                metadata={
                    "synthetic": True,
                    "fixture": path.relative_to(root).as_posix(),
                },
            )
            artifact = connector.normalize(record)
            if artifact.id in identities:
                raise ValueError("Fixtures contain duplicate artifact identities")
            identities.add(artifact.id)
            records.append((connector, record))

    if not records:
        raise ValueError("No Jira or GitHub fixtures found")
    return records


def main() -> int:
    """Ingest fixtures using deterministic processing and per-artifact commits."""
    database: PostgresDatabase | None = None
    stage = "fixture validation"
    processed = 0
    counts = {"jira": 0, "github": 0}
    event_count = 0
    evidence_count = 0
    relationship_types: dict[str, str] = {}
    pending: list[tuple[IngestionOrchestrator, SourceRecord]] = []

    try:
        root = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
        records = _load_fixtures(root)

        stage = "database configuration"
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

        entities = PostgresEntityRepository(database)
        processor = ArtifactProcessor(
            entity_registry=create_default_entity_registry(),
            entity_resolver=EntityResolver(entities),
            event_extractor=EventExtractor(),
            evidence_extractor=EvidenceExtractor(),
        )
        persistence = PostgresPersistenceService(database)

        stage = "ingestion"
        for connector, record in records:
            orchestrator = IngestionOrchestrator(
                connector=connector,
                entity_repository=entities,
                processor=processor,
                persistence=persistence,
            )
            result = orchestrator.ingest(record)
            processed += 1
            counts[record.source.value] += 1
            event_count += len(result.events)
            evidence_count += len(result.evidence)
            relationship_types.update(
                (r.id, r.relationship_type.value) for r in result.relationships
            )
            if record.source == Source.GITHUB and any(
                resolution.entity_id is None and GITHUB_PR_URL_PATTERN.fullmatch(resolution.mention)
                for resolution in result.entity_resolutions
            ):
                pending.append((orchestrator, record))

        # A pair of PRs can reference each other, so sorting alone cannot resolve them.
        stage = "forward PR references"
        for orchestrator, record in pending:
            result = orchestrator.ingest(record)
            relationship_types.update(
                (r.id, r.relationship_type.value) for r in result.relationships
            )

        print(json.dumps({
            "processed_artifacts": processed,
            "by_source": counts,
            "events": event_count,
            "evidence": evidence_count,
            "relationships": len(relationship_types),
            "relationships_by_type": Counter(relationship_types.values()),
        }, indent=2))
        return 0
    except (SQLAlchemyError, OSError, ValueError, KeyError, TypeError):
        print(json.dumps({
            "stage": stage,
            "processed_artifacts": processed,
            "error": (
                "Fixture ingestion failed; check fixture format, "
                "database configuration, and service availability"
            ),
        }))
        return 1
    finally:
        if database is not None:
            database.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
