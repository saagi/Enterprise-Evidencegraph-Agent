"""Resolve graph links and verify semantic passages against canonical records."""

import hashlib
import re
from collections.abc import Iterator
from typing import Any

from app.config import get_settings
from app.domain.entity_registry import identify_question_entity_ids
from app.domain.interfaces import EntityRepository, GraphRepository
from app.domain.models import CanonicalArtifact, DomainModel, Entity, Relationship, Source
from app.ingestion.chunking import ArtifactChunker
from app.ingestion.processor import ArtifactProcessor
from app.models.bge_embeddings import BGEEmbeddingGateway
from app.storage.qdrant import QdrantVectorStore
from app.storage.repositories import (
    PostgresArtifactRepository,
    PostgresEvidenceRepository,
    PostgresRelationshipRepository,
)


class QuestionGraph(DomainModel):
    """Entities named in a question, additional neighbors and verified directed links."""

    seeds: list[Entity]
    neighbors: list[Entity]
    relationships: list[Relationship]


def retrieve_question_graph(
    question: str,
    *,
    entities: EntityRepository,
    graph: GraphRepository,
    relationships: PostgresRelationshipRepository,
) -> QuestionGraph:
    """Resolve a standalone question and verify one hop against PostgreSQL."""
    seeds = {}
    for entity_id in identify_question_entity_ids(question):
        entity = entities.get(entity_id)
        if entity is not None:
            seeds[entity_id] = entity

    neighbors: dict[str, Entity] = {}
    links = []
    for projected in graph.get_relationships(list(seeds)):
        # Neo4j replay is upsert-only. A deleted or changed link can still be visible.
        canonical = relationships.get(projected.id)
        if canonical is None or canonical != projected:
            continue
        source, target = canonical.source_entity_id, canonical.target_entity_id
        other_id = target if source in seeds else source
        if other_id not in seeds and other_id not in neighbors:
            neighbor = entities.get(other_id)
            if neighbor is None:
                continue
            neighbors[other_id] = neighbor
        links.append(canonical)

    return QuestionGraph(
        seeds=list(seeds.values()),
        neighbors=[neighbors[key] for key in sorted(neighbors)],
        relationships=links,
    )


class SemanticSearchError(RuntimeError):
    """A safe explanation of missing or inconsistent canonical search data."""


def retrieve_passages(
    question: str,
    *,
    embedding: BGEEmbeddingGateway,
    store: QdrantVectorStore,
    artifacts: PostgresArtifactRepository,
    evidence: PostgresEvidenceRepository,
    limit: int | None = None,
    question_graph: QuestionGraph | None = None,
) -> list[dict[str, Any]]:
    """Combine ranked vector matches with verified one-hop passages for this question.

    Pass the result of retrieve_question_graph for the same standalone question
    to include linked records. Omit it for a vector-only comparison.
    """
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Question must not be blank")
    settings = get_settings()
    if limit is None:
        limit = settings.final_passage_limit
    if type(limit) is not int or limit < 1:
        raise ValueError("Search limit must be a positive integer")

    matches = store.search(
        embedding.embed_query(question), limit=max(limit, settings.vector_candidate_limit)
    )
    # Artifact and evidence copies can have different offsets and point IDs.
    # Keep the highest-ranked verified citation for each exact source/text pair.
    ranked: dict[tuple[str, str], dict[str, Any]] = {}
    for match in matches:
        passage = _hydrate(match, artifacts, evidence)
        ranked.setdefault((passage["artifact_id"], passage["text"]), passage)

    if not question_graph or not question_graph.relationships:
        return list(ranked.values())[:limit]

    linked: dict[tuple[str, str], dict[str, Any]] = {}
    chunker = ArtifactChunker(embedding.tokenizer)
    for passage in _linked_passages(question_graph, artifacts, evidence, chunker):
        key = (passage["artifact_id"], passage["text"])
        if key in ranked:
            ranked[key]["relationships"] = passage["relationships"]
        linked.setdefault(key, ranked.get(key, passage))

    # Protect the best semantic result, then give each linked artifact one slot.
    selected = {}
    if ranked:
        first = next(iter(ranked))
        selected[first] = ranked[first]
    covered = {key[0] for key in selected}
    for key, passage in linked.items():
        if key[0] not in covered:
            selected[key] = passage
            covered.add(key[0])
    for candidates in (ranked, linked):
        for key, passage in candidates.items():
            selected.setdefault(key, passage)
    return list(selected.values())[:limit]


def _linked_passages(
    graph: QuestionGraph,
    artifacts: PostgresArtifactRepository,
    evidence: PostgresEvidenceRepository,
    chunker: ArtifactChunker,
) -> Iterator[dict[str, Any]]:
    """Recheck source claims before using incident links to recover canonical text."""
    entities = [*graph.neighbors, *graph.seeds]
    sources: dict[str, CanonicalArtifact] = {}
    for entity in entities:
        artifact = artifacts.get_artifact(f"artifact:{entity.id}")
        if artifact is None:
            continue
        if artifact.source != entity.source or artifact.source_id != entity.source_id:
            raise SemanticSearchError("Graph artifact ownership is invalid")
        sources[entity.id] = artifact

    # Both stores can still contain a previously extracted link after a PR edit.
    current = {}
    for entity in entities:
        source = sources.get(entity.id)
        if source is not None and source.source == Source.GITHUB:
            for link in ArtifactProcessor.extract_pr_relationships(source, entity, entities):
                current[(link.source_entity_id, link.relationship_type, link.target_entity_id)] = (
                    link.provenance
                )

    by_entity: dict[str, list[dict[str, Any]]] = {}
    for link in graph.relationships:
        start, end = link.source_entity_id, link.target_entity_id
        if start not in sources or end not in sources:
            continue
        if current.get((start, link.relationship_type, end)) != link.provenance:
            continue
        for endpoint in (start, end):
            by_entity.setdefault(endpoint, []).append(link.model_dump(mode="json"))

    for entity_id, artifact in sources.items():
        if entity_id not in by_entity:
            continue
        owned = [
            item for item in evidence.get_evidence_for_entity(entity_id)
            if item.location is not None and item.location.artifact_id == artifact.id
        ]
        for chunk in chunker.chunk(artifact, owned):
            yield {
                "artifact_id": artifact.id,
                "evidence_id": chunk.evidence_id,
                "source": artifact.source.value,
                "title": artifact.title,
                "source_path": chunk.source_path,
                "start_offset": chunk.start_offset,
                "end_offset": chunk.end_offset,
                "score": None,
                "text": chunk.text,
                "relationships": by_entity[entity_id],
            }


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
