# Embedding layer: decisions and tradeoffs

| Record field | Value |
| --- | --- |
| Status | BGE-small, source-aware chunking, Qdrant indexing, and PostgreSQL-verified semantic retrieval implemented. Fixture retrieval and the local answer flow have been demonstrated. Operational indexing workflows and application packaging remain deferred or pending. |
| Last updated | 2026-12-27 |
| Pending verification | Retrieval quality, comprehensive tokenizer/chunking cases, CPU latency/memory benchmarks, and container packaging |

On 2026-11-09 the user selected `BAAI/bge-small-en-v1.5`, superseding the
earlier Cohere choice. That selection is now implemented in the working
indexing and retrieval path. No further model substitution or silent fallback
is approved. PostgreSQL remains authoritative; Qdrant is a derived retrieval index.

## Scope and existing code

The implemented path is canonical PostgreSQL artifacts/evidence, source-aware
chunks, local BGE embeddings, Qdrant references, and verified PostgreSQL passages.
Chunks are recomputed in memory; there are no SQL chunk, embedding-cache, or
indexing-workflow tables.

| Component | Current implementation |
| --- | --- |
| Chunking | [ArtifactChunker](../../app/ingestion/chunking.py) privately parses source sections, preserves original offsets, and enforces the exact prefixed token budget. |
| Embeddings | [BGEEmbeddingGateway](../../app/models/bge_embeddings.py) loads the pinned CPU model, formats queries, and validates normalized 384-dimensional vectors. |
| Vector index | [QdrantVectorStore](../../app/storage/qdrant.py) validates collection compatibility, upserts deterministic point IDs, and searches canonical-reference payloads. |
| Shared retrieval | [retrieve_passages](../../app/retrieval.py) reloads canonical text and verifies ownership, offsets, and hashes for both the CLI and API. |
| Fixture ingestion | [ingest_fixtures](../../scripts/ingest_fixtures.py) uses existing canonical ingestion and persistence with per-artifact commits. |
| Index/search command | [semantic_search](../../scripts/semantic_search.py) supports all/selected artifact indexing, queries, JSON terminal output, and optional answer generation. |
| Readiness | [check_embedding_compatibility](../../scripts/check_embedding_compatibility.py) checks local prerequisites by default; explicit --live loads BGE and embeds synthetic document/query inputs. |

The first Cohere increment remains as historical code, including
`cohere_embeddings.py`, `local_tokenizer.py`, and legacy embedding settings.
The active BGE path does not require a Cohere key or use its 1,024-dimensional
setting. The `EmbeddingGateway` protocol defines document/query methods;
current retrieval and vector storage are wired directly to the selected BGE adapter.
Sentence Transformers is declared in pyproject.toml. Manifest-based dependency
installation has since succeeded; the earlier blocked reinstall is a historical
checkpoint. Application container packaging remains pending.

The existing `VectorStore` protocol in `app/domain/interfaces.py` combines text
input and vector-storage behavior. It has no explicit chunk upsert/deletion or
embedding-cache contract. A separate EmbeddingGateway protocol now defines
document/query embedding methods. The concrete Qdrant adapter takes precomputed
vectors; extending the generic protocol and defining the deferred SQL schemas
remain separate work.

Live Jira/GitHub fetching, the daily schedule, keyword search, reranking, and
the LangGraph investigation agent remain separate work.

## D01: Index artifact passages and evidence

| Field | Details |
| --- | --- |
| Status | Both record types are indexed. Retrieval merges identical text within each artifact before generation. Broader ranking improvements are deferred. |
| Decision | Index both normalized artifact chunks and derived evidence. |
| Rationale | Artifact passages retain context that extraction may miss; evidence provides focused, source-backed statements with canonical references. |
| Alternatives | Evidence-only indexing reduces duplication but narrows coverage. Artifact-only indexing loses a direct retrieval path to evidence IDs. |
| Tradeoffs | More vectors and embedding inputs; overlapping text requires deduplication. Current evidence includes full comments and PR descriptions, so it is not always a concise claim. Evidence type alone does not establish truth. |

## D02: Hybrid chunking without semantic boundary detection

