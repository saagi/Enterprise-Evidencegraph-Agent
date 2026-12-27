# Enterprise EvidenceGraph Agent — Project Context

Last reviewed: 2026-12-27

## Primary Delivery Intent

Build a simple, understandable, deployed Jira/GitHub investigation flow
before expanding scenarios or hardening individual subsystems.

The user completed [Step 7](PROGRESS.md#2026-12-27-step-7-completed-in-streamlit)
with live Gemini in Streamlit. All seven local integration steps are complete.
[Docker application packaging](PROGRESS.md#next-milestone) is next.

Follow [AGENTS.md](../AGENTS.md), including the user's file-by-file approval
workflow unless explicitly waived for the active task. Keep implementation
modular and reuse existing components.

## Current Working Flow

**Evidence preparation** — The loader ingests synthetic Jira and GitHub
records into PostgreSQL. Separate commands build the Qdrant vector index
and replay the Neo4j graph projection.

**Chat** — Streamlit sends each message and bounded context to FastAPI.
The [classifier](design/ANSWER_GENERATION.md#intent-classification-and-routing)
resolves follow-ups and routes only investigations to retrieval. Other
messages receive a short reply without searching the stores.

The fixture loader stores 17 directed links in PostgreSQL. These include
seven Jira references, seven PR mentions, two implementations and one
discussion. The [standalone question lookup](GRAPH_PERSISTENCE.md#question-lookup)
resolves Jira keys and scoped PRs and verifies one-hop links against PostgreSQL.
The [CLI comparison](../README.md#compare-vector-and-graph-retrieval) uses
`--graph` to include passages from those links in the final selection.
Add `--answer` to generate a cited answer with directed relationship context.
With `NEO4J_PASSWORD` set, investigations use the same lookup. Without
credentials or verified links, investigations use semantic matches alone.
Failed graph reads return HTTP 503. BM25 and LangGraph remain pending.

The user verified the local API, dark interface, multi-turn follow-ups, and
expanded sample-data investigations. These demonstrations do not establish
production readiness or broad retrieval/answer quality.

## Implemented Components

| Component | Responsibility and current boundary |
| --- | --- |
| app/domain/ | Typed canonical models, identifier recognition, entity resolution, deterministic events/evidence, and optional validated LLM relationship extraction |
| app/ingestion/connectors.py | Normalize supplied Jira/GitHub records; live source fetching is not implemented |
| app/ingestion/processor.py and orchestrator.py | Build the primary entity, extract deterministic links from PR bodies to stored Jira tickets and PRs, and invoke persistence |
| app/ingestion/persistence.py | Atomically upsert one artifact and its extracted records in PostgreSQL; optionally replay graph projection after commit |
| app/storage/schema.py and repositories.py | Canonical artifacts, entities, events, evidence, and relationships; PostgreSQL remains authoritative |
| app/storage/neo4j*.py and graph_projection.py | Canonical-ID projection, constraints, one-hop neighbors, and explicit full replay/recovery |
| app/ingestion/chunking.py | Source-aware passages with original character offsets, Source/Title/Section prefixes, and section-local overlap |
| app/models/bge_embeddings.py | Local CPU BGE-small document/query embeddings with explicit model revision and input/vector validation |
| app/storage/qdrant.py | Collection compatibility checks and deterministic vector upserts containing canonical references and hashes |
| app/retrieval.py | Deterministic question lookup, linked source recovery, vector verification, deduplication and bounded passage selection |
| app/models/gateway.py, factory.py, openai_gateway.py, gemini_gateway.py | Provider-independent structured generation with explicit OpenAI/Gemini selection and connection cleanup |
| app/answering.py | Group verified links by source, type and target, send associated passage labels to the model and resolve citations to source text |
| app/conversation.py | Bounded context, six validated intents and standalone investigation questions |
| app/api.py | Classify each accepted message, gate retrieval and return cited answers or conversational replies |
| app/ui.py | Temporary transcript, filtered investigation context, New chat and one collapsed evidence control per cited answer |

Historical Cohere/tokenizer adapters remain in app/models/. They are not the
active embedding path.

## Embedding and Retrieval Contract

- Model: BAAI/bge-small-en-v1.5.
- Pinned revision: 5c38ec7c405ec4b44b94cc5a9bb96e735b38267a.
- CPU inference, normalized 384-dimensional vectors, cosine similarity.
- Maximum 512 tokens including prefixes and model-added special tokens;
  target overlap is 64 tokens within a source section.
- Query instruction is added to queries only.
- Qdrant collection defaults to evidencegraph_bge_small_v1.
- `VECTOR_CANDIDATE_LIMIT` defaults to 15. Search requests at least the
  requested final count. `FINAL_PASSAGE_LIMIT` defaults to 5. Streamlit
  inherits the API default. CLI and API callers can override the final count.
- Combined retrieval keeps the top semantic passage and offers one slot to
  each distinct linked artifact before filling remaining slots in rank order.
  Identical text is deduplicated within the same artifact. A graph-only
  passage has a null score and retains directed link provenance.
- Vector payloads contain canonical IDs, source locations, and hashes.
  Passage bodies are reloaded from PostgreSQL.
- Repeated unchanged upserts reuse point IDs, but embedding inference is
  repeated; embedding-result caching is not implemented.
- A hash mismatch against the stored passage fails the whole retrieval
  request. There is no automatic cleanup or refill. An obsolete evidence
  row retained after a source edit can still match its vector because
  retrieval checks that row's content against the indexed hashes.
- Model construction may download uncached artifacts. Offline operation
  requires cached artifacts and offline configuration.
- Bundling pinned model/tokenizer artifacts in the Docker image is agreed
  but not implemented.

## Answers, API, and Conversation

- OpenAI remains the default provider. Gemini is an explicit configuration
  choice through LLM_PROVIDER.
- OpenAI uses LLM_API_KEY and LLM_MODEL. Gemini uses GEMINI_API_KEY and
  GEMINI_MODEL. Live development checks used gemini-3.5-flash-lite.
- POST /ask accepts a nonblank question up to 5,000 characters, limit 1–20
  with default 5, and optional conversation context.
- BGE loads once per API process. Retrieval is serialized around the shared
  model. GET /health reports process liveness, not dependency readiness.
- Each accepted message uses one structured model call to classify intent
  and resolve references. Only `INVESTIGATION` triggers retrieval. A second
  call generates an answer when verified passages are available.
- Other intents cover greetings, acknowledgements, capabilities, requests
  for clarification and unrelated questions. Invalid classifier output
  stops processing before retrieval. A valid classification can still be
  wrong, and the application has no per-user authorization checks.
- CONVERSATION_CONTEXT_MAX_TOKENS defaults to 8,000 estimated tokens.
  Estimation is ceil(serialized JSON characters / 4), not exact tokenization.
- Streamlit builds context from exchanges with citations or an insufficient
  evidence flag. This retains clarifications and excludes casual replies and
  redirects. The first eligible question anchors the newest complete turns
  that fit the budget. The API validates the received context size.
- The budget excludes system instructions, fresh passages, and model output.
  It bounds sent context, not the full visible transcript in Streamlit memory.
- Streamlit keeps one temporary conversation per browser session.
  New chat clears it; there is no durable conversation store or saved-session UI.
- Citation labels are local to each answer. Returned citations include source,
  title, canonical IDs, path, offsets, and verified passage text.
- Graph-assisted prompts include each directed link once. Full relationship
  provenance stays in retrieval results. The citation schema is unchanged.
- Generated investigation answers must cite valid labels when claiming
  sufficient evidence. Label checks cannot prove that every claim is supported.
- Streamlit groups citations by artifact under **View supporting evidence (N)**.
  It hides the control when there are no citations. Only partially supported
  answers with citations display the evidence warning.

## Fixture Loading and Commands

The sample set contains four Jira tickets and seven PRs:

- PAY-1842 / PR #829: original payment retry example.
- PAY-1901 / PRs #901–903: multiple repositories, partial rollout, open tests.
- ORD-2204 / PRs #904–905: regression and production rollback.
- REP-3102 / PR #906: rejected workaround closed without merging.

The fixture milestone processed 11 artifacts, 37 events, and 27 evidence
records, then indexed 49 passages. Repeat ingestion left row counts unchanged.
The initial scenario checks used a limit of 15. At the UI limit of five,
the [PAY-1901 baseline](PROGRESS.md#pay-1901-retrieval-baseline) returned
only three distinct texts and missed PR #903's CI timeout explanation.

After configuring the environment and initializing the canonical schema:

```bash
docker compose up -d postgres qdrant neo4j
python -m scripts.ingest_fixtures
python -m scripts.sync_graph
python -m scripts.semantic_search --index-all
python -m uvicorn app.api:app --host 127.0.0.1 --port 8000
```

In a second activated terminal:

```bash
python -m streamlit run app/ui.py
```

Open http://127.0.0.1:8501. API documentation is at
http://127.0.0.1:8000/docs.

The loader commits Jira tickets before PRs, one artifact at a time.
It applies [four deterministic rules](GRAPH_PERSISTENCE.md#fixture-relationship-extraction)
without LLM calls and retries PRs with unresolved PR URLs once after loading
all fixtures. Outside this loader, reingest a PR if its target arrives later.
Set `NEO4J_PASSWORD` before starting the [project Neo4j service](GRAPH_PERSISTENCE.md#start-the-project-graph-service).
Wait for it to become healthy before running `python -m scripts.sync_graph`.
Replay copies stored links and remains separate from ingestion and chat.

Git Bash/Conda terminal workarounds used successfully in this workspace:

```bash
export SSL_CERT_FILE="$(pwd -W)/venv/Library/ssl/cert.pem"
export EVIDENCEGRAPH_API_URL="http://127.0.0.1:8000"
export NO_PROXY="localhost,127.0.0.1"
```

Run shell commands in the terminal, not inside .env. EVIDENCEGRAPH_API_URL
is read from the UI process environment.

## Verification Status

On 2026-12-27, the user reported that all eight [manual browser scenarios](PROGRESS.md#2026-12-27-step-7-completed-in-streamlit)
passed. The session covered conversational routing, follow-ups, expandable
sources, the four fixture investigations and an unknown ticket. FastAPI
and Streamlit ran on the host. The packaged application still needs testing.

On 2026-12-27, the [intent routing and chat checks](PROGRESS.md#2026-12-27-intent-routing-and-chat-evidence)
included 219 passing tests and a separate Streamlit AppTest run using live
local stores and simulated model responses.

On 2026-12-27, [Step 6](PROGRESS.md#2026-12-27-step-6-connected-graph-retrieval-to-chat)
passed 213 tests. A separate HTTP check exercised the Streamlit request helper
with live local stores, BGE and simulated LLM responses.

On 2026-12-27, standalone questions about all 11 sample entities recovered
all 17 directed links from both endpoints. Combined retrieval surfaced
PR #903's CI timeout once within five results. The same vector-only search
missed it. [Live Gemini verification](PROGRESS.md#2026-12-27-step-5-verified-with-live-gemini-answers)
confirmed the PR #903 and PR #906 citations. All 211 tests passed.
Ruff and Mypy passed on `app/answering.py`. Earlier retrieval checks
reported six existing Mypy errors in the PostgreSQL and Qdrant storage modules.

The [2026-12-26 audit](PROGRESS.md#verification-on-2026-12-26) verified all
49 indexed passages against PostgreSQL. FastAPI used live retrieval and a
mocked LLM. Earlier live provider and browser demonstrations remain recorded
in the progress log. Automated browser coverage remains pending.

On 2026-12-26, after [deterministic relationship extraction](PROGRESS.md#deterministic-pr-references)
was extended, all 208 tests passed, including live PostgreSQL and Neo4j cases.
Two fixture loads and replays produced the same 17 links. Repository-wide
Ruff reported 13 issues. Targeted Mypy with `--explicit-package-bases`
reported 19 errors in existing test helpers and persistence code.

## Remaining Work and Limits

1. [Package the application](DEPLOYMENT_PLAN.md#implementation-sequence) with
   the API, Streamlit, scripts, fixtures and pinned BGE model and tokenizer.
2. Verify offline model loading and repeat the [browser checks](PROGRESS.md#acceptance-criteria)
   through Compose with PostgreSQL, Neo4j and Qdrant using container service
   addresses and runtime secrets.
3. Proceed to ECR/cloud deployment only after the required explicit approval.
   EC2 hosting, region, sizing, and API access controls remain open decisions.
4. Add focused permanent regression coverage and broader groundedness/retrieval
   evaluation, including evidence-sufficiency reporting.
5. Later add BM25 keyword search, broader graph investigation, reranking, LangGraph,
   live connectors, and operational hardening.

Known limits include overlapping passages with different text,
upsert-only vector/graph projections, no deletion propagation, no durable
embedding cache or retry workflow, no source-version ordering guard, and no
application authentication. Graph replay is a materialized full snapshot.

The full V1 scope remains the destination; it is not a prerequisite for the
first deployed demonstration.

## Documentation Map

- [Project overview and setup](../README.md)
- [Milestones and verification history](PROGRESS.md)
- [Graph persistence and recovery](GRAPH_PERSISTENCE.md)
- [Embedding decisions](design/EMBEDDING_LAYER.md)
- [Answer, API, interface, and conversation decisions](design/ANSWER_GENERATION.md)
- [Deployment plan](DEPLOYMENT_PLAN.md)
- [Design maintenance rules](design/README.md)
