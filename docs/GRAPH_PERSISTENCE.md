# Graph persistence and recovery

PostgreSQL owns canonical entities and relationships. Neo4j is a rebuildable
projection. PostgreSQL and Neo4j do not share an atomic transaction.

## Current application boundary

Graph persistence, replay, and one-hop traversal are implemented. The CLI
supports [combined retrieval](../README.md#compare-vector-and-graph-retrieval)
with `--graph`. FastAPI enables the same lookup for Streamlit and other
clients when `NEO4J_PASSWORD` is set.

`python -m scripts.ingest_fixtures` loads Jira tickets before GitHub PRs.
It commits each artifact with its entities, events, evidence and explicit
deterministic relationships in PostgreSQL. The loader makes no LLM calls.
Run graph replay separately after ingestion.

`scripts.sync_graph` projects canonical entities and relationships already stored
in PostgreSQL. Replay does not infer new relationships from textual references.
The fixture loader retries PRs with unresolved PR URLs once after all fixtures
are stored. This handles forward and circular references within one command.
Outside this loader, reingest a source PR when a missing target becomes available.

## Fixture relationship extraction

**Implemented on 2026-12-26.** The [artifact processor](../app/ingestion/processor.py)
uses the registry and resolver to identify stored targets. Only explicit
matches in the PR body qualify. The current fixtures support four rules.

| Neo4j type | Direction | Required evidence | Count |
| --- | --- | --- | ---: |
| `REFERENCES` | PR → ticket | Whole Jira key | 7 |
| `MENTIONS` | PR → other PR | Full GitHub pull request URL with repository | 7 |
| `IMPLEMENTED_BY` | Ticket → PR | Line starts with “Fixes” or “Resolves” followed by the key, and GitHub reports the PR merged | 2 |
| `DISCUSSED_IN` | Ticket → PR | Line starts with “Proposed workaround for” or “Discusses” followed by the key | 1 |

The two ticket-to-PR rules supplement the original reference. PR #905
implements a rollback for ORD-2204. PR #906 discusses a rejected workaround
for REP-3102. A link alone cannot establish deployment or ticket closure.
Title-only mentions, key prefixes, self-links and unresolved targets are excluded.

Each directed pair and type has one stable ID,
`relationship:<source ID>:<lowercase type>:<target ID>`. Provenance records
the PR artifact ID even on reverse links, the rule, path `/content/body`,
and the first matching text with start and exclusive end character offsets.
Confidence 1.0 applies to the rule match. Repeat ingestion preserves identity
but does not retract stale links when a body changes. An explicitly configured
LLM extractor retains its existing behavior.

**Future option.** Revisit hybrid extraction if explicit references miss
useful relationships. Keep deterministic links and evaluate the existing
LLM extractor for additional semantic links. Assess accuracy, cost and
conflict handling before enabling it.

## Question lookup

**Implemented and verified on 2026-12-27.** The [question lookup](../app/retrieval.py)
resolves explicit Jira keys and repository-scoped GitHub PRs in a standalone
question against PostgreSQL. It accepts GitHub PR
URLs, `owner/repo#829` and `owner/repo PR #829`. Preserve repository spelling.
Ignore unknown IDs and unscoped PR numbers. Deduplicate question entities
in first-mention order.

Follow one Neo4j hop in either direction from the resolved entities.
Keep separate relationships between the same endpoints and return each
relationship once, even when both endpoints appear in the question.
Preserve stored direction, type and provenance. Check projected links and
their endpoints against PostgreSQL so outdated graph data cannot introduce
unsupported links. A known entity can have no links. This lookup does not
require embeddings or an LLM.

With the existing PostgreSQL and Neo4j database managers, call the lookup
after replay. The caller owns the connections.

```python
from app.retrieval import retrieve_question_graph
from app.storage.neo4j_repositories import Neo4jGraphRepository
from app.storage.repositories import PostgresEntityRepository, PostgresRelationshipRepository

result = retrieve_question_graph(
    "Can we close the duplicate payment incident PAY-1901?",
    entities=PostgresEntityRepository(postgres_database),
    graph=Neo4jGraphRepository(neo4j_database),
    relationships=PostgresRelationshipRepository(postgres_database),
)
for link in result.relationships:
    print(link.source_entity_id, link.relationship_type.value, link.target_entity_id)
```

`result.seeds` contains the named ticket. `result.neighbors` contains the
three PRs, sorted by canonical ID. Each incoming `REFERENCES` link retains
its original PR body offsets. A changed or deleted PostgreSQL relationship
is excluded even if its old projection remains in Neo4j.

## Required before application packaging

**Verified locally.** [PR #903](../tests/fixtures/github/PR-903.json) names
[PAY-1901](../tests/fixtures/jira/PAY-1901.json) in its body. PostgreSQL and
Neo4j contain the same directed reference from `github:acme/payments-api:pr:903`
to `jira:PAY-1901`. One-hop traversal from the ticket finds PRs #901–903.

Keep PAY-1842 and [PR #829](../tests/fixtures/github/PR-829.json) as the
regression case. The PR explicitly identifies the ticket. The ticket's bare
PR number lacks repository context, as described under [PR resolution](#pr-resolution).

**Verified locally.** The combined five passages include PR #903's explanation
of the intermittent CI timeout once. With only five vector candidates,
the graph still recovered that passage from PostgreSQL.

**Verified with Gemini.** The [answer generator](design/ANSWER_GENERATION.md#relationship-context-for-answers)
sent three distinct links for PAY-1901. The model cited PR #903 for the
timeout. It also cited PR #906 when explaining the rejected REP-3102
workaround. The user completed [browser verification](PROGRESS.md#2026-12-27-step-7-completed-in-streamlit)
with Gemini in local Streamlit chat. Repeat these checks after packaging.

## Start the project graph service

For graph development, set `NEO4J_PASSWORD` in the environment or local
`.env` and run these commands from the repository root with Docker running.

```bash
docker compose up -d postgres neo4j
docker compose ps
```

Wait for PostgreSQL and `evidencegraph-neo4j` to report healthy. The
[Compose configuration](../docker-compose.yml) publishes Neo4j HTTP on
`127.0.0.1:7474` and Bolt on `127.0.0.1:7687`. It mounts the project's
`neo4j_data` and `neo4j_logs` volumes at `/data` and `/logs`.

If Docker Desktop shows Neo4j but the service is missing from the list,
run `docker compose ps -a` to include stopped project containers. A standalone
container can use the same image with different volumes and port bindings.
Renaming it leaves those settings unchanged. Check its mounts before
removing any container or volume.

## Initialize and replay

Start with the [canonical schema](../README.md#start-storage) initialized.
From the repository root, use the activated project Python environment.

```bash
python -m scripts.init_relationship_storage
python -m scripts.ingest_fixtures
python -m scripts.sync_graph
```

The first command creates only the additive `relationships` table if absent;
existing tables are not altered. This is a development bootstrap, not a general
schema migration framework. The loader reports 17 distinct relationships for
the current fixtures, counting each ID once per run, including on repeat runs.
The final command initializes graph constraints and replays all canonical
entities followed by relationships. Verify the incoming references in Neo4j
with this query. Expect three rows, one per linked PR.

```cypher
MATCH (pr:Entity)-[r:REFERENCES]->(:Entity {id: 'jira:PAY-1901'})
RETURN pr.id, r.id, r.provenance_json ORDER BY pr.id
```

Inspect all four relationship types and their directions with this query.
An isolated fixture graph returns 17 rows. Other ingested data may add rows.

```cypher
MATCH (source:Entity)-[r]->(target:Entity)
RETURN source.id AS fromId, type(r) AS relationship, target.id AS toId
ORDER BY relationship, fromId, toId
```

Scripts read `DATABASE_URL`, `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, and
`NEO4J_DATABASE` from the environment, falling back to the local `.env`.
Environment values take precedence. Local database defaults are used except
for `NEO4J_PASSWORD`, which is required. Credentials are never printed.

## Connect projection to ingestion

Construct the repositories with existing database managers, then provide the
projection to the existing persistence service:

```python
from app.ingestion.persistence import PostgresPersistenceService
from app.storage.graph_projection import PostgresGraphProjection
from app.storage.neo4j_repositories import Neo4jEntityRepository, Neo4jGraphRepository

graph = Neo4jGraphRepository(neo4j_database)
graph.ensure_schema()
projection = PostgresGraphProjection(
    postgres_database,
    Neo4jEntityRepository(neo4j_database),
    graph,
)
persistence = PostgresPersistenceService(
    postgres_database,
    graph_projection=projection,
)
```

Pass `persistence` to `IngestionOrchestrator` as before. Omitting
`graph_projection` retains PostgreSQL-only ingestion. Schema initialization
remains explicit; constructors do not create constraints.

## Commit and recovery behavior

Ingestion atomically persists the artifact, entities, evidence, events, and
validated relationships in PostgreSQL. An invalid endpoint, identity conflict,
or other PostgreSQL failure rolls back this transaction and prevents projection.

After commit, projection reads canonical PostgreSQL rows rather than the
in-memory processing result. This preserves PostgreSQL's creation timestamps.
One SQL statement captures a consistent snapshot of both record sets. All rows
are validated before any graph writes. Entity nodes are written before edges.

If Neo4j fails after PostgreSQL commits, ingestion raises `GraphProjectionError`.
The error explicitly means the canonical ingestion succeeded and the graph may
be incomplete. Run `scripts.sync_graph` to recover, or call `projection.replay()`.
Replay can also repair a graph after a process exits between the two stores.
Repeated replay updates existing IDs without duplicating nodes or edges.

Cooperating replay workers use a PostgreSQL transaction advisory lock. Each
worker captures its snapshot after acquiring the lock, so a waiting worker sees
commits that arrived during the preceding replay. Direct graph repository writes
do not participate in this full-replay lock.

## Identity and traversal

- PostgreSQL relationship IDs use `Text`, with endpoint foreign keys and
  database checks for confidence and supported relationship types.
- A relationship ID cannot change endpoints or type; updates may refresh
  confidence, provenance, observation time, and metadata. PostgreSQL preserves
  its original creation time.
- Neo4j `:Entity` nodes share canonical PostgreSQL IDs.
- Typed directed edges preserve relationship IDs, confidence, timestamps, and
  JSON-encoded provenance/metadata. Missing endpoints are rejected transactionally.
- Unique `:RelationshipIdentity` helper nodes serialize writes to the same edge
  ID across types. They are operational projection records, not domain entities.
- `get_neighbors()` returns distinct, ID-sorted, one-hop neighbors in either
  direction; it excludes the queried entity itself and isolated helper nodes.
- `get_relationships()` returns incident directed links ordered by relationship
  ID across all supplied entities. It excludes self-links and unknown edge types.

## PR resolution

`PR #829` inside a GitHub artifact uses that artifact's valid repository metadata.
Explicit `https://github.com/owner/repository/pull/829` references identify a PR
directly in either Jira or GitHub artifacts. The referenced canonical entity must
already exist in PostgreSQL for resolution and validated relationship creation.

An unscoped Jira PR number stays unresolved even when only one currently stored
PR happens to match it. No Jira-to-repository mapping is inferred. Repository
spelling follows the existing connector identity conventions.

## Current limits

Full replay materializes all records and holds a PostgreSQL transaction/lock
while graph writes run. It is suitable for the current local vertical slice;
incremental outbox delivery and a background retry worker remain future work.
Projection is eventually consistent and upsert-only: deleted canonical rows are
not removed from Neo4j. Commits after a replay snapshot appear on a later replay.
There is no source-version guard against older payloads overwriting newer
canonical state, nor persistent storage for unresolved relationship candidates.

## Validation

```bash
./venv/python.exe -m pytest -q -p no:cacheprovider
```

Live integration tests cover constraint enforcement, atomic rollback, replay
recovery, canonical timestamps, concurrent writes/replays, one-hop traversal,
and a Jira PR URL flowing through ingestion into both stores. Test data uses
unique IDs and scoped cleanup. Missing Neo4j credentials skip graph integration
cases; with credentials configured, connection or authentication failures fail.

## Change history

- 2026-12-27 — Connected the existing one-hop lookup to FastAPI for direct
  questions and resolved follow-ups. Graph replay remains an explicit command.
- 2026-12-27 — Verified that directed links reach answer generation once
  and that Gemini cites the supporting passages for both fixture questions.
- 2026-12-27 — Verified combined passage selection and recovery of source
  text outside the vector candidates. Changed PR bodies invalidate stale links.
- 2026-12-27 — Verified standalone question lookup and directed traversal
  from both endpoints of all 17 fixture links. Added coverage for stale projections.
- 2026-12-26 — Agreed to resolve standalone questions and check directed
  one-hop links against PostgreSQL while preserving the entity-only lookup.

- 2026-12-26 — Added explicit PR URLs, merged fixes and discussion cues.
  Verified all 17 links across two loads and replays. A fresh pair of
  mutually linked PRs also resolved in a single fixture load.

- 2026-12-26 — Implemented deterministic extraction and verified all seven
  directed references across two fixture loads and graph replays. One-hop
  queries now filter by allowed edge names without warnings for unused types.
- 2026-12-26 — Chose deterministic PR-to-Jira references for repeatable
  fixture ingestion. Deferred hybrid extraction for future evaluation.
- 2026-12-26 — Documented how to identify the Compose service and its
  volumes. Selected PAY-1901 and PR #903 for the graph demonstration
  because vector search missed the CI blocker at the UI limit.
- 2026-12-26 — Added the pre-deployment requirement to trace a projected
  relationship to cited source evidence. Graph persistence is unchanged.