| Field | Details |
| --- | --- |
| Module boundary | One chunking module accepts canonical artifacts and their evidence and returns provenance-bearing chunks. Source-section extraction stays in private helpers inside that module; no separate section-reader module, public extraction API, or SourceSection model is required. |
| Initial section mapping | Extract Jira description and each comment body as separate sections; extract GitHub PR body as a section. Use the artifact title in the D04 prefix. For evidence, chunk its content with the source/title/evidence-type prefix. Do not invent GitHub comments or file diffs that the current connector does not provide. |
| Input handling | Skip absent, null, or whitespace-only optional text. Preserve original passage text. Reject non-text section values rather than stringifying structured payloads; rich-text conversion requires a separate implementation. Reject sources outside Jira/GitHub. |
| Evidence ownership | Require evidence to identify its owning artifact through location.artifact_id, matching the supplied artifact and source. Missing or conflicting ownership must produce an explicit error rather than guessed provenance. |
| Verification | Check source boundaries, token limits, original-text preservation, and evidence ownership through the chunker's public API. Use focused correctness tests alongside implementation; do not require a separate section-extraction test layer before completing the working flow. |
| Status | Implemented in app/ingestion/chunking.py; fixture/tokenizer smoke checks passed. Comprehensive permanent chunking tests remain pending. |
| Decision | Split artifacts by source structure first, such as descriptions and individual Jira comments. Split oversized sections at paragraph/sentence boundaries, falling back to token boundaries when necessary. Keep short evidence whole and split oversized evidence. Do not overlap unrelated sections/comments. |
| Rationale | Preserve meaningful source boundaries while bounding input size. |
| Alternatives | Fixed token windows ignore structure; embedding-based semantic splitting adds another model-dependent processing stage. |
| Tradeoffs | Source-specific extraction and deterministic fallback rules are needed. Structural boundaries may not align perfectly with topics. Semantic boundary detection is deferred. |

## D03: 512 tokens maximum and 64 tokens overlap

| Field | Details |
| --- | --- |
| Status | Implemented by the chunker and BGE adapter; real-tokenizer boundary and fixture checks passed. The window/overlap choices remain evaluation baselines. |
| Decision | Each fully encoded embedding input is at most 512 tokens using the selected BGE tokenizer, including its context prefix, any model instruction, and tokenizer-added special tokens. Split oversized input before encoding; do not silently truncate. Target 64 tokens of passage overlap between adjacent chunks within a section; the prefix is not part of overlap. Short standalone sections need no overlap. |
| Rationale | An explicit starting budget balances local context and focused retrieval. This is an evaluation baseline, not a proven optimum. |
| Alternatives | Smaller windows provide narrower results; larger windows retain more context but may combine several claims. |
| Tradeoffs | Overlap increases embedding work and duplicate matches. Edits can shift later boundaries. A long prefix reduces the passage budget and needs a deterministic bounding policy. Output vector dimensions do not determine the input token limit. |

## D04: Short source/title/type prefixes

| Field | Details |
| --- | --- |
| Status | Source/title/section prefixes and source-relative offsets implemented. The current vector payload does not include every planned filtering field. |
| Decision | Embed source, artifact title, and section name for artifact chunks; use source, title, and evidence type for evidence. Preserve original passage text separately. Keep canonical IDs, URLs, authors, and timestamps in provenance and filtering metadata rather than requiring them in the prefix. |
| Rationale | Short passages and comments benefit from artifact context. |
| Alternatives | Content alone avoids repeated context but can be ambiguous; large metadata prefixes can dominate the passage. |
| Tradeoffs | Title/type changes alter embedding input even when passage text is unchanged. Repeated prefixes can increase similarity between otherwise different passages and consume the 512-token budget. |
| Current payload boundary | Qdrant stores canonical IDs, record_type, source_path, section_name, offsets, text_hash, and input_hash. URLs, authors, and timestamps remain in canonical data where supplied; metadata-filtered search is not implemented. |

## D05: Qdrant as a derived vector index

| Field | Details |
| --- | --- |
| Status | Qdrant adapter and Compose service implemented. Canonical PostgreSQL hydration is implemented; SQL chunk/cache/workflow storage remains deferred. |
| Decision | Use Qdrant for embeddings, canonical references, and filtering metadata. PostgreSQL owns source records, chunks, provenance, and workflow state. |
| Rationale | A separate retrieval service can evolve independently of canonical persistence and follows the project's projection approach. |
| Alternatives | pgvector would reduce service count and permit SQL joins and shared PostgreSQL transactions. |
| Tradeoffs | Another service/container, synchronization path, and recovery mechanism. PostgreSQL and Qdrant do not share an atomic transaction. The design does not require duplicating the full evidence body in Qdrant. |
| Current boundary | PostgreSQL owns canonical source text and evidence. Chunks are generated in memory, and Qdrant contains vectors and provenance references without passage bodies. The fuller SQL storage responsibilities in D13 remain a later design. |

## D06: One shared Qdrant collection

| Field | Details |
| --- | --- |
| Status | Implemented with configurable collection evidencegraph_bge_small_v1 by default. Search is currently unfiltered top-k. |
| Decision | Put artifact and evidence vectors in one collection, distinguished by `record_type`. Revisit separate collections if retrieval evaluation warrants it. |
| Rationale | A common model/configuration permits combined retrieval with fewer collection-management paths. Type filters can support separate result quotas. |
| Alternatives | Separate collections allow independent configuration and rebuilds, but require multi-collection retrieval and merging. |
| Tradeoffs | An unfiltered top-k may favor one record type. Deduplication and ranking are required regardless of collection layout. A shared collection does not prohibit running separate filtered searches. |

