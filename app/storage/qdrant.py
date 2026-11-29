"""Qdrant storage and search for externally generated BGE embeddings."""

import hashlib
import json
import math
from collections.abc import Sequence
from typing import Any
from uuid import NAMESPACE_URL, uuid5

import httpx

from app.config import Settings
from app.ingestion.chunking import Chunk
from app.models.bge_embeddings import BGEEmbeddingGateway


class QdrantError(RuntimeError):
    """A Qdrant failure without credentials, passage text, or response bodies."""


class QdrantVectorStore:
    """Store vectors and canonical references without generating embeddings.

    Call ensure_collection explicitly before indexing or searching. Identical
    chunk inputs and locations produce identical point IDs. Changed or removed
    chunks require later cleanup; this adapter does not implement replacement.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        try:
            url = httpx.URL(settings.qdrant_url)
        except httpx.InvalidURL:
            raise ValueError("Invalid Qdrant URL") from None
        if (
            url.scheme not in ("http", "https")
            or not url.host
            or url.username
            or url.password
            or url.query
            or url.fragment
        ):
            raise ValueError("Qdrant requires an HTTP(S) URL without credentials or query")

        self._url = str(url).rstrip("/")
        self._path = f"/collections/{settings.qdrant_collection}"
        self._timeout = settings.qdrant_timeout_seconds
        self._owns_client = client is None
        self._client = client if client is not None else httpx.Client()
        self._ready = False
        self._embedding_metadata = {
            "model": BGEEmbeddingGateway.model,
            "revision": settings.bge_model_revision,
            "normalized": True,
            "query_instruction": BGEEmbeddingGateway.query_instruction,
        }

    def close(self) -> None:
        """Close the HTTP client if this adapter created it."""
        if self._owns_client:
            self._client.close()

    def ensure_collection(self) -> None:
        """Create a missing collection or reject incompatible existing settings."""
        self._ready = False
        result = self._request("GET", self._path, allow_missing=True)
        if result is None:
            self._request(
                "PUT",
                self._path,
                payload={
                    "vectors": {
                        "size": BGEEmbeddingGateway.dimensions,
                        "distance": "Cosine",
                    },
                    "metadata": self._embedding_metadata,
                },
            )
            result = self._request("GET", self._path)

        try:
            config = result["config"]
            vectors = config["params"]["vectors"]
            compatible = (
                vectors["size"] == BGEEmbeddingGateway.dimensions
                and vectors["distance"] == "Cosine"
                and config.get("metadata") == self._embedding_metadata
            )
        except (KeyError, TypeError):
            raise QdrantError("Qdrant returned invalid collection configuration") from None
        if not compatible:
            raise QdrantError("Collection configuration does not match the pinned BGE model")
        self._ready = True

    def upsert(
        self,
        chunks: Sequence[Chunk],
        vectors: Sequence[Sequence[float]],
    ) -> list[str]:
        """Upsert a fully validated batch and return its deterministic point IDs."""
        if len(chunks) != len(vectors):
            raise ValueError("Each chunk requires exactly one vector")
        if not chunks:
            return []
        self._require_ready()

        points = []
        for chunk, vector in zip(chunks, vectors, strict=True):
            values = self._validate_vector(vector)
            if (
                not chunk.artifact_id
                or not chunk.text.strip()
                or chunk.start_offset < 0
                or chunk.end_offset - chunk.start_offset != len(chunk.text)
            ):
                raise ValueError("Chunk text and provenance are invalid")

            input_hash = hashlib.sha256(chunk.embedding_input.encode()).hexdigest()
            payload = {
                "artifact_id": chunk.artifact_id,
                "evidence_id": chunk.evidence_id,
                "record_type": "evidence" if chunk.evidence_id is not None else "artifact",
                "source_path": chunk.source_path,
                "section_name": chunk.section_name,
                "start_offset": chunk.start_offset,
                "end_offset": chunk.end_offset,
                "text_hash": hashlib.sha256(chunk.text.encode()).hexdigest(),
                "input_hash": input_hash,
            }
            identity = json.dumps(
                {
                    "embedding": self._embedding_metadata,
                    "artifact_id": chunk.artifact_id,
                    "evidence_id": chunk.evidence_id,
                    "source_path": chunk.source_path,
                    "start_offset": chunk.start_offset,
                    "end_offset": chunk.end_offset,
                    "input_hash": input_hash,
                },
                sort_keys=True,
            )
            points.append({
                "id": str(uuid5(NAMESPACE_URL, identity)),
                "vector": values,
                "payload": payload,
            })

        result = self._request(
            "PUT",
            f"{self._path}/points?wait=true",
            payload={"points": points},
        )
        if not isinstance(result, dict) or result.get("status") != "completed":
            raise QdrantError("Qdrant did not confirm completion of the upsert")
        return [point["id"] for point in points]

    def search(
        self,
        vector: Sequence[float],
        *,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Return Qdrant matches containing scores and canonical-reference payloads."""
        self._require_ready()
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("Search limit must be a positive integer")

        result = self._request(
            "POST",
            f"{self._path}/points/query",
            payload={
                "query": self._validate_vector(vector),
                "limit": limit,
                "with_payload": True,
                "with_vector": False,
            },
        )
        if not isinstance(result, dict) or not isinstance(result.get("points"), list):
            raise QdrantError("Qdrant returned invalid search results")

        points = result["points"]
        for point in points:
            if not isinstance(point, dict):
                raise QdrantError("Qdrant returned an invalid search match")
            payload = point.get("payload")
            score = point.get("score")
            if (
                not isinstance(payload, dict)
                or not isinstance(payload.get("artifact_id"), str)
                or isinstance(score, bool)
                or not isinstance(score, (int, float))
                or not math.isfinite(score)
            ):
                raise QdrantError("Qdrant returned invalid match provenance or score")
        return points

    def _require_ready(self) -> None:
        if not self._ready:
            raise QdrantError("Call ensure_collection before indexing or searching")

    @staticmethod
    def _validate_vector(vector: Sequence[float]) -> list[float]:
        if len(vector) != BGEEmbeddingGateway.dimensions:
            raise ValueError("Expected a 384-dimensional BGE vector")
        try:
            valid = all(
                not isinstance(value, bool)
                and isinstance(value, (int, float))
                and math.isfinite(value)
                for value in vector
            )
            values = [float(value) for value in vector] if valid else []
            normalized = valid and math.isclose(
                math.hypot(*values), 1.0, rel_tol=1e-4, abs_tol=1e-4
            )
        except (OverflowError, TypeError):
            raise ValueError("Invalid BGE vector values") from None
        if not normalized:
            raise ValueError("BGE vectors must contain finite, normalized values")
        return values

    def _request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        allow_missing: bool = False,
    ) -> Any:
        try:
            response = self._client.request(
                method,
                self._url + path,
                json=payload,
                timeout=self._timeout,
                follow_redirects=False,
            )
            if allow_missing and response.status_code == 404:
                return None
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as exc:
            raise QdrantError(
                f"Qdrant request failed (HTTP {exc.response.status_code})"
            ) from None
        except (httpx.HTTPError, ValueError):
            raise QdrantError("Qdrant request failed or returned invalid JSON") from None
        if not isinstance(body, dict) or body.get("status") != "ok" or "result" not in body:
            raise QdrantError("Qdrant returned an invalid response")
        return body["result"]
