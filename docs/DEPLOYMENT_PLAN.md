# Initial Deployment Plan

Last updated: 2026-12-20

Status: The local fixture-to-answer flow, FastAPI endpoint, and dark Streamlit
multi-turn chat are implemented and user-verified. Application Docker packaging,
image publication, and cloud deployment remain pending.

## Objective

Deploy one simple, understandable Jira/GitHub investigation flow before
expanding functionality or operational complexity.

The demonstrated local path is:

Jira/GitHub fixtures → canonical processing → PostgreSQL persistence →
chunking → BGE embeddings → Qdrant indexing → verified PostgreSQL passages →
provider-generated answer → FastAPI → Streamlit chat.

Neo4j entity/relationship projection and replay are implemented separately.
The current answer endpoint does not query Neo4j; graph/hybrid retrieval and
LangGraph integration remain later V1 work.

## Decisions and Status

| Decision | Status |
| --- | --- |
| FastAPI backend and separate Streamlit UI process | Implemented locally; container services pending |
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
| Neo4j container | Separate graph projection with persistent storage; unused by current /ask |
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
2. Next: build the application image. Install dependencies from pyproject.toml,
   include the application, CLI scripts, fixtures, and Streamlit configuration,
   and bundle pinned BGE weights/tokenizer artifacts during build.
3. Verify that the image loads BGE without network access to Hugging Face.
   Connectivity to the selected LLM provider remains necessary for generation
   and contextual question resolution.
4. Run API and UI processes with PostgreSQL and Qdrant through Compose. Keep
   Neo4j available for explicit graph operations without making it a dependency
   of the current answer path. Verify dependency startup, persistent volumes,
   ingestion/indexing commands, and the same fixture conversation.
5. Publish a versioned application image to ECR after explicit approval.
6. If EC2 hosting is approved, deploy the stack on one server, configure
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
- Configure database, Qdrant, and EVIDENCEGRAPH_API_URL with the eventual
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
checks concern canonical data and vector storage, not durable chat sessions.

## Acceptance Criteria

- Start the local stack using documented Compose commands.
- Run fixture ingestion and indexing successfully.
- Ask a representative question through the API.
- Receive an answer grounded in the ingested evidence, with source references.
- Ask follow-up questions through Streamlit and expand each answer's evidence.
  Verify New chat and session isolation using synthetic fixture data.
- Confirm that /health is treated as process liveness only; verify actual
  dependency access through a successful retrieval/answer smoke check.
- Load the bundled BGE model without a runtime model download.
- Restart containers and verify that stored data remains available.
- Repeat the scenario on the approved cloud deployment.

## Deferred Work

After the deployed flow works, incrementally add live source fetching,
scheduling, advanced retrieval and investigation scenarios, durable embedding
caches, retry/recovery orchestration, performance tuning, and broader evaluation.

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
| 2026-12-20 | Recorded the verified API/Streamlit fixture baseline, both LLM providers, separate graph boundary, and pending application/model packaging requirements |
| 2026-11-29 | Recorded the initial deployment proposal and previously agreed model-packaging direction |
