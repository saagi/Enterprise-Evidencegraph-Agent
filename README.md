# Enterprise EvidenceGraph Agent

**Evidence-grounded engineering investigations across Jira and GitHub.**

[![Python](https://img.shields.io/badge/Python-3.12-blue)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791)](https://www.postgresql.org/)
[![Status](https://img.shields.io/badge/Status-Local%20demo%20working-orange)](#project-status)

## Project status

Last reviewed: 2026-12-20.

The local fixture-to-chat flow works: ingestion into PostgreSQL, BGE embeddings,
Qdrant retrieval, canonical passage verification, OpenAI/Gemini answer generation,
FastAPI, and a dark Streamlit interface with temporary multi-turn conversations.

The user verified the local browser flow. Docker application packaging and cloud
deployment are next. Broad evaluation, hybrid retrieval, graph investigation,
reranking, and LangGraph remain pending; the project is not production-ready.

The delivery priority is a simple deployed end-to-end demonstration before
additional subsystems or operational complexity. See [AGENTS.md](AGENTS.md).

## What it does

- Normalize supplied Jira tickets and repository-scoped GitHub PR records.
- Preserve canonical artifacts, entities, events, evidence, and relationships.
- Split source text into provenance-preserving passages and embed them locally.
- Retrieve vector matches, reload their original PostgreSQL passages, and check
  ownership, offsets, and content/input hashes before generation.
- Answer questions with separate source references and expandable evidence.
- Resolve follow-ups such as "When was it merged?" using bounded conversation
  context, then retrieve fresh evidence for the new answer.
- Ask for clarification when a follow-up is ambiguous.

The connectors currently normalize supplied records; they do not fetch live
Jira or GitHub data. Historical answers help resolve references but do not become
authoritative evidence. A merged PR is not proof of production deployment.

## Architecture

```mermaid
flowchart TD
    F[Synthetic Jira/GitHub fixtures] --> I[Canonical ingestion and processing]
    I --> PG[(PostgreSQL: source of truth)]
    PG --> C[Source-aware chunks]
    C --> B[Local pinned BGE-small]
    B --> Q[(Qdrant: derived vectors)]
    U[Streamlit chat] --> API[FastAPI /ask]
    API --> R[Resolve follow-up when context is present]
    R --> S[Semantic query]
    Q --> S
    S --> V[Verify original passages]
    PG --> V
    V --> A[Configured LLM answer with source references]
    A --> U
    PG -. Optional implemented replay .-> N[(Neo4j projection)]
    N -. Future integration .-> H[Hybrid retrieval and LangGraph]
    Q -. Future integration .-> H
```

PostgreSQL owns canonical data. Neo4j projection and one-hop traversal exist as
separate capabilities; the current answer endpoint uses PostgreSQL and Qdrant.
The fixture loader does not invoke relationship LLM extraction or graph replay.

## Technology stack

| Layer | Current technology |
| --- | --- |
| Language and validation | Python 3.12, Pydantic |
| Canonical storage | PostgreSQL 16, SQLAlchemy, psycopg |
| Graph projection | Neo4j 5 Community |
| Embeddings | Sentence Transformers, CPU BGE-small, normalized 384-dimensional vectors |
| Semantic retrieval | Qdrant |
| LLM integration | Provider-independent structured gateway; OpenAI and Gemini |
| API and interface | FastAPI, Uvicorn, Streamlit |
| Verification | pytest, Ruff, Mypy configuration |
| Local infrastructure | Docker Compose for PostgreSQL, Neo4j, and Qdrant |
| Planned | BM25/hybrid retrieval, reranking, LangGraph, application containers |

## Repository structure

```text
app/
  api.py                 # HTTP orchestration and application resources
  ui.py                  # Streamlit session chat and evidence display
  conversation.py        # Context budgeting and follow-up resolution
  answering.py           # Grounded answers and source references
  retrieval.py           # Shared search and canonical passage verification
  config.py
  domain/                # Models, interfaces, identity, extraction services
  ingestion/             # Connectors, processor, persistence, chunking
  models/                # LLM gateways, BGE, historical Cohere/tokenizer code
  storage/               # PostgreSQL, Neo4j, graph replay, Qdrant
scripts/
  ingest_fixtures.py
  semantic_search.py
  check_embedding_compatibility.py
  check_gemini_api.py
  init_relationship_storage.py
  sync_graph.py
tests/
  fixtures/              # Four Jira tickets and seven GitHub PRs
  unit/
  integration/
  storage/               # Additional mocked Neo4j connection tests
  diagnostics/
.streamlit/config.toml   # Dark palette and local interface binding
docs/                   # Context, progress, deployment, design records
docker-compose.yml
pyproject.toml
```

## Run the local demonstration

Commands below use Bash/Git Bash from the project root. Docker Desktop or
Docker Engine with Compose must be running.

### 1. Python environment and dependencies

Use Python 3.12. For a new standard virtual environment:

```bash
python -m venv venv
# Windows / Git Bash:
source venv/Scripts/activate
# macOS / Linux instead:
# source venv/bin/activate
python -m pip install -e ".[dev]"
```

This existing Windows workspace uses a Conda prefix named venv. After
initializing Conda in the shell, activate that environment with
`conda activate ./venv` instead of the standard-venv activation command.

Dependencies are declared in pyproject.toml. An editable install can regenerate
tracked .egg-info metadata.

### 2. Configure the environment

Copy .env.example to .env and configure your local values. PostgreSQL's local
Compose defaults use:

```dotenv
DATABASE_URL=postgresql+psycopg://evidencegraph:evidencegraph@127.0.0.1:5432/evidencegraph
```

Select the answer provider explicitly when using Gemini:

```dotenv
LLM_PROVIDER=gemini
GEMINI_API_KEY=your-private-key
GEMINI_MODEL=your-supported-structured-output-model
```

Replace the placeholders with your account's actual values. Local development
checks succeeded with gemini-3.5-flash-lite; availability and quota depend on
the provider and project. OpenAI remains the code default and uses LLM_API_KEY
and LLM_MODEL. Credentials stay on the server and must not be committed.

Relevant optional settings include QDRANT_URL, QDRANT_COLLECTION,
BGE_MODEL_REVISION, and CONVERSATION_CONTEXT_MAX_TOKENS. The latter defaults to
8,000 estimated tokens, measured as serialized conversation characters divided
by four and rounded upward.

The UI reads EVIDENCEGRAPH_API_URL from its process environment, defaulting to
http://127.0.0.1:8000. It does not automatically load that variable from .env.

### 3. Start storage and initialize the schema

```bash
docker compose up -d postgres qdrant
docker compose ps
```

After PostgreSQL is available, initialize a new local schema:

```bash
python - <<'PY'
import os
from dotenv import dotenv_values
from app.storage.postgres import PostgresDatabase
from app.storage.schema import Base

database_url = os.getenv("DATABASE_URL") or dotenv_values(".env").get("DATABASE_URL")
if not database_url:
    raise SystemExit("Set DATABASE_URL before initializing the schema")
database = PostgresDatabase(database_url)
try:
    Base.metadata.create_all(database.engine)
finally:
    database.dispose()
PY
```

This is a development bootstrap, not a migration framework. On an existing
database, `python -m scripts.init_relationship_storage` creates only the additive
relationships table. Neo4j is optional for the current answer flow; see
[graph setup and recovery](docs/GRAPH_PERSISTENCE.md).

### 4. Prepare BGE and load the fixtures

```bash
python -m scripts.check_embedding_compatibility --live
python -m scripts.ingest_fixtures
python -m scripts.semantic_search --index-all
```

The live readiness command loads the pinned BGE revision and may download
uncached artifacts. Without --live, it checks prerequisite imports only.

BGE uses revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`, CPU inference,
and at most 512 tokens per embedding input including prefixes and special tokens.
Runtime offline loading requires the artifacts to be cached and offline mode
to be configured. Bundling them in an image remains future work.

Fixture ingestion upserts the canonical records, committing each artifact
separately. Rerunning refreshes fixture IDs rather than duplicating them.
Indexing is explicit and upsert-only; it recomputes embeddings.

### 5. Start the API and interface

In the first activated terminal:

```bash
python -m uvicorn app.api:app --host 127.0.0.1 --port 8000
```

Wait for application startup. In a second activated terminal:

```bash
python -m streamlit run app/ui.py
```

Open **http://127.0.0.1:8501**. Interactive API documentation is at
**http://127.0.0.1:8000/docs**. GET /health reports process liveness.

Git Bash/Conda terminal settings used successfully in this workspace:

```bash
export SSL_CERT_FILE="$(pwd -W)/venv/Library/ssl/cert.pem"
export EVIDENCEGRAPH_API_URL="http://127.0.0.1:8000"
export NO_PROXY="localhost,127.0.0.1"
```

Use the certificate setting only when that environment and certificate path
exist. Run these commands in the terminal before starting the services;
pasting shell commands into .env does not execute them.

## Try the sample investigations

| Ticket | Example question | Scenario |
| --- | --- | --- |
| PAY-1842 | Which PR fixes PAY-1842? | Original retry fix; merge alone does not establish deployment |
| PAY-1901 | Which PRs address PAY-1901, and what remains incomplete? | API fix, worker fix, open tests, partial production rollout |
| ORD-2204 | What caused ORD-2204, and which PR restored service? | Initial hypothesis rejected; regression resolved by rollback |
| REP-3102 | Was REP-3102 resolved when PR #906 was closed? | Proposed workaround rejected and closed without merging |

Follow up with "When was it merged?" or "Was it deployed to production?"
Each answer keeps its own expandable evidence. New chat clears the temporary
conversation; refresh, connection loss, or restart can also clear it.

The fixture milestone processed **11 artifacts, 37 events, and 27 evidence
records**, then indexed **49 passages**. Retrieval checks across all scenarios
used limit 15. The API/UI default is 5, so broad multi-source questions may need
a larger retrieval limit through the CLI or API.

Search without an LLM, or request an answer explicitly:

```bash
python -m scripts.semantic_search --query "Which PR fixes PAY-1842?"
python -m scripts.semantic_search --query "What remains incomplete for PAY-1901?" --limit 15 --answer
```

## Verification and current limits

On 2026-12-20, 156 tests under tests/unit and five additional mocked storage
tests passed. Repository-wide Ruff reported 17 existing issues. Database-writing
integration tests and full Mypy checks were not rerun during this audit.

```bash
python -B -m pytest tests/unit tests/storage/test_neo4j.py -p no:cacheprovider -q
python -B -m ruff check --no-cache app scripts tests
```

Permanent tests cover existing domain, ingestion, provider, and graph
components. Recent API/UI/conversation/retrieval/loader validation also used
inline checks and live demonstrations; not all of that coverage is committed
as pytest files. Integration tests require configured databases and may write
records; use an isolated test environment.

Known limitations:

- Citation checks validate references, not semantic support for every claim.
  Evidence-sufficiency reporting and causal wording need further evaluation.
- Sent conversation context is bounded; the visible in-memory transcript is not
  automatically capped. Previous messages are not authoritative evidence.
- Canonical source cards contain passage references/text, not source-system
  hyperlinks. Duplicate text can still occupy retrieval slots.
- Vector and graph projections are upsert-only. Stale vector matches fail
  verification; there is no automatic cleanup, refill, or deletion propagation.
- No live fetching, scheduled ingestion, durable embedding cache, retry workflow,
  source-version ordering guard, authentication, or saved conversation store.
- Graph persistence exists, but graph retrieval, BM25/hybrid search, reranking,
  and LangGraph are not connected to the current answer path.

## Next milestone and documentation

Next: build the application image with pinned BGE artifacts, run API and
Streamlit through Compose, and verify the same investigation flow before cloud
publication or provisioning.

- [Project context and resume point](docs/PROJECT_CONTEXT.md)
- [Progress and historical verification](docs/PROGRESS.md)
- [Deployment plan](docs/DEPLOYMENT_PLAN.md)
- [Design index](docs/design/README.md)
- [Embedding decisions](docs/design/EMBEDDING_LAYER.md)
- [Answer, API, UI, and conversation design](docs/design/ANSWER_GENERATION.md)
- [Graph persistence](docs/GRAPH_PERSISTENCE.md)

Stop local services without deleting their stored data:

```bash
docker compose stop
```

## Data and license

Examples use synthetic engineering data. Keep real customer data, internal
artifacts, API keys, and credentials out of fixtures and Git.

This project uses the [MIT License](LICENSE).
