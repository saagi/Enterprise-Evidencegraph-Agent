# Answer Generation and Session Chat

Last updated: 2026-12-27

FastAPI classifies each message before retrieval. Streamlit groups the
sources for each answer under one collapsed control. The user completed
[Step 7](../PROGRESS.md#2026-12-27-step-7-completed-in-streamlit) with live
Gemini in the browser. Docker application packaging is next.

## Scope

The implemented local flow connects verified semantic-search passages to the
provider-independent LLM gateway, with CLI, HTTP, and temporary browser-chat
interfaces. The CLI opts into graph retrieval with `--graph`. FastAPI
enables it for Streamlit and other callers when `NEO4J_PASSWORD` is set.

## Graph-grounded answers

**Implemented and verified locally on 2026-12-27.** Vector search can miss a
related pull request when the question uses different wording. A graph
lookup adds work to each linked investigation, but lets the agent follow
an explicit relationship and recover the source that supports it.

1. Resolve the investigation question to a canonical entity and follow a
   relevant Neo4j relationship. Preserve its type, direction, and provenance.
2. Combine linked evidence with vector matches, remove duplicate passages,
   and verify the source text against PostgreSQL. A graph connection alone
   cannot establish what the pull request fixed.
3. Supply the verified passages to the LLM. Keep the existing per-answer
   citation mapping so readers can inspect the supporting text in chat.

### Combined retrieval

**Implemented on 2026-12-27.** Use the standalone
question for vector search and [one-hop lookup](../GRAPH_PERSISTENCE.md#question-lookup).
Configure the vector candidate count and final passage limit separately
in `app/config.py`. Fetch at least as many candidates as the requested limit.

Verify passages against PostgreSQL. Merge identical text within each
artifact while retaining source offsets and relationship provenance.
Keep the top semantic match, cover distinct linked artifacts, then fill
remaining slots in semantic rank order. Without verified links, use
semantic matches alone. Compare both paths with the same candidate count
and final limit to isolate the effect of graph traversal.

For graph retrieval, recheck each link against its current PR body using the
same deterministic rules as ingestion. An old link can survive an edit in
both databases. Skip links that no longer have matching source evidence.
Use the indexing chunker for linked records. Keep a vector score only when
the same text from that artifact also came from vector search.

The CLI passes the verified question graph to `retrieve_passages` when
`--graph` is present. The result retains directed relationships on matching
passages. The answer generator currently uses the existing citation fields.

### Relationship context for answers

[`generate_answer`](../../app/answering.py) groups links by source entity,
relationship type and target entity. It sends each directed link once with
the distinct passage labels associated with its endpoints. Vector-only
prompts omit the `relationships` field and the graph instructions.

The prompt treats `REFERENCES` and `MENTIONS` as pointers to evidence.
`DISCUSSED_IN` alone cannot establish implementation, and `IMPLEMENTED_BY`
cannot establish production deployment. Claims require supporting passage
text. Only passage labels are citable. The response schema is unchanged,
and full relationship provenance remains in retrieval results.

### PAY-1901 acceptance scenario

> Can we close the duplicate payment incident PAY-1901?

**Verified vector baseline, 2026-12-26.** The [five-result search](../PROGRESS.md#pay-1901-retrieval-baseline)
returned three distinct texts. [PAY-1901](../../tests/fixtures/jira/PAY-1901.json)
already says regression validation is incomplete. The missing detail is
*why* it is blocked. [PR #903](../../tests/fixtures/github/PR-903.json)
reports an intermittent CI timeout while waiting for webhook acknowledgement.
The two copies of that passage ranked 13th and 15th out of 49.

**Verified graph data.** The [fixture replay](../PROGRESS.md#deterministic-pr-references)
preserved the PR #903 reference to PAY-1901, including its direction and
source offsets. Starting at the ticket, Neo4j finds all three linked PRs.
The reference locates a PR. Its body supplies the CI evidence.

**Verified combined retrieval, 2026-12-27.** With the same 15 candidates
and five final slots, vector-only selection omitted the CI timeout. Combined
selection returned it once at position three. A separate run with only five
vector candidates recovered it directly from PostgreSQL through the graph.

**Verified live answers, 2026-12-27.** Gemini received five passages and
three directed links for PAY-1901. The CI timeout appeared once in the
input. The answer cited PR #903 for that blocker and identified the worker
rollout as a separate condition. For REP-3102, five passages and two links
led to an answer citing PR #906 and the ticket. It correctly distinguished
the rejected workaround from an implemented fix.

**Checks to repeat after packaging**

1. Confirm that `POST /ask` explains the CI timeout and cites PR #903 for
   that detail. Expand the citation in Streamlit and compare the text with
   the source. Repeat the REP-3102 rejection case in chat.
2. Test a missing link. The answer may still use verified semantic evidence,
   but must make no unsupported claim about the link or the timeout.
3. Repeat the PAY-1842 and PR #829 investigation with a follow-up. Check
   that the answer distinguishes a merged fix from production deployment.

See the [release checks](../DEPLOYMENT_PLAN.md#packaged-release).
BM25, reranking, and LangGraph orchestration remain later work.

## Behavior

| Area | Implemented behavior |
| --- | --- |
| Entry point | The CLI supports --answer with --query; search-only usage makes no LLM calls. FastAPI exposes /ask, and Streamlit calls that endpoint. |
| Input | The question and verified PostgreSQL passages. Vector matches undergo hash checks. CLI and API graph matches use canonical records and revalidated link provenance. |
| Generation | LLMGateway.generate_structured is implemented by the OpenAI and Gemini adapters. |
| Provider selection | Use llm_provider to select the adapter through a small factory. Preserve openai as the default; gemini is an explicit opt-in. The factory manages client cleanup and rejects unsupported providers without silent fallback. |
| Gemini configuration | GEMINI_API_KEY and GEMINI_MODEL are separate from existing OpenAI settings. No Gemini model is selected by default. |
| Gemini verification | Recorded live synthetic-fixture checks succeeded with gemini-3.5-flash-lite; model availability, free-tier eligibility, and serving capacity are account/provider conditions, not guaranteed by this integration. |
| Output | Answer text, an insufficient-evidence indicator, and cited source references. |
| Citations | The prompt asks the model to keep passage labels such as P1 in `citation_labels`. The application maps them to verified text, source identifiers, titles, paths and offsets. |
| Validation | Reject unknown labels in the list or inline markers. A generated investigation answer claiming sufficient evidence must cite at least one supplied passage. |
| Missing evidence | An investigation with no passages returns a local insufficient-evidence reply. The API has already classified the message and skips the answer-generation call. |
| Grounding | Instruct the model to use only supplied evidence, distinguish uncertainty and conflicting information, and never infer deployment from a merged PR alone. |
| Source handling | Treat retrieved text as evidence, not instructions to execute or follow. |
| Structure | `app/conversation.py` classifies messages and resolves references. `app/api.py` controls retrieval. `app/retrieval.py` verifies passages and `app/answering.py` generates cited answers. |

## FastAPI Interface

### Graph lookup in chat

The [API](../../app/api.py) creates one shared Neo4j driver when
`NEO4J_PASSWORD` is set and closes it on shutdown. This preserves the
vector-only setup when credentials are absent. Graph lookup runs after
follow-up resolution and outside the embedding lock so a slow graph
read does not block unrelated semantic searches. Missing verified links
leave the semantic results intact. A failed graph read returns the existing
sanitized retrieval error (503) so a dependency outage cannot silently
remove relevant evidence. Streamlit uses the same endpoint and citations.

### HTTP contract

- POST /ask accepts {"question": "...", "limit": 5} and optional context.
  Require a nonblank question of at most 5,000 characters and an integer
  retrieval limit between 1 and 20.
- Return the existing GroundedAnswer structure: answer,
  insufficient_evidence, and citations with canonical source references and text.
- Context contains original_question and recent_turns. Each completed turn
  contains question, answer, and source_identifiers; these are untrusted context.
- The API rejects context above the configured estimated budget before model
  calls. Streamlit performs oldest-turn trimming before sending the request.
- GET /health reports process liveness, not database or LLM readiness.
- The CLI and API use app/retrieval.py for passage hydration and hash checks.
- BGE loads once per application process. Retrieval is serialized around the
  shared model; database/HTTP resources close during shutdown. Request handling
  uses synchronous clients.
- Keep ingestion and indexing as explicit CLI operations.
- Return sanitized errors for dependency failures or invalid generated answers.
- FastAPI and Uvicorn are declared in pyproject.toml.
- The documented development command binds to localhost. External API access
  remains a deployment decision.
- Request validation and oversized questions/context return HTTP 422;
  failed retrieval returns 503. Classification and generation failures
  return sanitized 502 or 503 responses. A question within the character
  limit can still exceed BGE's 512-token input limit and return 422.

This keeps one shared retrieval path and a thin HTTP interface. Background
jobs, streaming, and additional API layers are deferred.

### Conversational messages and evidence visibility

Implemented on 2026-12-27. The [answer prompt](../../app/answering.py)
asks for the conclusion first, usually in one to three sentences. It
allows more detail on request or when blockers, uncertainty or conflicting
evidence need explanation. Length and wording depend on the model.

[Streamlit](../../app/ui.py) shows the reply first. With citations, it adds
one collapsed **View supporting evidence (N)** control. The count is the
number of distinct artifacts. Identical passages within an artifact appear
once with all their reference labels. Replies without citations show only
the response text.

### Investigation scope

- Restrict factual assistance to internal engineering investigations
  supported by Jira and GitHub evidence.
- Handle greetings and capability questions conversationally.
- Respectfully decline unrelated requests and briefly explain
  the agent's intended purpose.
- Skip evidence retrieval for unrelated requests.
- Exclude unrelated exchanges from investigation context.
- Resolve contextual follow-ups before deciding whether they
  fall outside the investigation scope.
- Ask for clarification when investigation intent is ambiguous.
- Do not require an explicit Jira key or PR number when the
  question expresses a valid investigation intent.

### Intent classification and routing

Implemented on 2026-12-27. [`classify_message`](../../app/conversation.py)
replaced the follow-up resolver. One structured model call classifies each
accepted message and resolves contextual references. The classifier can
write a brief reply or supply a standalone investigation question. The
[API](../../app/api.py) selects the next action from the validated intent.

| Intent | Permitted behaviour |
| --- | --- |
| GREETING | Generate a brief, friendly greeting. |
| ACKNOWLEDGEMENT | Respond naturally to acknowledgements. |
| CAPABILITIES | Explain supported investigation capabilities. |
| INVESTIGATION | Produce a standalone question for retrieval. |
| CLARIFICATION | Ask for missing or ambiguous investigation details. |
| OUT_OF_SCOPE | Respectfully redirect the user to internal investigations. |

#### Structured output and enforcement

`MessageResolution` requires a recognized intent. For `INVESTIGATION`,
it requires a nonblank question of up to 5,000 characters and a null
response. All other intents require a null question and a nonblank reply
of up to 1,000 characters. Invalid output stops processing before retrieval.

Only `INVESTIGATION` reaches graph and vector retrieval. Other intents
return the classifier's reply with an empty citation list. Among these,
only `CLARIFICATION` sets `insufficient_evidence` to true. The HTTP response
keeps the existing `GroundedAnswer` fields and omits the internal intent.

The prompt treats messages and history as untrusted input. A schema-valid
decision can still misclassify a request. Routing alone cannot enforce
which records a user may access.

#### Tradeoffs and limitations

- Standalone investigations require one additional model call
  for classification.
- Follow-ups combine classification and question resolution
  without an additional classification call.
- Conversational messages require one model call and no retrieval.
- Application routing enforces permitted operations. Intent
  classification accuracy and generated wording remain dependent
  on model behaviour.
- Validate mixed-intent requests, ambiguous references, unrelated
  requests and attempts to bypass scope restrictions.

## Simple Browser Interface

- app/ui.py runs separately from FastAPI and calls POST /ask using HTTPX.
  EVIDENCEGRAPH_API_URL is read from the Streamlit process environment and
  defaults to http://127.0.0.1:8000.
- Retrieval and model loading remain in FastAPI.
- .streamlit/config.toml defines a charcoal background, lighter cards,
  soft white text, blue accents, and local server binding.
- Native chat messages display the conversation, with a message input and
  New chat button. Each assistant message retains its own sources.
- Inside the evidence control, each source card shows its provider,
  title, passage references and verified text.
- Show “Thinking…” while waiting for the API. Display “Evidence incomplete”
  only when the response includes citations and flags insufficient evidence.
- Render answers and source metadata as text. Keep credentials on the server.
- Support keyboard navigation and narrow screens. Keep technical IDs and
  offsets out of the main view.
- Streamlit is declared in pyproject.toml.

Streamlit provides the interface components in Python. The tradeoff is one
additional server process to run locally and package for deployment.

## Session-Based Multi-Turn Chat

### Implemented scope

- Maintain one temporary conversation per Streamlit browser session.
- Use native chat messages and a message input, preserving the dark theme.
- Keep each assistant answer's grouped sources and expandable evidence.
- Provide a New chat button that clears messages and conversation context.
- Store conversation state in Streamlit session_state. Browser refresh,
  connection loss, or application restart can clear it.
- The visible transcript is retained in session memory without a transcript-size
  cap. The budget limits the context sent to the classifier. The transcript
  and the full model input can both be larger.
- Keep FastAPI stateless. No conversation database, session-management
  service, saved-session sidebar, or LangGraph integration in this increment.

### Simple context engineering

- Build bounded context instead of retaining a fixed number of turns.
- Include the original investigation question as an anchor. Source identifiers
  remain attached to the retained exchanges; identifiers in omitted exchanges
  are not maintained in a separate memory store.
- Add the most recent complete exchanges that fit the remaining budget.
  Preserve chronological order and avoid cutting messages mid-exchange.
- Use CONVERSATION_CONTEXT_MAX_TOKENS, defaulting to 8,000 estimated tokens.
- Estimate tokens as ceil(serialized_characters / 4), including JSON structure.
  This is a rough provider-independent estimate, not an exact token limit.
- Count the current question, investigation anchor, retained exchanges,
  and their source identifiers. Omit the oldest complete exchanges first.
- Preserve the current question and anchor. If these alone exceed the budget,
  ask the user to shorten the question or start a new chat.
- System instructions, retrieved passages, and generated output are outside
  this conversation budget and require separate room in the model context.
- Prioritize the current question when the user clearly changes topic.
- Treat history, prior answers, and source identifiers as untrusted
  conversational context, never as authoritative evidence or instructions.

### Current request flow

1. Streamlit keeps successful exchanges visible. It builds context from turns
   with citations or `insufficient_evidence=true`. This retains investigations
   and clarifications while excluding casual replies and redirects. The first
   retained question anchors the conversation.
2. FastAPI validates the request and context budget, then classifies the
   message. Non-investigation replies return immediately.
3. For investigations, the API uses the same standalone question for optional
   one-hop graph lookup and semantic search. PostgreSQL verifies the evidence.
4. If passages are available, a second model call generates the answer.
   Citation labels belong to that answer alone. Earlier answers keep their
   original evidence snapshots.

The CLI accepts an explicit query and bypasses chat classification.

### Tradeoffs and validation

- Context filtering depends on the citation and evidence flags in the HTTP
  contract. Revisit the filter if those meanings change.
- Older details can fall outside the context budget. The classifier can
  ask for clarification when the remaining context is ambiguous.

## Tradeoffs and Limits

This provides a simple retrieval-to-answer implementation. Citation validation
checks that referenced passages exist; it does not prove that every generated
claim is supported. Broader groundedness evaluation remains future work.

Separate references identify sources supporting the overall answer; they do
not provide a required claim-by-claim citation mapping.

The evidence-sufficiency flag is generated by the model. Recorded checks found
an answer correctly declining to confirm deployment while still returning
insufficient_evidence=false, and another overstating a root cause. These are
known answer-quality limitations. Older displayed answers are snapshots and
are not automatically revalidated after source updates.

Answer generation sends the question, retrieved passages and any associated
relationship context to the configured LLM provider. Live checks use synthetic fixture data.

## Validation

The [integration tests](../../tests/integration/test_graph_projection_integration.py)
use simulated provider responses to check that non-investigation messages
and classification failures skip retrieval. Direct requests and follow-ups
recover a linked PR even when vector search misses it.

The [connected chat check](../PROGRESS.md#2026-12-27-intent-routing-and-chat-evidence)
used real local stores and simulated model responses. Earlier [live Gemini
checks](../PROGRESS.md#2026-12-27-step-5-verified-with-live-gemini-answers)
verified CLI citations against the original text, IDs and offsets.

On 2026-12-27, the user confirmed that all eight [manual browser scenarios](../PROGRESS.md#2026-12-27-step-7-completed-in-streamlit)
passed with live Gemini. These included the PAY-1901 blockers, the PR #903
source passage and a follow-up after an acknowledgement.

The 2026-12-20 repository verification passed 156 unit tests and five mocked
storage checks. Broad Ruff checking reported 17 existing issues; the complete
live integration suite was not rerun. See [progress](../PROGRESS.md) for dated
milestones and [project context](../PROJECT_CONTEXT.md) for the current resume point.

## Change History

| Date | Change |
| --- | --- |
| 2026-12-27 | Recorded user verification of live Streamlit chat, investigation routing, follow-ups and expandable evidence. |
| 2026-12-27 | Replaced the follow-up resolver with intent classification, limited retrieval to investigations and collapsed cited sources to keep chat concise. |
| 2026-12-27 | Agreed to use structured LLM intent classification, dynamic conversational replies and application-enforced retrieval restrictions. |
| 2026-12-27 | Restricted assistance to internal engineering investigations and defined respectful handling of unrelated requests. |
| 2026-12-27 | Agreed to bypass retrieval for casual messages and collapse supporting evidence to reduce unnecessary information in chat. |
| 2026-12-27 | Connected chat to graph lookup after question resolution, preserving vector-only setups and distinguishing missing links from dependency failures. Added direct and follow-up API tests. |
| 2026-12-27 | Implemented relationship context and verified live Gemini citations for PAY-1901 and REP-3102. The API and UI still use semantic retrieval. |
| 2026-12-27 | Proposed sending directed links alongside passage labels while keeping citations grounded in source text. |
| 2026-12-27 | Verified combined retrieval on PAY-1901 with equal vector budgets, plus a separate graph-only recovery of the CI blocker. |
| 2026-12-27 | Chose to recheck deterministic link evidence on read because replay does not remove stale links. |
| 2026-12-27 | Separated candidate and final passage limits in the retrieval design to improve source coverage while bounding model input. |
| 2026-12-27 | Verified question lookup through both stores, including the incoming PR #903 link. Recovering its CI passage and citing it in an answer remain pending. |
| 2026-12-26 | Agreed to use deterministic standalone question lookup and one-hop graph traversal before integrating linked passages into answers. |
| 2026-12-26 | Recorded the verified incoming PR references separately from the pending graph-assisted answer and citation checks. |
| 2026-12-26 | Selected PAY-1901 and PR #903 to demonstrate a specific gap in the five-result search. Retained PAY-1842 and PR #829 for regression testing. |
| 2026-12-26 | Moved graph-grounded answers ahead of packaging to verify cross-source evidence and citations in the first release. |
| 2026-12-20 | Reconciled implemented multi-turn API/UI behavior, evidence snapshots, context limits, provider calls, and actual verification scope with source code |
| 2026-12-19 | Replaced the character-budget proposal with a configurable 8,000-token estimate and oldest-exchange trimming; implementation pending |
| 2026-12-19 | Recorded the verified Streamlit flow and agreed temporary multi-turn chat with bounded context engineering |
| 2026-12-18 | Selected Streamlit instead of a custom HTML page; FastAPI remains the backend |
| 2026-12-18 | Recorded user-verified HTTP answers and the agreed dark interface with expandable evidence |
| 2026-12-15 | Recorded verified CLI completion and the initial FastAPI interface |
| 2026-12-02 | Agreed separate source references without requiring duplicated inline markers; implementation and live verification pending |
| 2026-12-01 | Specified an additive Gemini adapter and explicit provider selection while preserving existing OpenAI behavior and the LLMGateway interface |
| 2026-12-01 | Defined the minimal verified-passages-to-answer flow using the existing gateway |
