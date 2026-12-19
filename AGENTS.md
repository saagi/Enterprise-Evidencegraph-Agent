
# Enterprise EvidenceGraph Agent — Codex Instructions

## Project
Production-oriented enterprise investigation agent using
Jira and GitHub evidence.

## Primary Delivery Intent

Build a simple, understandable, end-to-end system before expanding its
capabilities or hardening individual subsystems.

1. Prioritize a working horizontal implementation from source ingestion
   through persistence, retrieval, evidence-grounded answers, API access,
   and deployment. Start with one representative Jira/GitHub investigation
   scenario and the smallest useful scope.
2. Complete and demonstrate that deployed flow before adding advanced
   scenarios, extensive edge-case handling, performance optimizations,
   durable caches, retry frameworks, or recovery orchestration.
3. Keep the initial structure simple and modular: focused modules, clear
   responsibilities, and direct interfaces. Introduce additional layers,
   services, abstractions, or intermediate models only when a concrete
   requirement justifies them.
4. Prefer connecting existing components over building another isolated
   subsystem. Choose the next task by asking: what is the smallest change
   that moves the working end-to-end flow closer to deployment?
5. Preserve essential correctness, provenance, secret handling, and data
   integrity from the start. Use focused tests and smoke checks for the
   current flow; expand coverage as scenarios and complexity grow.
6. Keep design documentation proportional to the decision. Record material
   decisions and milestone changes without turning routine implementation
   details into separate design exercises.
7. Report progress through demonstrated end-to-end milestones, remaining
   gaps, and the next blocker. Avoid unsupported completion percentages.

This intent governs implementation order and complexity. The full V1 scope
remains the destination, not a prerequisite for the first working deployment.
Existing architectural constraints and explicit file-by-file approval
requirements still apply. Keep the complete initial flow easy to explain
and understand before extending it.

## Tech Stack
- Python 3.12
- Pydantic and SQLAlchemy
- PostgreSQL 16
- Neo4j 5 Community
- Provider-independent OpenAI and Gemini LLM gateways
- Local BGE-small embeddings and Qdrant semantic retrieval
- FastAPI and a dark Streamlit interface with temporary multi-turn chat
- LangGraph (planned)
- BM25, hybrid retrieval, and reranking (planned)
- Pytest, Ruff, Mypy
- Docker Compose

## Repository Conventions
- Application source code lives under app/
- Imports must use app.* paths
- Domain models: app/domain/
- Ingestion: app/ingestion/
- Model gateways: app/models/
- Persistence: app/storage/
- Tests: tests/unit/ and tests/integration/

## Architectural Decisions
- PostgreSQL is the authoritative data store.
- Neo4j stores a graph projection of canonical entities.
- Entity identity must remain consistent across stores.
- Use idempotent persistence operations.
- Do not assume atomic transactions across databases.
- V1 supports Jira and GitHub only.
- Slack and document connectors are deferred.
- V1 must include embeddings, vector retrieval,
  graph traversal, hybrid search, and LangGraph.

## Development Rules
- Read docs/PROJECT_CONTEXT.md before starting.
- Inspect existing interfaces before implementing new ones.
- Reuse existing models and repository conventions.
- Work one file or small logical change at a time.
- Explain design decisions and tradeoffs.
- Read the relevant record in docs/design/ before changing a subsystem.
- Document new design decisions and tradeoffs before implementation.
- When a decision changes, update its design record and dated change history
  as part of the same work; distinguish agreed, proposed, and implemented behavior.
- Ask for the user's preference before recommending design choices unless
  the user requests a recommendation or authorizes autonomous decisions.
- Add tests for new functionality.
- Run relevant tests after modifications.
- Do not refactor unrelated code.
- Do not modify existing schemas without approval.
- Do not invent missing APIs or domain fields.
- Never commit credentials or .env secrets.
- Update project context after completed milestones.

## Collaboration Style
- Explain the approach before major changes.
- Prefer small implementation increments with focused validation.
- Ask for approval before architectural changes.
- Report modified files and test results.
