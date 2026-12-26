# Initial Deployment Plan

Last updated: 2026-12-27

Status: The local fixture-to-answer flow, FastAPI endpoint, and dark Streamlit
multi-turn chat are implemented and user-verified. Graph-assisted answers
passed live Gemini checks. The same flow must pass through FastAPI and
Streamlit before application packaging.
Image publication and cloud deployment remain pending.

## Objective

Deploy one simple, understandable Jira/GitHub investigation flow before
expanding functionality or operational complexity.

The demonstrated local path is:

Jira/GitHub fixtures → canonical processing → PostgreSQL persistence →
chunking → BGE embeddings → Qdrant indexing → verified PostgreSQL passages →
provider-generated answer → FastAPI → Streamlit chat.

The CLI can generate cited answers using Neo4j and vector retrieval.
The current `/ask` endpoint uses semantic retrieval alone. The first
release must demonstrate the combined path in chat.

## Decisions and Status

| Decision | Status |
| --- | --- |
| FastAPI backend and separate Streamlit UI process | Implemented locally; container services pending |
| Combine Neo4j and vector evidence for cited answers | Verified with Gemini. FastAPI and Streamlit integration remains a packaging prerequisite. |
| Package the application with Docker | Agreed direction; application image pending |
| Bundle pinned BGE model/tokenizer artifacts during image build | Agreed; packaging pending |
| Store the application image in Amazon ECR | Agreed direction; publication pending |
| Run the initial stack on one EC2 server with Docker Compose | Proposed; hosting selection pending |
| Start with fixture data and explicit ingestion/indexing commands | Implemented locally; packaged release verification pending |

Documenting this plan does not authorize provisioning AWS resources,
incurring cloud costs, publishing images, or exposing services.

## Deployment Stack and Packaging Boundary

Current docker-compose.yml contains PostgreSQL, Neo4j, and Qdrant only, with
persistent volumes and localhost-bound ports. FastAPI and Streamlit currently
run in the host Python environment. No application Dockerfile or .dockerignore
has been added, and no API/UI Compose services or bundled-model image are implemented.

| Component | Responsibility |
| --- | --- |
| FastAPI process; container pending | Retrieval, question resolution, and evidence-grounded answer generation |
| Streamlit process; container pending | Temporary chat state, dark interface, and expandable evidence; calls FastAPI |
| Bundled BGE-small; image packaging pending | CPU embeddings using the pinned model revision |
| PostgreSQL container | Authoritative canonical data with persistent storage |
| Neo4j container | Persistent graph projection used by CLI graph retrieval. API integration is pending. |
| Qdrant container | Derived vector index with persistent storage |
| Configured OpenAI or Gemini API | External question resolution and answer generation through LLMGateway |

The existing direction is one application image for API serving and explicit
ingestion/indexing commands. Reusing it for the separate Streamlit command is
the proposed minimal packaging approach; the exact image/service arrangement
remains to be implemented. A background ingestion worker is unnecessary for
the first fixture-based release.

OpenAI remains the configuration default. Gemini is explicitly selected with
LLM_PROVIDER=gemini and separate GEMINI_API_KEY/GEMINI_MODEL settings. Recorded
development checks used gemini-3.5-flash-lite; provider availability and free-tier
access are not guaranteed by the deployment plan.

## Implementation Sequence

1. Completed locally: ingest fixtures, index passages, and ask questions through
   the API and multi-turn UI. The recorded expanded run processed 11 artifacts
   (four Jira tickets and seven PRs), 37 events, and 27 evidence records, with
   49 indexed passages. Repeat ingestion left row counts unchanged.
