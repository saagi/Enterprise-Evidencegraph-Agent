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

## Interactive architecture

Explore the system through **14 interactive architecture diagrams**, from a high-level business overview to individual technical components.

```mermaid
flowchart LR
    A["Jira & GitHub"] --> B["Data Ingestion"]
    B --> C[("Knowledge Store")]
    C --> D["Evidence Retrieval"]
    D --> E["AI Answer Generation"]
    E --> F["Answer with Sources"]
    U["User Question"] --> D
```

The architecture explorer includes:

- System overview and component drill-down.
- Data ingestion, storage and retrieval flows.
- Investigation and answer generation workflows.
- Current deployment and future architecture.
- Dark and light themes.

**[Explore the architecture](https://saagi.github.io/Enterprise-Evidencegraph-Agent/visualizations/architecture.html)**

After cloning the repository, open `docs/visualizations/architecture.html` directly in your browser. No application setup or API credentials are required for the visualization.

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
- ✅ PostgreSQL persistence and semantic retrieval
- ✅ Evidence-grounded answers with citations
- ✅ Multi-turn conversational interface
- ✅ Independent Neo4j graph projection
- ✅ Interactive architecture explorer

**Upcoming milestones**

- Application containerization and cloud deployment
- Live Jira and GitHub integrations
- Hybrid search, graph investigation and reranking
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

### Start storage

```bash
docker compose up -d postgres qdrant
```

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

## Documentation

| Resource | Description |
|---|---|
| [Architecture Explorer](https://saagi.github.io/Enterprise-Evidencegraph-Agent/visualizations/architecture.html) | Interactive system architecture |
| [Project Context](docs/PROJECT_CONTEXT.md) | Implementation and technical overview |
| [Design Decisions](docs/design/README.md) | Architectural decisions and tradeoffs |
| [Development Progress](docs/PROGRESS.md) | Milestones and validation history |
| [Deployment Plan](docs/DEPLOYMENT_PLAN.md) | Containerization and cloud strategy |

## License

[MIT License](LICENSE)
