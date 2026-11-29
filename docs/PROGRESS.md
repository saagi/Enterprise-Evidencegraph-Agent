# Progress

## 2026-11-29: Live semantic retrieval from canonical PostgreSQL data

- Current working flow: canonical PostgreSQL artifacts/evidence → source-aware
  chunks → pinned BGE embeddings → Qdrant search → verified PostgreSQL passages.
- BGE-small uses revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`,
  CPU inference, and normalized 384-dimensional vectors. Real inference and
  offline cache loading were verified.
- Added app/ingestion/chunking.py. Source parsing remains private to the
  chunker; it preserves provenance, includes prefixes/special tokens in the
  512-token maximum, and targets 64-token overlap within sections.
- Added Qdrant v1.20.2 to Docker Compose with persistent storage and a
  localhost-only REST port. Added its settings to app/config.py.
- Added app/storage/qdrant.py using existing HTTPX. It validates collection/model
  compatibility, upserts deterministic point IDs, and returns scored canonical
  references without duplicating passage bodies in Qdrant.
- Added scripts/semantic_search.py with --index-all, optional targeted indexing,
  and query-only search. It retrieves original PostgreSQL passages and checks
  passage/input hashes to reject stale results.
- Ingested PAY-1842 and PR #829 through the existing ingestion pipeline:
  two fixture artifacts and five evidence records produced nine indexed chunks.
  Live search returned PR #829 first and successfully hydrated canonical text.
- Repeated unchanged fixture upserts were verified not to duplicate points.
- Latest targeted verification: 85 ingestion/model unit tests passed. Ruff and
  mocked adapter/CLI checks passed. The complete test suite has not been rerun
  for all current changes.
- Diagnosed a Git Bash Conda activation certificate path issue. The temporary
  terminal workaround, from the project folder, is:
  `export SSL_CERT_FILE="$(pwd -W)/venv/Library/ssl/cert.pem"`.
- Recorded the primary delivery intent in AGENTS.md: complete a simple deployed
  end-to-end flow first, then expand scenarios and operational complexity.
- Recorded docs/DEPLOYMENT_PLAN.md. Build-time bundling of pinned BGE artifacts
  is agreed; application packaging and deployment remain pending.

### Resume here

- Next: use the existing LLM gateway to generate an answer from verified
  retrieved passages, with evidence references and explicit uncertainty.
- Then expose the working flow through FastAPI and Docker.
- Useful commands: `python -m scripts.semantic_search --index-all` and
  `python -m scripts.semantic_search --query "Which pull request fixes payment failures?" --limit 3`.
- Indexing is currently upsert-only. Obsolete-vector cleanup, embedding caches,
  workflow/retry orchestration, advanced retrieval, and broader evaluation
  remain pending. No new SQL chunk/cache/workflow schemas were added.
- Fixture data was loaded directly through the existing ingestion components;
  a reusable fixture-ingestion command has not been added.

## 2026-10-24: Embedding adapter and compatibility tooling

- Added Cohere document/query adapter, validated vector responses, sanitized
  errors, masked configuration, and a local tokenizer loader with content hash.
- Added an explicit compatibility command: no provider requests by default;
  `--live` requires the real key and verifies the advertised tokenizer/model.
- Declared dependencies in pyproject.toml and installed from the project manifest.
- Started PostgreSQL and Neo4j; both containers healthy.
- Validation: 184 tests passed, including 28 new embedding tests. Ruff and
  targeted Mypy passed. No Cohere API calls were made; provider access and a
  model-matched tokenizer remain unverified until the real key is configured.
- Updated the embedding design status and tradeoff record. Chunking, SQL indexing
  schemas, Qdrant, and the batch runner are still to be implemented.

## 2026-10-22: Canonical relationships and graph synchronization

- Added PostgreSQL relationship storage and atomic ingestion writes.
- Added Neo4j relationship persistence and one-hop neighbors.
- Added serialized, replayable PostgreSQL-to-Neo4j projection and optional
  post-commit ingestion integration, with explicit partial-failure reporting.
- Fixed repository-aware GitHub PR resolution; ambiguous Jira PR numbers remain
  unresolved, while explicit PR URLs resolve directly.
- Added bootstrap/replay commands and documented recovery in GRAPH_PERSISTENCE.md.
- Validation: 156 tests pass, including live PostgreSQL/Neo4j failure-recovery
  and concurrency cases. Prior baseline: 101 tests.

Next milestone: embeddings and vector indexing. Full replay has no deletion
propagation, outbox delivery, or background retry scheduler.