2. Complete the [graph-grounded answer milestone](PROGRESS.md#next-milestone)
   locally. Verify the linked evidence and citations through FastAPI and
   Streamlit using the [acceptance criteria](#acceptance-criteria) below.
3. Build the application image. Install dependencies from pyproject.toml,
   include the application, CLI scripts, fixtures, and Streamlit configuration,
   and bundle pinned BGE weights/tokenizer artifacts during build.
4. Verify that the image loads BGE without network access to Hugging Face.
   Connectivity to the selected LLM provider remains necessary for generation
   and contextual question resolution.
5. Run the API and UI with PostgreSQL, Neo4j, and Qdrant through Compose.
   Verify dependency startup, persistent volumes, fixture ingestion, graph
   synchronization, vector indexing, and the same linked investigation.
6. Publish a versioned application image to ECR after explicit approval.
7. If EC2 hosting is approved, deploy the stack on one server, configure
   persistent disk storage, and run the same end-to-end acceptance scenario.

## Model Packaging

Use BAAI/bge-small-en-v1.5 at revision:

`5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`

Package the matching model and tokenizer artifacts inside the image.
Load those local artifacts at runtime without model downloads at startup.
Keep build-time and runtime artifact locations consistent.

This remains a packaging requirement, not a property of the current image:
there is no application image yet. The current BGE adapter loads a pinned Hub
model and may download uncached artifacts. Verify runtime offline loading
against the packaged artifact/cache location before claiming bundled support.

## Configuration and Data

- Inject credentials at runtime; exclude secrets and local .env files from
  Git and Docker images.
- Keep PostgreSQL, Neo4j, and Qdrant ports private.
- Restrict API access for the initial demonstration.
- Store database volumes on persistent disk, separate from container layers.
- Preserve PostgreSQL as the source of truth; graph/vector indexes are derived.
- Begin with manual ingestion/indexing and synthetic fixture data.
- Run FastAPI and Streamlit as separate processes. Container listeners must
  bind to the container interface, with host access restricted separately;
  the current host commands/configuration bind to 127.0.0.1.
- Configure PostgreSQL, Neo4j, Qdrant, and EVIDENCEGRAPH_API_URL with the eventual
  Compose service addresses. Container-to-container traffic must not use
  host-only localhost defaults. The API URL is a Streamlit process environment
  setting; the UI does not load that setting from .env automatically.
- Include scripts/ and tests/fixtures/ for python -m scripts.ingest_fixtures
  and python -m scripts.semantic_search --index-all. Include
  .streamlit/config.toml so the dark theme is retained.
- The API currently has no authentication layer. Initial access controls and
  external exposure remain deployment decisions to resolve before publication.

Persistent storage survives container replacement but is not a backup or
a high-availability solution.

Temporary chat state is held in Streamlit session memory and may be lost on
browser refresh, disconnection, or process replacement. Persistence acceptance
checks cover canonical data, graph relationships, and vector storage.

## Acceptance Criteria

### Before application packaging

- Verified locally on 2026-12-26. The [fixture loader](GRAPH_PERSISTENCE.md#fixture-relationship-extraction)
  stores 17 deterministic links across four types in PostgreSQL. After replay,
  Neo4j traversal from PAY-1901 finds PRs #901, #902 and #903.
- Verified locally on 2026-12-27. At the same candidate count and final
  limit, [combined retrieval](../README.md#compare-vector-and-graph-retrieval)
  included PR #903's CI timeout once. Vector-only selection omitted it.
- Verified on 2026-12-27. [Live Gemini answers](PROGRESS.md#2026-12-27-step-5-verified-with-live-gemini-answers)
  cited PR #903 for the timeout and PR #906 for the rejected workaround.
- Confirm that `POST /ask` cites that passage and Streamlit displays it.
  Check that a missing link produces no unsupported relationship claim
  and that existing semantic questions and follow-ups still work.

### Packaged release

- Start the local stack using documented Compose commands.
- Repeat the investigation above after fixture ingestion, graph
  synchronization, and vector indexing.
- Ask follow-up questions through Streamlit and expand each answer's evidence.
  Verify New chat and session isolation using synthetic fixture data.
- Confirm that /health is treated as process liveness only; verify actual
  dependency access through a successful retrieval/answer smoke check.
- Load the bundled BGE model without a runtime model download.
- Restart containers and verify that stored data remains available.
- Repeat the scenario on the approved cloud deployment.

## Deferred Work

After the deployed flow works, incrementally add BM25 keyword search,
reranking, LangGraph orchestration, broader investigation scenarios, live
source fetching, scheduling, durable embedding caches, retry/recovery
orchestration, performance tuning, and broader evaluation.

The full V1 scope remains the destination. These later capabilities are not
claimed as part of the first deployment.

## Open Decisions

- Confirm EC2 as the initial compute platform.
- Select AWS region and machine size after measuring local CPU/memory usage.
- Select the initial API access method.
- Finalize container artifact paths and release commands.
- Finalize the API/UI image and Compose service arrangement, runtime listener
  settings, dependency startup behavior, and packaged fixture bootstrap.

## References

- [Docker Compose deployment guidance](https://docs.docker.com/compose/how-tos/production/)
- [Amazon ECR overview](https://docs.aws.amazon.com/AmazonECR/latest/userguide/what-is-ecr.html)
- [Amazon EC2 overview](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/concepts.html)

## Change History

| Date | Change |
| --- | --- |
| 2026-12-27 | Verified model input and live citations. FastAPI and Streamlit checks remain required before packaging. |
| 2026-12-27 | Verified the retrieval comparison. Model input, generated citations and Streamlit verification remain pending. |
| 2026-12-26 | Verified fixture references through Neo4j replay. The model input, answer citation and Streamlit checks remain pending. |
| 2026-12-26 | Required a cited answer using linked evidence before packaging so the first release demonstrates Neo4j retrieval alongside semantic search. |
| 2026-12-20 | Recorded the verified API/Streamlit fixture baseline, both LLM providers, separate graph boundary, and pending application/model packaging requirements |
| 2026-11-29 | Recorded the initial deployment proposal and previously agreed model-packaging direction |