## D07: Local BGE-small embeddings

| Field | Details |
| --- | --- |
| Status | BGE adapter, readiness tooling, and manual indexing implemented. Real CPU inference, offline cache loading, and fixture retrieval were verified; embedding-result caching remains deferred. |
| Decision | Generate embeddings locally with `BAAI/bge-small-en-v1.5`, behind a provider-independent interface. Batch inputs and reuse cached results. Cohere API access is no longer a prerequisite for the selected embedding path. |
| Rationale | The user selected BGE-small after comparing open models for future Docker/ECR deployment. It supports the planned input budget while retaining a small model and 384-dimensional vectors, without hosted embedding quotas or per-request API charges. |
| Alternatives | MiniLM-L6-v2 is a lightweight baseline but defaults to 256-token inputs. BGE-base uses more resources and 768-dimensional vectors. BGE-M3 adds multilingual/long-context support with greater resource needs. Cohere was previously chosen for an expected recurring evaluation allowance; hosted providers remain alternatives, not fallbacks. |
| Tradeoffs | We own inference CPU/memory, model packaging, startup loading, dependency maintenance, and scaling. Local inference avoids sending text to an embedding API but does not make the complete application offline: configured OpenAI or Gemini LLM calls remain separate. Docker image size and AWS compute costs still matter. |
| Verification | Verify local loading and representative Jira/GitHub retrieval before claiming quality or deployment suitability. Measure CPU latency, throughput, peak memory, and startup time; no GPU requirement or AWS instance size is established yet. |

## D08: BGE-small model configuration

