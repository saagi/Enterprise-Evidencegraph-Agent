# Initial Deployment Plan

Last updated: 2026-11-29

## Objective

Deploy one simple, understandable Jira/GitHub investigation flow before
expanding functionality or operational complexity.

The initial path is:

Jira/GitHub fixtures → canonical processing → PostgreSQL persistence →
Neo4j projection → chunking → BGE embeddings → Qdrant retrieval →
evidence-grounded answer → FastAPI endpoint.

## Decisions and Status

| Decision | Status |
| --- | --- |
| Package the application with Docker | Agreed direction; application image pending |
| Bundle pinned BGE model/tokenizer artifacts during image build | Agreed; packaging pending |
| Store the application image in Amazon ECR | Agreed direction; publication pending |
| Run the initial stack on one EC2 server with Docker Compose | Proposed; hosting selection pending |
| Start with fixture data and manual ingestion/indexing | Proposed initial release scope |

Documenting this plan does not authorize provisioning AWS resources,
incurring cloud costs, publishing images, or exposing services.

## Initial Deployment Stack

| Component | Responsibility |
| --- | --- |
| Application container | FastAPI, ingestion/indexing commands, retrieval, and answer generation |
| Bundled BGE-small | CPU embeddings using the pinned model revision |
| PostgreSQL container | Authoritative canonical data with persistent storage |
| Neo4j container | Graph projection with persistent storage |
| Qdrant container | Derived vector index with persistent storage |
| OpenAI API | External answer generation through the existing LLM gateway |

Use the same application image for API serving and explicit ingestion/indexing
commands. A separate worker service is unnecessary for the first release.

## Implementation Sequence

1. Complete the local end-to-end flow using the existing Jira/GitHub fixtures.
   A representative question must return an answer with source references.
2. Build the application image. Install dependencies from pyproject.toml and
   bundle the pinned BGE weights, tokenizer, and configuration during build.
3. Verify that the image loads BGE without network access to Hugging Face.
   OpenAI connectivity remains necessary for answer generation.
4. Run the application, PostgreSQL, Neo4j, and Qdrant through Docker Compose.
   Provide health checks, persistent database volumes, and documented startup
   and ingestion/indexing commands.
5. Publish a versioned application image to ECR after explicit approval.
6. If EC2 hosting is approved, deploy the stack on one server, configure
   persistent disk storage, and run the same end-to-end acceptance scenario.

## Model Packaging

Use BAAI/bge-small-en-v1.5 at revision:

`5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`

Package the matching model and tokenizer artifacts inside the image.
Load those local artifacts at runtime without model downloads at startup.
Keep build-time and runtime artifact locations consistent.

## Configuration and Data

- Inject credentials at runtime; exclude secrets and local .env files from
  Git and Docker images.
- Keep PostgreSQL, Neo4j, and Qdrant ports private.
- Restrict API access for the initial demonstration.
- Store database volumes on persistent disk, separate from container layers.
- Preserve PostgreSQL as the source of truth; graph/vector indexes are derived.
- Begin with manual ingestion/indexing and synthetic fixture data.

Persistent storage survives container replacement but is not a backup or
a high-availability solution.

## Acceptance Criteria

- Start the local stack using documented Compose commands.
- Run fixture ingestion and indexing successfully.
- Ask a representative question through the API.
- Receive an answer grounded in the ingested evidence, with source references.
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

## References

- [Docker Compose deployment guidance](https://docs.docker.com/compose/how-tos/production/)
- [Amazon ECR overview](https://docs.aws.amazon.com/AmazonECR/latest/userguide/what-is-ecr.html)
- [Amazon EC2 overview](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/concepts.html)

## Change History

| Date | Change |
| --- | --- |
| 2026-11-29 | Recorded the initial deployment proposal and previously agreed model-packaging direction |
