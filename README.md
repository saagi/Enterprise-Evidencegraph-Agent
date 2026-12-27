# Enterprise AI Investigation Agent

**Ask engineering questions in natural language. Get answers backed by evidence across Jira and GitHub.**

[![Python](https://img.shields.io/badge/Python-3.12-blue)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791)](https://www.postgresql.org/)
[![Status](https://img.shields.io/badge/Status-Local%20demo%20working-orange)](#project-status)

[**Explore Interactive Architecture →**](https://saagi.github.io/Enterprise-Evidencegraph-Agent/visualizations/architecture.html)

## The problem

Engineering knowledge is scattered across tickets, pull requests, discussions and repositories. Answering a seemingly simple business question can require coordination across multiple teams.

> **Has the duplicate payment issue actually been resolved in production?**

A merged pull request, a completed development task and a successful production deployment represent different milestones.

The agent brings these records together, investigates the question and provides supporting evidence for its answer.

## Example investigation

**Question**

> Can we close the duplicate payment incident PAY-1901?

**Evidence-based assessment**

| Finding | Status |
|---|---|
| Payment API fix — PR #901 | ✅ Deployed to production |
| Payment worker fix — PR #902 | 🟡 Staging only |
| Regression testing — PR #903 | 🟠 Incomplete |

**Conclusion:** The incident should remain open until the worker rollout and regression validation are complete.

*Illustrative investigation using [synthetic Jira](tests/fixtures/jira/PAY-1901.json) and [GitHub records](tests/fixtures/github/).*

## Business value

- **Faster investigations** — Reduce manual searches across engineering systems.
- **Engineering visibility** — Understand what changed, what shipped and what remains unresolved.
- **Traceability** — Review the original evidence behind an answer.
- **Decision support** — Identify missing information before making operational decisions.

## System architecture

### Current local chat flow

1. **Intent classification** — FastAPI classifies each message using the configured LLM and recent conversation context.
2. The application routes the message to either a direct reply without retrieval or an investigation requiring evidence.
3. For investigations, the API combines Qdrant semantic matches with optional one-hop Neo4j links. PostgreSQL verifies the links and source passages.
4. With verified passages, a second model call drafts the answer. The API checks citation labels and Streamlit keeps supporting evidence collapsed until opened. With no passages, the API reports insufficient evidence without a second call.

### Target V1 architecture

The target architecture combines semantic search, keyword search, knowledge graphs and agentic orchestration to investigate engineering questions across enterprise systems.

### 01 — Offline pipeline | Knowledge preparation

Enterprise records are processed and indexed into complementary knowledge stores.

```mermaid
flowchart TB
    J["Jira"] --> I["Ingestion"]
    G["GitHub"] --> I
    I --> E["Extraction"]
    E --> P[("PostgreSQL")]
    P --> C["Chunking"]
    C --> B["BGE Embeddings"]
    B --> Q[("Qdrant")]
    C --> K[("BM25 Index")]
    P -->|Entities and relationships| N[("Neo4j")]

    classDef source fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef process fill:#e0e7ff,stroke:#6366f1,color:#312e81
    classDef store fill:#ccfbf1,stroke:#0d9488,color:#134e4a
    class J,G source
    class I,E,C,B process
    class P,Q,K,N store
```

### 02 — Online pipeline | Agentic investigation

#### A. Intent classification and hybrid retrieval

```mermaid
flowchart TB
    U(["User Message"]) --> A["FastAPI<br/>Context"]
    A --> IC["Intent Classification"]
    IC -->|Direct Reply| DR(["Chat Response"])
    IC -->|Investigation| L["LangGraph<br/>Orchestration"]
    L --> Q["Qdrant<br/>Semantic Search"]
    L --> K["BM25<br/>Keyword Search"]
    L --> N["Neo4j<br/>Graph Traversal"]
    Q --> F["Hybrid Retrieval"]
    K --> F
    N -->|Linked evidence| F

    classDef input fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef search fill:#ccfbf1,stroke:#0d9488,color:#134e4a
    classDef ai fill:#f3e8ff,stroke:#9333ea,color:#581c87
    classDef result fill:#dcfce7,stroke:#16a34a,color:#14532d
    class U,A input
    class Q,K,N search
    class L,F,IC ai
    class DR result
```

| Retrieval strategy | Purpose |
|---|---|
| Semantic search | Contextual relevance |
| Keyword search | Exact identifiers and technical terms |
| Graph traversal | Connected entities and relationships |
| Hybrid retrieval | Evidence fusion and deduplication |

#### B. Evidence verification and response generation

```mermaid
flowchart LR
    F["Merged Results"] --> V["PostgreSQL<br/>Verification"]
    V --> R["Reranking"]
    R -->|Evidence| L["LLM Generation"]
    L --> C["Citation Checks"]
    C --> U(["Chat Response"])
    R -->|No evidence| M["Evidence Gap"]
    M --> U

    classDef ai fill:#f3e8ff,stroke:#9333ea,color:#581c87
    classDef check fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef result fill:#dcfce7,stroke:#16a34a,color:#14532d
    class F,R,L ai
    class V,C,M check
    class U result
```

The agent verifies evidence against original records, prioritizes relevant passages and generates responses with traceable citations.

> **Architecture scope:** These diagrams represent the target V1 architecture. See [Project Status](#project-status) for implementation progress.

## Interactive architecture

Explore 14 interactive architecture diagrams covering system design, component-level drill-down, investigation workflows and deployment.

[**Launch Interactive Architecture Explorer →**](https://saagi.github.io/Enterprise-Evidencegraph-Agent/visualizations/architecture.html)

## Technology stack

| Layer | Technologies |
|---|---|
| Backend | Python 3.12, FastAPI, Pydantic |
| Data storage | PostgreSQL, SQLAlchemy |
| Knowledge graph | Neo4j |
| Semantic search | BGE-small, Qdrant |
| Generative AI | OpenAI, Gemini |
| Interface | Streamlit |
| Infrastructure | Docker Compose |

## Project status

**Working local demonstration**

- ✅ Jira and GitHub sample-data ingestion
- ✅ Structured entity, event and evidence extraction
- ✅ 17 deterministic relationships across the sample Jira tickets and PRs
- ✅ PostgreSQL persistence and semantic retrieval
- ✅ Evidence-grounded answers with citations
- ✅ LLM-based intent classification and request routing
- ✅ Graph-assisted FastAPI and Streamlit chat, including follow-ups
- ✅ [Graph-assisted CLI answers](#generate-a-graph-assisted-answer) with verified one-hop Neo4j links and source citations
- ✅ Interactive architecture explorer

**Local verification complete**

All [seven integration steps](docs/PROGRESS.md#evidence-graph-integration)
are complete. The local Streamlit checks with Gemini covered graph-assisted
answers, follow-ups and expandable citations. The [next milestone](docs/PROGRESS.md#next-milestone)
is to package the application and pinned BGE model for Docker Compose.

**Subsequent milestones**

- Containerized verification and cloud deployment
- Live Jira and GitHub integrations
- BM25 keyword search, broader graph investigation and reranking
- LangGraph-based investigation orchestration
- Retrieval and answer quality evaluation

The current demonstration uses synthetic data. Production deployment, authentication and broader answer-quality evaluation remain pending.

## Getting started

<details>
<summary><strong>Run the application locally</strong></summary>

### Prerequisites

- Python 3.12
- Docker with Docker Compose
- OpenAI or Gemini API credentials

### Install dependencies

```bash
python -m venv venv
source venv/Scripts/activate  # Windows Git Bash
# source venv/bin/activate   # macOS/Linux

python -m pip install -e ".[dev]"
```

### Configure environment

Copy `.env.example` to `.env` and configure your database and selected AI provider.

For Gemini:

```dotenv
LLM_PROVIDER=gemini
GEMINI_API_KEY=your-api-key
GEMINI_MODEL=your-supported-model
```

OpenAI is the default provider and uses `LLM_API_KEY` and `LLM_MODEL`.
Set `NEO4J_PASSWORD` in `.env` before starting Neo4j. The API uses this
setting to enable graph lookup in chat.

### Start storage

```bash
docker compose up -d postgres qdrant neo4j
```

For vector-only chat, leave `NEO4J_PASSWORD` empty, run
`docker compose up -d postgres qdrant` and skip graph sync and the
`--graph` examples below.

Once PostgreSQL is ready, initialize the database schema:

```bash
python - <<'PY'
import os
from dotenv import dotenv_values
from app.storage.postgres import PostgresDatabase
from app.storage.schema import Base

url = os.getenv("DATABASE_URL") or dotenv_values(".env").get("DATABASE_URL")
if not url:
    raise SystemExit("Set DATABASE_URL before initializing the schema")

database = PostgresDatabase(url)
try:
    Base.metadata.create_all(database.engine)
finally:
    database.dispose()
PY
```

### Prepare the evidence

```bash
python -m scripts.check_embedding_compatibility --live
python -m scripts.ingest_fixtures
python -m scripts.semantic_search --index-all
```

The loader creates 17 links from the existing samples without LLM calls.
Expect seven `REFERENCES`, seven `MENTIONS`, two `IMPLEMENTED_BY` and one
`DISCUSSED_IN`. For example, PR #906 discusses a rejected workaround for
REP-3102. Only merged PRs with an explicit fix or resolution qualify for
`IMPLEMENTED_BY`. See the [extraction rules](docs/GRAPH_PERSISTENCE.md#fixture-relationship-extraction).

Once Neo4j is healthy, run `python -m scripts.sync_graph` to make the links
available to chat and the CLI. Repeat after ingesting new relationships.
The [graph verification query](docs/GRAPH_PERSISTENCE.md#initialize-and-replay)
finds PRs #901, #902 and #903 from PAY-1901.

### Compare vector and graph retrieval

After indexing and replay, run both searches against the same data. Neither
command calls an LLM.

```bash
python -m scripts.semantic_search --query "Can we close the duplicate payment incident PAY-1901?"
python -m scripts.semantic_search --query "Can we close the duplicate payment incident PAY-1901?" --graph
```

Look for PR #903's intermittent CI timeout in the second result. On the
sample data, it appeared once in the combined five passages and was absent
from the vector-only five. Inspect `relationships` for the link and its source.
A `null` score means the passage came only from the graph.

`VECTOR_CANDIDATE_LIMIT` controls the Qdrant search size (default 15).
`FINAL_PASSAGE_LIMIT` controls how many distinct passages are returned
(default 5). Set either in the environment or `.env`. CLI `--limit` and
the API request's `limit` override the final count. With Neo4j configured,
the API looks up links using the standalone question after resolving
follow-ups. If no links are verified, it uses semantic matches alone.
If a graph read fails, the API returns HTTP 503.

### Generate a graph-assisted answer

After indexing and replay, add `--answer` to send the question, selected
passages and relationship context to your configured LLM provider.

```bash
python -m scripts.semantic_search --query "Can we close the duplicate payment incident PAY-1901?" --graph --answer
python -m scripts.semantic_search --query "Was REP-3102 fixed?" --graph --answer
```

Inspect `answer.citations` for the original text and `matches` for the
relationship details. In the [live Gemini checks](docs/PROGRESS.md#2026-12-27-step-5-verified-with-live-gemini-answers),
the first answer cited PR #903 for the CI timeout and identified the pending
worker rollout. The second cited PR #906 and explained why the rejected
workaround left REP-3102 unresolved.

### Launch the application

```bash
python -m uvicorn app.api:app --host 127.0.0.1 --port 8000
```

In a second activated terminal:

```bash
python -m streamlit run app/ui.py
```

- [Chat interface](http://127.0.0.1:8501)
- [API documentation](http://127.0.0.1:8000/docs)

See [Project Context](docs/PROJECT_CONTEXT.md) for additional configuration, troubleshooting and known limitations.

</details>

## License

[MIT License](LICENSE)