| Field | Details |
| --- | --- |
| Status | Runtime choices, pinned revision, and live fixture retrieval implemented and verified. Broader retrieval evaluation and performance benchmarks remain pending. |
| Decision | Use `BAAI/bge-small-en-v1.5` at revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a` through Sentence Transformers on CPU, with 384-dimensional float vectors and cosine similarity. L2-normalize document and query embeddings. Use the same revision for both roles. Prepend `Represent this sentence for searching relevant passages: ` to queries only, exactly once; passages retain the D04 context prefix without that instruction. |
| Rationale | BGE-small supports 512-token sequences and compact vectors, providing a local English retrieval candidate for Jira/GitHub text. Sentence Transformers provides a common model-loading and encoding interface. CPU execution establishes a deployment baseline without a GPU dependency. Normalization makes vector scaling consistent for cosine retrieval. Model-card guidance recommends query instructions for short-query-to-passage retrieval. |
| Alternatives | MiniLM, BGE-base, and BGE-M3 remain evaluation alternatives. Direct Transformers inference, ONNX or other optimized runtimes, and GPU execution can be evaluated later. Query formatting without an instruction can also be evaluated; it is not an approved silent behavior change. |
| Tradeoffs | Sentence Transformers adds inference dependencies and container size; CPU latency and throughput still require measurement. Normalization and instruction formatting must be included in future cache fingerprints. The former `embed-v5.0-fast` / 1,024-dimensional Cohere configuration is superseded in the active path; its settings remain for historical code. BGE requires matching collection configuration. Any vectors from another model require re-embedding; equal vector length alone never establishes compatibility. Model changes need a versioned reindexing plan. |
| Verification | Real document/query inference produced finite 384-dimensional vectors with approximately unit L2 norm. Cached offline loading passed. The 2026-11-09 checkpoint recorded Sentence Transformers 6.2.0, Transformers 5.22.2, and PyTorch 2.15.0+cpu. Subsequent fixture retrieval succeeded. Broader relevance evaluation and CPU latency/memory benchmarks remain pending; these checks do not establish production readiness. |

## D09: Model-matched local tokenizer

| Field | Details |
| --- | --- |
| Status | Mocked boundary tests and a real-tokenizer smoke check passed: 512-token input accepted, 513-token input rejected, including special tokens. Comprehensive tokenizer/chunking coverage remains pending. |
| Decision | Count tokens locally using the tokenizer from the pinned BGE-small revision. Count the exact prefixed input with the special tokens and query instruction used by inference. Do not silently substitute another tokenizer. |
| Rationale | Exact local counting avoids provider calls and protects the model's 512-token sequence limit. |
| Alternatives | Word/character estimates or another model's tokenizer cannot enforce this limit. The earlier Cohere metadata/tokenizer-URL workflow is superseded. |
| Tradeoffs | The active BGE adapter and chunker count model-added special tokens. The historical LocalTokenizer excludes them and is not used to enforce BGE limits. Tokenizer/model artifacts and fingerprints must stay aligned. Prefixes, special tokens, and instructions reduce the passage budget. |
| Verification | Test the actual pinned tokenizer against inference encoding at and beyond 512 tokens, including prefixes and special tokens; prevent silent truncation. Keep the 64-token overlap as an evaluation baseline. |

## D18: Future Docker/ECR deployment considerations

| Field | Details |
| --- | --- |
| Status | User-agreed on 2026-11-09; not implemented |
| Decision | Bundle the pinned BGE model weights, matching tokenizer/configuration artifacts, and inference dependencies into the Docker image during image build. Load packaged artifacts from local files at runtime without downloading model files at container startup. Store the completed image in Amazon ECR for future deployment. |
| Rationale | The same versioned artifacts can run locally and in AWS without requiring a model download at each container startup. |
| Alternatives | Downloading weights on startup reduces image contents but introduces network availability and startup variability. A separate embedding service can scale independently but adds service operation and request handling. |
| Tradeoffs | Bundled weights and inference dependencies increase image size and build/pull time. Each model-owning process consumes memory; worker counts require measurement. CPU execution is an evaluation target, not a measured performance guarantee. |
| Verification | Verify offline model loading, image size, container startup, memory, and representative CPU load using the approved Sentence Transformers CPU baseline in D08. ECR stores images; compute hosting, application/service boundaries, AWS sizing, and future runtime optimizations remain undecided. No AWS deployment is authorized by this record. |

## D10: Offline batch indexing after canonical persistence

| Field | Details |
| --- | --- |
| Status | Manual canonical ingestion and subsequent indexing implemented as separate commands. Coordinated graph/vector orchestration and scheduling remain deferred. |
| Decision | Refresh embeddings as part of an offline ingestion run, after data is committed to PostgreSQL. The intended pipeline is source ingestion, canonical persistence, graph synchronization, and vector indexing. A daily trigger can be added later; no execution time or scheduler has been selected. |
| Rationale | Match the user's periodic freshness needs without query-time or interactive ingestion latency. |
| Alternatives | Immediate per-record indexing improves freshness but couples ingestion latency to embedding/vector services; a dedicated worker adds scheduling and operational complexity. |
| Tradeoffs | Data is eventually consistent and may not be searchable until the indexing stage completes. Independent graph/vector failures must not imply canonical PostgreSQL rollback. Stage coordination still needs implementation. |
| Current commands | Run python -m scripts.ingest_fixtures, then python -m scripts.semantic_search --index-all. Graph replay remains an explicit separate operation. Batch indexing is outside query handling; uncached BGE artifacts can still require downloads unless offline mode is explicitly enabled. |

## D11: Content-based IDs and incremental embedding reuse

| Field | Details |
| --- | --- |
| Status | Deterministic occurrence/configuration/input identities implemented. Embedding-result cache and incremental inference reuse remain deferred. |
| Decision | Identify chunks by content rather than chunk number alone. Track source ownership and occurrence/location separately enough to distinguish repeated passages. Fingerprint the exact embedding input and embedding configuration, including model revision, tokenizer identity, dimensions, document/query role, instruction formatting, and normalization policy. |
| Rationale | Reuse unchanged embeddings even when content is reprocessed; identical text in different sources must retain its own provenance. |
| Alternatives | Position-based IDs are simpler but shift after insertions; regenerating all embeddings wastes calls on unchanged inputs. |
| Tradeoffs | Separate chunk occurrence identity, input fingerprint, and source version tracking are necessary; content hashes alone do not identify where a passage came from. Changes to overlap or prefix can invalidate several inputs. Avoiding inference for unchanged or metadata-only updates requires the deferred cache. |
| Current encoding | UUID5 over canonical artifact/evidence IDs, source path, character offsets, exact embedding-input SHA-256, and model/revision/query-instruction/normalization metadata. Passage text has a separate SHA-256. Collection validation also enforces 384 dimensions and Cosine distance. Repeated unchanged upserts retain point IDs, but all selected inputs are re-embedded. |

## D12: Safe replacement and obsolete-vector cleanup

| Field | Details |
| --- | --- |
| Status | Agreed later operational design; deferred beyond the initial working flow. |
| Decision | For an updated artifact, calculate desired chunks, reuse unchanged embeddings, generate new/changed embeddings, and write desired points. Remove obsolete points only after replacement indexing succeeds. Track workflow success only after required cleanup succeeds. |
| Rationale | Avoid deleting useful searchable content before replacement is ready. |
| Alternatives | Delete-and-rebuild is simpler but can leave a retrieval gap; retaining every old vector creates stale results indefinitely. |
| Tradeoffs | Partial runs may temporarily retain stale/duplicate results. Upload-then-delete is not an atomic publication mechanism. Retry/recovery must handle ambiguous network outcomes, repeated upserts, and cleanup failure. |
| Current behavior | Upserts leave obsolete points in place. A text or input hash mismatch fails retrieval. An obsolete evidence row retained in PostgreSQL can still pass these checks if its stored content and embedding input remain unchanged. |

## D13: Separate PostgreSQL storage responsibilities

| Field | Details |
| --- | --- |
| Status | Agreed later operational design; deferred. No chunk, embedding-cache, or indexing-workflow SQL tables exist. |
| Decision | Use separate tables for chunks/provenance, reusable embedding cache, and per-artifact workflow status/retry information. PostgreSQL owns the complete pending/succeeded/failed workflow; Qdrant metadata describes stored vectors. |
| Rationale | Failures can occur before a Qdrant point exists or while Qdrant is unavailable. Independent chunk/cache/workflow updates avoid repeated API work. |
| Alternatives | One combined table reduces table count but mixes lifecycles; Qdrant-only workflow status cannot reliably represent pre-upload failures. |
| Tradeoffs | Additional SQL schemas, joins, storage, and consistency rules. Caching vectors duplicates vector values across stores to support replay without another API call. Exact SQL field definitions and migrations are not finalized. |

## D14: One workflow status per artifact and all derived evidence

| Field | Details |
| --- | --- |
| Status | Agreed later operational design; deferred. No durable indexing workflow state is implemented. |
| Decision | Track success/failure and retry scheduling for an artifact as a unit, including all its artifact chunks and derived evidence. Persist chunk fingerprints/cache entries so retries can reuse successful work. Reports identify the failed stage and affected chunks/evidence. |
| Rationale | Matches the user's requested source-record level of tracking without forcing successful chunks to be re-embedded. |
| Alternatives | Independent chunk/evidence workflow states offer finer control but add more state transitions and retry scheduling. |
| Tradeoffs | One failed item keeps the artifact unsuccessful. Detailed reports and cache reconciliation remain necessary even without per-chunk workflow status. Interrupted/stale artifact work needs recoverable state transitions. |

## D15: Continue on errors; fixed retry policy

| Field | Details |
| --- | --- |
| Status | Agreed later operational design; deferred. Current indexing stops on failure and has no automatic indexing retries. |
| Decision | Continue other artifacts when one fails. Allow one initial attempt plus three automatic retries, with a fixed one-second delay, for every error. After exhaustion, record the failure and leave it eligible for the next run. Reuse completed work, including cached embeddings after Qdrant write failures. |
| Rationale | Simple, predictable behavior selected for the future testing runner; one artifact should not block the rest of that runner's work. |
| Alternatives | Stop immediately, retry transient errors only, or use exponential backoff with jitter and provider-directed delays. |
| Tradeoffs | Retrying invalid input or authentication failures wastes attempts. One-second retries may repeatedly hit rate limits; lack of jitter can synchronize clients. This remains a deferred testing-runner choice, not production retry guidance. Avoid stacking automatic SDK retries on top of the agreed four-attempt policy when implemented. Retry bookkeeping must distinguish a new scheduled run from an in-run attempt. |

## D16: JSON report at run completion and short terminal summary

| Field | Details |
| --- | --- |
| Status | Saved detailed reports and workflow reporting are deferred. Current commands print sanitized JSON results/errors to stdout without saving report files. |
| Decision | Save one detailed JSON report at run completion. Print a short terminal summary with counts and report path. Include artifact IDs, work reused or generated, failures, stage/error reasons, attempts, and deferred work. |
| Rationale | JSON supports later automation; terminal output stays readable. |
| Alternatives | Markdown, both formats, or a continuously updated report. |
| Tradeoffs | A process crash before completion can leave no JSON report. PostgreSQL workflow/cache state must support recovery independently. Report errors must be sanitized; credentials and sensitive raw API responses must not be written. Exact report path, retention, and field names remain implementation details. |

## D17: Success exit for partial success

| Field | Details |
| --- | --- |
| Status | Agreed later operational design; deferred. Current commands return 0 on successful completion and 1 on failure; no mixed-success continuation policy is implemented. |
| Decision | Exit successfully when at least one artifact completes, including mixed-success runs. No-work runs also succeed. Return failure when every attempted artifact fails or the run cannot start. Exhausted artifacts remain retryable next run. |
| Rationale | User chose reports and terminal counts to surface partial failures. |
| Alternatives | A nonzero exit for any failure makes scheduler alerts stricter. |
| Tradeoffs | Exit-code-only monitoring misses partial failures; operators or future tooling must inspect report counts. Terminal/report output must distinguish partial success from complete success. Run-level failures such as inability to write the required report need explicit handling during implementation. |

## Implementation sequence and validation

### Delivery priority

Build the working path first: canonical artifacts/evidence, source-aware
chunking, BGE embeddings, Qdrant indexing, and semantic search.
Keep source parsing private to the chunker and add abstractions only when
the implementation demonstrates a concrete need.

The agreed cache/workflow/retry/recovery designs remain later increments.
Do not claim those capabilities are implemented in the initial working path.
Preserve provenance, enforce token limits, use deterministic vector identities,
and surface failures from the start. Database schema changes still require
separate approval.

### Retrieval baseline (2026-12-26)

The [PAY-1901 search](../PROGRESS.md#pay-1901-retrieval-baseline) returned
three distinct texts in five slots. The PR #901 body and one Jira comment
each appeared twice, once as an artifact passage and once as extracted
evidence. Grouping citations in Streamlit happens after generation, so it
cannot recover those slots. The [combined retrieval implementation](ANSWER_GENERATION.md#combined-retrieval)
now removes exact duplicates before generation while preserving source references.

### Implementation checkpoint (2026-12-20)

- The local fixture path reaches answers through the CLI, FastAPI, and
  Streamlit. The API and CLI share app/retrieval.py; Neo4j is not part of
  the semantic answer request path.
- Recorded fixture verification processed 11 synthetic artifacts: four Jira
  tickets and seven GitHub PRs, producing 37 events and 27 evidence records.
  The fixture/indexing run produced 49 passages and confirmed 49 Qdrant points.
  Repeating ingestion left canonical row counts unchanged.
- The three added scenarios cover multiple implementation PRs with a partial
  rollout, an incident resolved by rollback, and a proposal closed unmerged.
  Recorded retrieval checks found the expected artifacts at limit 15. The
  UI uses limit 5; those checks do not establish completeness at every limit.
- The 2026-12-20 audit passed 156 tests under tests/unit and five mocked
  tests under tests/storage. These are not a fresh run of the live integration
  suite. Project-wide Ruff still reports 17 pre-existing issues.
- BGE and readiness have permanent mocked model tests. Chunking, Qdrant,
  shared retrieval, and CLI behavior have been checked through inline/mock
  and live smoke checks; dedicated permanent tests for those modules remain
  absent. Do not describe smoke checks as committed pytest coverage.
- The default readiness check only checks import availability and reports
  compatible=null. Explicit --live is required to load the model and verify
  synthetic document/query inference; it can download uncached artifacts.

### Current settings and commands

| Setting | Current default / behavior |
| --- | --- |
| BGE model | BAAI/bge-small-en-v1.5; fixed by the adapter |
| BGE_MODEL_REVISION | 5c38ec7c405ec4b44b94cc5a9bb96e735b38267a |
| QDRANT_URL | http://127.0.0.1:6333 |
| QDRANT_COLLECTION | evidencegraph_bge_small_v1 |
| VECTOR_CANDIDATE_LIMIT | 15, raised to the requested final count if larger |
| FINAL_PASSAGE_LIMIT | 5, overridable per request |
| QDRANT_TIMEOUT_SECONDS | 30 seconds |
| Collection compatibility | 384 dimensions, Cosine distance, and exact model/revision/query-instruction/normalization metadata |
| Legacy embedding settings | COHERE_API_KEY, EMBEDDING_MODEL, EMBEDDING_DIMENSIONS, and EMBEDDING_TIMEOUT_SECONDS belong to the retained Cohere adapter; they do not configure BGE. |

```bash
python -m scripts.check_embedding_compatibility
python -m scripts.ingest_fixtures
python -m scripts.semantic_search --index-all
python -m scripts.semantic_search --query "Which PR fixes PAY-1842?"
python -m scripts.semantic_search --query "Which PR fixes PAY-1842?" --answer
```

`--index-artifact` can be repeated to index selected canonical artifact IDs.
Indexing accumulates the selected chunks and sends one embedding/upsert batch;
it has no automatic per-artifact continuation, retry, or cache reuse. A wholly
empty discovery without a query reports zero work successfully; selected data
with no supported text is an explicit indexing error.

Queries retrieve original passage text from PostgreSQL. Any invalid ownership,
offset, or hash fails retrieval; there is no stale-match skipping/refill.
Artifact and evidence text can duplicate each other in raw vector results.
Retrieval removes identical copies within each artifact. The CLI can also
include verified graph passages. Metadata filters, keyword retrieval,
reranking and relevance thresholds remain pending. The separate estimated
conversation budget does not change the exact 512-token BGE query/input limit.

### BGE adapter checkpoint (2026-11-09)

- Added the provider-independent EmbeddingGateway protocol.
- Implemented BGEEmbeddingGateway with explicit commit-SHA validation,
  CPU inference, query formatting, normalized-vector validation, and
  rejection of inputs exceeding 512 tokens without truncation.
- All 49 model unit tests passed after migrating readiness checks to BGE.
  Ruff and whitespace checks passed. Targeted Mypy passed earlier for the adapter.
- Configured and downloaded revision
  `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`.
  Real document/query inference, unit norms, offline cache loading, and
  512/513-token boundary smoke checks passed.
- Replaced the deprecated dimension method with get_embedding_dimension();
  cached inference passed with FutureWarning treated as an error.
- Dependency imports and pip check passed. Dependencies were initially installed
  directly; the subsequent manifest-based reinstall was blocked by network
  permissions. Future dependency installation must use pyproject.toml.
- Retrieval evaluation, chunking, embedding-result caching, indexing,
  performance benchmarks, and container packaging remain pending.

### Historical Cohere first-increment implementation details (superseded design)

The following tables preserve the completed 2026-10-24 increment. They describe
existing Cohere code, not the selected BGE implementation or its prerequisites.

| Detail | Choice and tradeoff |
| --- | --- |
| Provider transport | Direct Cohere REST calls through HTTPX; avoids SDK-internal retries and keeps the agreed four-attempt policy under the future runner's control. Requires maintaining request/response validation against official API contracts. |
| Live verification | Compatibility command defaults to local readiness checks; explicit live mode uses synthetic text only. A configured key or a placeholder is not proof of model access. |
| Tokenizer loading | Obtain a tokenizer URL from the selected model's metadata and load its JSON locally. Pin model identity and tokenizer content fingerprint; do not claim model compatibility for an arbitrary tokenizer file. |
| Account prerequisites | User will add the real COHERE_API_KEY later. No Cohere API requests are authorized during this increment; routine tests use mocked HTTP responses. |

### First-increment results (2026-10-24)

| Component | Implementation and verification |
| --- | --- |
| Configuration | `app/config.py` adds masked COHERE_API_KEY, model, dimension, and timeout settings. Existing LLM configuration is retained. |
| Provider adapter | `app/models/cohere_embeddings.py` implements document/query input roles, explicit dimensions, sanitized errors, finite-vector validation, and no automatic retries. All provider interactions tested with HTTPX mock transports. |
| Local tokenizer | `app/models/local_tokenizer.py` loads tokenizer JSON, counts input tokens locally without model-added special tokens, and records model name plus configuration hash. Tests use a deliberately synthetic tokenizer, not an assumed substitute for Cohere's model. |
| Dependency installation | HTTPX and tokenizers declared in pyproject.toml; installed with `python -m pip install -e .`. Tokenizers 0.23.3 installed in the project venv. |
| Readiness command | `python -m scripts.check_embedding_compatibility` reports local prerequisites without making provider calls or printing credentials. A placeholder counts as a present key, not verified access. |
| Future explicit live check | `python -m scripts.check_embedding_compatibility --live` fetches model metadata, loads its advertised tokenizer, and requests synthetic document/query vectors. No live check has been run. |
| Validation | Full suite: 184 tests passed, including live PostgreSQL/Neo4j tests and 28 added embedding checks. Ruff and targeted Mypy passed. Both database containers healthy. |
| Remaining work | Verify real model/tokenizer access; implement chunking, chunk/cache/workflow schemas, Qdrant adapter, and batch runner/reporting. |

### Remaining implementation order

The earlier schema-first sequence is superseded by the working-flow-first
delivery intent. The D01-D11 core described above is implemented; partial
operational decisions remain explicitly deferred.

1. Verify the [graph-grounded answer](ANSWER_GENERATION.md#pay-1901-acceptance-scenario)
   through FastAPI and Streamlit. The live Gemini check already confirmed the
   PR #903 citation using combined retrieval.
2. Package the application and pinned BGE model/tokenizer artifacts during
   image build.
3. Repeat the investigation through Compose. Verify offline model loading,
   service startup, persistent volumes and source traceability.
4. Publish to ECR and deploy to the selected host only after explicit approval.
5. Expand retrieval and groundedness evaluation, including top-k duplication,
   incomplete multi-PR evidence, stale indexes, and query-token limits.
6. Introduce reviewed chunk/cache/workflow schemas, incremental inference
   reuse, safe cleanup, retry orchestration, and saved reports only when a
   concrete requirement justifies that later increment.

Current correctness checks cover prefix- and special-token-inclusive limits
without truncation and source traceability through the working fixture path.
Broader permanent tests and future operational tests must cover
finite 384-dimensional vectors, BGE query/passage formatting, overlap, repeated content,
stable fingerprints, unchanged-input cache reuse, metadata-only updates, removed
chunks/evidence, partial uploads/cleanup failures, process recovery, retry counts,
report contents, exit status, and source traceability. Keep routine tests isolated
from downloads and external services; verify the real pinned BGE model/tokenizer
separately. Compare retrieval quality and measure CPU latency/memory before
declaring deployment suitability. Docker/ECR packaging remains future work.

Source/evidence lineage also needs checking against actual code: domain evidence
permits an absent `location.artifact_id`. Do not assume every stored evidence item
already has the mandatory artifact relationship the indexing workflow needs.

The default collection name and current point-ID encoding are implemented as
documented above. SQL chunk/cache/workflow fields, saved report location and
retention, and scheduling remain undecided. Resolve them transparently within
the agreed scope; material deviations need an updated decision and appropriate
authorization.

## References

Current model specifications and future deployment references:

- [BGE-small model card, usage, and license](https://huggingface.co/BAAI/bge-small-en-v1.5)
- [MiniLM baseline model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)
- [Using Amazon ECR images with ECS](https://docs.aws.amazon.com/AmazonECR/latest/userguide/ECR_on_ECS.html)
- [Qdrant collections](https://qdrant.tech/documentation/manage-data/collections/)
- [Qdrant filtering](https://qdrant.tech/documentation/concepts/filtering/)

Historical Cohere references retained for the existing adapter:

- [Cohere embedding models](https://docs.cohere.com/docs/cohere-embed)
- [Cohere tokenizer guidance](https://docs.cohere.com/docs/tokens-and-tokenizers)
- [Cohere evaluation limits](https://docs.cohere.com/v2/docs/rate-limits)
- [Cohere pricing and trial terms](https://cohere.com/pricing)

Recheck mutable provider capabilities and terms before implementing adapters.

## Change history

| Date | Change | Reason |
| --- | --- | --- |
| 2026-12-27 | Recorded exact-text deduplication and separate candidate and passage limits. | The combined five passages included PR #903 once, and Gemini cited it for the CI timeout. |
| 2026-12-26 | Placed graph-grounded retrieval and passage deduplication before packaging. Clarified the limits of hash verification. | Duplicate PAY-1901 passages consumed two of five slots. The release requires a cited source missed by vector search. |
| 2026-12-20 | Reconciled BGE chunking, Qdrant storage/identities, shared PostgreSQL hydration, CLI commands, settings, and recorded fixture verification with the code; marked operational cache/workflow/retry/cleanup/reporting decisions deferred and packaging pending | Repository-wide audit found current statuses still described the 2026-11-09 pre-indexing checkpoint. Preserve historical milestones while distinguishing implemented behavior from later designs. |
| 2026-11-09 | Kept section extraction private to the chunker and prioritized a working chunk-to-search path before cache/workflow complexity | User requested clean modular implementation without unnecessary intermediate layers or test scaffolding |
| 2026-11-09 | Specified initial source-section mapping, text validation, and evidence ownership for D02 | Ground chunking in existing connector fields and prevent invented content or ambiguous provenance |
| 2026-11-09 | Recorded pinned BGE revision, dependency verification, readiness migration, real/offline inference, token-boundary smoke checks, and dimension-method update | Reflect verified behavior without claiming retrieval quality, indexing, or Docker completion |
| 2026-11-09 | Promoted D18 build-time bundling of pinned model artifacts from proposed to agreed | User confirmed packaging model weights with the image to avoid model downloads at container startup. Docker implementation and AWS deployment remain pending. |
| 2026-11-09 | Recorded the BGE protocol, adapter, declared dependency, and mocked-test checkpoint | Align implementation status with code while keeping real inference and application integration explicitly pending |
| 2026-10-24 | Recorded D01-D17 from the design discussion; no code implemented | Preserve choices and tradeoffs before implementation |
| 2026-10-24 | Captured shared collection instead of separate collections, and Cohere instead of the earlier OpenAI suggestion | User chose combined retrieval initially and a testing-oriented hosted provider |
| 2026-10-24 | Captured local tokenizer, content-based IDs, separate SQL tables, and four total attempts one second apart | Final four design choices agreed by user |
| 2026-10-24 | Reformatted all 17 decisions into structured tables with status, decision, rationale, alternatives, and tradeoffs | User requested a tabular design record; decisions unchanged |
| 2026-10-24 | Started the first implementation increment with mocked provider tests and explicit live verification | User authorized implementation but deferred adding the real Cohere key |
| 2026-10-24 | Completed the adapter/tokenizer/readiness increment; installed manifest dependencies and passed 184 tests | User requested manifest-based installation and started Docker for live database validation; Cohere access remains unverified |
| 2026-11-09 | Superseded D07-D09 Cohere service/model/tokenizer choices with local BGE-small, 384-dimensional vectors, and model-matched token accounting; clarified D03 and added D18 future Docker/ECR considerations | User selected BGE-small after comparing open models and deployment needs. Retained the 512-token maximum and 64-token overlap as evaluation baselines. Cohere implementation/results remain historical; BGE code, benchmarks, runtime choices, and packaging are pending. |
| 2026-11-09 | Finalized D08 runtime choices: Sentence Transformers, initial CPU execution, L2-normalized document/query vectors, query-only model instruction, and exact model revision to be pinned during implementation; aligned D18 and implementation sequence | User explicitly approved these choices and this design-record edit. Earlier proposed query formatting and undecided runtime/normalization are superseded; implementation, dependency versions, exact revision, and benchmarks remain pending. |
