# Progress

The newest entry is the current resume point. Earlier entries preserve the
implementation status and verification results observed on their dates.

## 2026-12-27 Step 7 completed in Streamlit

The user confirmed that all eight manual browser scenarios passed with
Gemini on the local fixture stack. This completes the [seven integration
steps](#evidence-graph-integration).

- Greetings and unrelated requests received brief replies without sources.
- The PAY-1901 investigation covered both the worker rollout and the CI
  timeout in [PR #903](../tests/fixtures/github/PR-903.json). The user
  checked the expandable evidence and follow-ups after an acknowledgement.
- The remaining scenarios covered the rejected REP-3102 workaround,
  merge versus deployment for PAY-1842, the ORD-2204 rollback and an
  unknown ticket (PAY-999999).

This result comes from the user's browser session. The [219 automated
tests and separate Streamlit AppTest check](#2026-12-27-intent-routing-and-chat-evidence)
are recorded independently below.

## Next milestone

### Resume here

Follow the [Docker packaging sequence](DEPLOYMENT_PLAN.md#implementation-sequence)
starting at item 3. Build the application image with the scripts, fixtures,
Streamlit configuration and pinned BGE model and tokenizer. Verify offline
model loading, then run FastAPI and Streamlit with the three stores in
Compose and repeat the [browser checks](#acceptance-criteria).

## 2026-12-27 Intent routing and chat evidence

The [classifier](../app/conversation.py) now handles new questions and
follow-ups in one call. [FastAPI](../app/api.py) retrieves evidence only
for investigations. A greeting such as “Hi” previously surfaced unrelated
tickets. A message classified as a greeting now gets a conversational reply
without retrieval, citations or a warning.

[Streamlit](../app/ui.py) keeps casual exchanges visible while excluding
them from follow-up context. Cited answers have one collapsed control
counting distinct sources. The [answer prompt](../app/answering.py) asks
for concise conclusions that retain material blockers and uncertainty.

**Verification** — All 219 tests passed after the obsolete resolver was
removed. The [routing tests](../tests/integration/test_graph_projection_integration.py)
cover five non-investigation intents and a classification failure. Ruff
passed on the changed Python files. Targeted Mypy checks still report
19 existing errors across storage, persistence and older test code.

A separate Streamlit AppTest check sent “Hi”, a PAY-1901 question,
“Thanks” and a follow-up through FastAPI using BGE, Qdrant, Neo4j and
PostgreSQL. Both investigations included PR #903. The social turns skipped
retrieval. Simulated model responses exercised the routing and display
logic. The [Step 7 browser session](#2026-12-27-step-7-completed-in-streamlit)
covered live classification and answer quality.

## 2026-12-27: Step 6 connected graph retrieval to chat

[`POST /ask`](../app/api.py) uses the standalone question for both one-hop
lookup and semantic search. Set `NEO4J_PASSWORD` and replay the graph before
starting the API. Streamlit already sends questions and context to this
endpoint and displays the returned citations.

All 213 tests passed. The [API regression cases](../tests/integration/test_graph_projection_integration.py)
use real PostgreSQL and Neo4j with simulated vector search, embeddings and
generation. Both direct questions and follow-ups recovered a linked PR
when the vector search returned no results.

A separate local HTTP check used Streamlit's request helper, FastAPI, BGE,
Qdrant, PostgreSQL and Neo4j. A simulated model cited all five passages so
their text and offsets could be checked against the fixtures. PAY-1901
included PRs #902 and #903 with the CI timeout once. REP-3102 included
PR #906 and a PAY-1842 follow-up included PR #829. Missing links preserved
semantic search. A simulated graph outage returned a sanitized 503.
The subsequent Step 7 check covered live answers and browser rendering.

## 2026-12-27: Step 5 verified with live Gemini answers

The [answer generator](../app/answering.py) now sends each directed relationship
once with its associated passage labels. Citations still point to source text.
Vector-only requests omit relationship context.

Two synthetic investigations ran through local BGE, Qdrant, Neo4j, PostgreSQL
and the configured Gemini model. Each used five passages. All returned
citations matched the fixture text, source IDs and character offsets.

| Question | Live result | Evidence |
| --- | --- | --- |
| Can we close the duplicate payment incident PAY-1901? | No. The worker rollout and regression validation were still pending. | Three links. Gemini cited PR #902 for the rollout and [PR #903](../tests/fixtures/github/PR-903.json) for the intermittent CI timeout. The timeout passage appeared once in the input. |
| Was REP-3102 fixed? | No. The rejected workaround never merged. The replacement remained a proposal. | Two links. Gemini cited [PR #906](../tests/fixtures/github/PR-906.json) and [REP-3102](../tests/fixtures/jira/REP-3102.json). |

All 211 tests passed. The [integration test](../tests/integration/test_graph_projection_integration.py)
uses a simulated model response to check the prompt and citation mapping.
The two live Gemini checks ran separately. Neither exercised FastAPI or Streamlit.

## Evidence graph integration

- [x] Step 1. Resolve explicit Jira keys and repository-scoped PRs.
- [x] Step 2. Verify directed one-hop Neo4j relationships against PostgreSQL.
- [x] Step 3. Recover supporting passages from linked records.
- [x] Step 4. Combine graph and vector results, verify sources and remove duplicate text.
- [x] Step 5. Supply verified links and passages to the model and check live citations.
- [x] Step 6. Connect combined retrieval to FastAPI and Streamlit, including follow-ups.
- [x] Step 7. Verify the full investigation in the browser with live Gemini.

### Acceptance criteria

Repeat these checks after packaging with a fresh chat and a synchronized graph.

- Send “Hi” and an unrelated question. Expect a greeting and a polite
  redirect, each without a source panel or evidence warning.
- Ask “Can we close the duplicate payment incident PAY-1901?” At the
  five-passage limit, check for the pending worker rollout and the CI
  timeout. Expand **View supporting evidence** and compare the timeout
  passage with [PR #903](../tests/fixtures/github/PR-903.json).
- Send “Thanks”, then “Why is regression testing blocked?” Confirm the
  follow-up still refers to PAY-1901. Use **New chat** to clear the session.
- Check REP-3102's rejected workaround, the PAY-1842 deployment follow-up,
  the ORD-2204 rollback and an unknown ticket such as PAY-999999.
- Separately check that a [missing link](design/ANSWER_GENERATION.md#pay-1901-acceptance-scenario)
  leaves only verified semantic evidence available.

## 2026-12-27: Linked evidence and combined retrieval verified

The [CLI comparison](../README.md#compare-vector-and-graph-retrieval) used
local BGE, Qdrant, PostgreSQL and Neo4j. With 15 vector candidates and a
five-passage limit, PAY-1901's CI blocker appeared once at position three
with graph traversal and was absent from the vector-only five. The graph
also recovered it when only five vector candidates were requested.

The same run verified source offsets, directed provenance, the merged fix,
rollback, rejected workaround and fallback for an unscoped PR. The
[integration scenario](../tests/integration/test_graph_projection_integration.py)
checks duplicate and missing vectors, explicit limits and stale link evidence.
All 211 tests passed. No LLM or browser was involved in this comparison.
The subsequent [live answer checks](#2026-12-27-step-5-verified-with-live-gemini-answers)
covered generation and citation mapping.

## 2026-12-27: Standalone question lookup verified

[Question lookup](GRAPH_PERSISTENCE.md#question-lookup) resolved all four
sample Jira tickets and seven PR URLs. Traversing from both endpoints
recovered all 17 directed relationships with their original provenance.
The PAY-1901 closure question returned PRs #901, #902 and #903.
Unscoped PR numbers and unknown IDs returned no graph matches.

The [live regression case](../tests/integration/test_graph_projection_integration.py)
also verified that stale or deleted canonical links are excluded. All 210
tests passed. The answer endpoint still uses semantic retrieval. See the
[next milestone](#next-milestone).

## 2026-12-26: Graph-grounded answers required before deployment

**Status: Fixture links verified in PostgreSQL and Neo4j. Chat still uses semantic search.**

Neo4j relationship persistence, graph synchronization, and one-hop traversal
are implemented independently. The current answer pipeline relies exclusively
on semantic retrieval and PostgreSQL-verified passages.

Graph-grounded answer generation is now a prerequisite for the initial
deployment.

### Deterministic PR references

The [fixture loader](../scripts/ingest_fixtures.py) processed 11 artifacts,
37 events, 27 evidence records and 17 distinct relationships on each of
two runs. After each replay, PostgreSQL and Neo4j agreed on all 17 IDs,
types, directions and provenance. The character offsets matched the original
PR body text. One-hop results matched all 11 fixture entities.

The [deterministic rules](GRAPH_PERSISTENCE.md#fixture-relationship-extraction)
preserve seven PR-to-Jira references and add seven PR-to-PR URL mentions.
PAY-1842 and ORD-2204 have `IMPLEMENTED_BY` links to merged PRs #829 and #905.
REP-3102 has a `DISCUSSED_IN` link to rejected PR #906. No fixture edits
or LLM calls were needed.

| Jira ticket | Incoming PR references verified through Neo4j |
| --- | --- |
| PAY-1842 | #829 |
| PAY-1901 | #901, #902, #903 |
| ORD-2204 | #904, #905 |
| REP-3102 | #906 |

The [PAY-1901 scenario](../tests/unit/ingestion/test_orchestrator.py) covers
late ticket arrival, repeated URLs, self-links and cross-repository targets.
The [PostgreSQL scenarios](../tests/integration/test_ingestion_pipeline.py)
cover exact key boundaries, merged fixes, a rejected workaround, source
offsets and mutually linked PRs on a fresh and repeated load. The full
suite passed 208 tests, including live graph integration.

### PAY-1901 retrieval baseline

On 2026-12-26, the README question “Can we close the duplicate payment
incident PAY-1901?” returned five passages at the Streamlit limit. They
contained three distinct texts from PR #901 and PAY-1901. Jira mentioned
the open regression tests, but the results omitted PR #903's explanation
of the CI timeout. The two copies of that passage ranked 13th and 15th
when the search covered all 49 points.

To check the current deduplicated vector results against the indexed fixtures, run

```bash
python -m scripts.semantic_search --query "Can we close the duplicate payment incident PAY-1901?" --limit 5
```

The original ranking above predates deduplication. The CLI now combines
identical text from the same artifact, even for a larger `--limit`.

### Verification on 2026-12-26

These baseline checks preceded deterministic relationship extraction.

- Two in-memory fixture passes each produced 11 artifacts, 37 events,
  27 evidence records and zero relationships. The second pass resolved
  additional references to existing entities.
- The local PostgreSQL database held 12 artifacts, 12 entities and zero
  relationships. All 49 Qdrant passages passed PostgreSQL verification
  and came from the 11 fixtures. The extra artifact contributed no matches.
- The pinned BGE model loaded offline. FastAPI checks used live PostgreSQL
  and Qdrant with a mocked LLM for citations, follow-ups and clarification.
  Live Neo4j, provider generation, Streamlit and database-writing integration
  tests were outside this run.
- All 161 unit and mocked storage tests passed. Ruff reported 17 issues.
  Mypy stopped on a duplicate module name by default. With
  `--explicit-package-bases`, it checked 67 files under `app/`, `scripts/`
  and `tests/` and reported 205 errors across 28 files.

## 2026-12-20: Multi-turn chat, expanded fixtures, and documentation audit

- The user verified the local multi-turn Streamlit chat and expanded sample-data
  investigations. The working path is fixture ingestion → PostgreSQL → BGE/Qdrant
  retrieval → canonical passage verification → configured LLM → FastAPI/Streamlit.
- Added app/conversation.py for context models, estimated-token budgeting,
  oldest-complete-exchange trimming, and standalone-question resolution or
  clarification through the existing LLMGateway.
- CONVERSATION_CONTEXT_MAX_TOKENS defaults to 8,000 estimated tokens, using
  serialized JSON characters divided by four and rounded upward. The budget
  includes the question, investigation anchor, retained exchanges, and source IDs;
  it excludes system instructions, fresh evidence, and generated output.
- POST /ask accepts optional context and validates its budget before model calls.
  Contextual questions resolve references before retrieving fresh evidence.
  Clarification returns without retrieval; requests without history skip the
  resolver. Citation labels and source mappings remain local to each answer.
- Streamlit now renders a conversation with per-answer evidence and New chat.
  Only successful responses become completed turns. The sent context is bounded;
  the complete visible transcript remains temporary session memory and is not
  automatically capped or persisted to a database.
- Added nine synthetic JSON fixtures, bringing the sample set to four Jira
  tickets and seven PRs. New cases cover PAY-1901's multi-repository partial
  rollout, ORD-2204's regression/rollback, and REP-3102's closed-unmerged proposal.
- Added scripts/ingest_fixtures.py to reuse existing normalization, processing,
  and PostgreSQL upserts. It validates all fixtures before database writes,
  commits each artifact separately, and reports partial progress on failure.
  Semantic relationship extraction and graph projection are not enabled by it.
- The fixture-loading milestone processed 11 artifacts, 37 events, and 27
  evidence records. Repeat ingestion left row counts unchanged. Explicit indexing
  stored 49 Qdrant passages. All three scenario retrieval checks passed using
  limit 15; the UI retains the default limit of 5. The user then confirmed chat
  appeared to work with the new data.
- Reviewed first-party source, tests, configuration, and all nine Markdown files
  with component audits. Reconciled implemented, verified, historical, and deferred
  behavior without changing application code as part of the documentation batch.
- Fresh audit verification: 156 tests/unit cases and five additional mocked
  storage tests passed. Repository-wide Ruff reported 17 existing issues in
  unchanged source/test files. Database-writing integration tests and full Mypy
  checks were not rerun during the audit.
- Recent API/UI/conversation/retrieval/loader checks included inline/mock checks
  and live demonstrations. Dedicated permanent regression files for all these
  newer components are still missing; fixture examples are not broad evaluation.

### Plan as of 2026-12-20

- Next: Docker packaging for the API and separate Streamlit process, with pinned
  BGE weights/tokenizer bundled at image build. Verify the same browser flow
  through Compose before ECR publication or cloud provisioning.
- Include scripts, fixtures, and Streamlit configuration in packaging. Container
  addresses/listeners, persistent volumes, runtime secrets, and restricted access
  still require implementation and verification. EC2, region, and sizing remain
  open deployment decisions.
- Current startup and sample commands are in [README.md](../README.md).
  See [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md) for the current component map and
  [DEPLOYMENT_PLAN.md](DEPLOYMENT_PLAN.md) for the remaining release sequence.
- Existing limitations remain: semantic claim verification and evidence-sufficiency
  quality, duplicate top-k passages, stale-vector cleanup, no authentication,
  graph/agent integration, hybrid retrieval, and operational hardening.

## 2026-12-19: Live FastAPI and dark Streamlit interface

- User verified the local browser flow: Streamlit question → FastAPI →
  BGE/Qdrant retrieval → verified PostgreSQL passages → Gemini answer
  with expandable evidence.
- Added app/retrieval.py and updated the CLI to share passage retrieval,
  ownership checks, offsets, and hash verification with the API.
- Added app/api.py with POST /ask and GET /health. BGE loads once per
  application process; resources are closed on shutdown.
  /health reports process liveness, not dependency readiness.
- Citations now include the original verified passage text for evidence display.
- Added app/ui.py with a question form, readable answers, loading/error states,
  and an incomplete-evidence notice. Sources are grouped by artifact;
  identical passages are displayed once with their individual reference labels.
- Added .streamlit/config.toml with the agreed dark palette and local binding.
- FastAPI, Uvicorn, and Streamlit are declared in pyproject.toml and installed.
  Import checks and pip check passed.
- Validation: Ruff, 52 model tests, mocked API/CLI checks, and Streamlit
  AppTest checks passed. Coverage included request validation, source text,
  grouping, empty evidence, error handling, and resource cleanup.
  The full test suite was not rerun.
- The user confirmed the UI worked after applying the terminal settings below.
  The specific cause of the earlier connection error was not isolated.

### Local startup and next step

- Start Docker Desktop, then run:
  `docker compose up -d postgres qdrant`.
- In each activated Git Bash terminal, from the project folder, apply:
  `export SSL_CERT_FILE="$(pwd -W)/venv/Library/ssl/cert.pem"`.
- In the Streamlit terminal, also apply:
  `export EVIDENCEGRAPH_API_URL="http://127.0.0.1:8000"` and
  `export NO_PROXY="localhost,127.0.0.1"`.
- Start FastAPI:
  `python -m uvicorn app.api:app --host 127.0.0.1 --port 8000`.
- Start Streamlit in a second terminal:
  `python -m streamlit run app/ui.py`.
- Open http://127.0.0.1:8501. Neo4j is not used by this answer endpoint yet.
- Next: Docker packaging with pinned BGE artifacts bundled during image build,
  then verify the same flow through Compose before cloud deployment.
- Grounding quality, evidence-sufficiency reporting, advanced retrieval,
  graph/agent integration, and broader evaluation remain pending.

## 2026-12-02: Live command-line answers with verified source references

- Working CLI flow: existing canonical PostgreSQL artifacts/evidence →
  source-aware chunks → pinned BGE embeddings → Qdrant search →
  verified PostgreSQL passages → Gemini answer with source references.
- Added app/answering.py for structured answers, evidence-sufficiency status,
  and citations resolved to canonical artifact/evidence IDs, paths, and offsets.
  Unknown references and supported answers without sources are rejected.
  Empty retrieval returns insufficient evidence without an LLM call.
- Added the Gemini adapter and provider factory behind the existing LLMGateway
  interface. OpenAI remains the default; Gemini is selected through configuration.
  The factory closes the selected provider connection after use.
- Added --answer to scripts/semantic_search.py; it requires --query.
  Search-only usage continues without answer generation.
- Verified live Gemini generation with gemini-3.5-flash-lite.
  Added scripts/check_gemini_api.py for direct model diagnostics using existing
  dependencies, with plain/structured requests and redacted error reporting.
- Removed the requirement to duplicate citations inside answer text.
  Supporting labels are resolved into a separate sources list; unknown inline
  references remain rejected. Recorded the decision in ANSWER_GENERATION.md.
- Live CLI verification against existing fixtures passed: --index-all indexed
  nine chunks, search returned five verified passages, and Gemini correctly
  identified PR #829 as the fix for PAY-1842 with canonical source references.
- Search-only behavior passed. A deployment question correctly avoided claiming
  production deployment. The user also verified a combined issue/fix question.
- Validation: 52 model unit tests passed, including three Gemini gateway tests.
  Ruff and focused in-memory citation/CLI checks passed. The full suite was
  not rerun. These CLI checks started from previously ingested fixture data.

### Current limitations and next step

- Answer quality needs further evaluation: the deployment answer returned
  insufficient_evidence=false despite missing deployment confirmation, and
  another answer described timing after token refresh as a cause without
  establishing the precise root cause.
- Citation validation checks source identity, not whether every claim is
  supported. Artifact/evidence duplicates can appear in retrieval and citations.
- Next milestone: expose the working flow through FastAPI, then package and
  deploy it according to docs/DEPLOYMENT_PLAN.md.
- Advanced retrieval, graph/agent integration, broader evaluation, and
  operational hardening remain pending.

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

### Plan as of 2026-11-29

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
