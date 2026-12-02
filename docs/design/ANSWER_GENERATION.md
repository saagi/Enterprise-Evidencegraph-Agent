# Initial Answer Generation

Last updated: 2026-12-02

Status: CLI and provider adapters implemented; separate-reference citation adjustment pending implementation and live verification.

## Scope

Connect verified semantic-search passages to the existing LLM gateway.
Complete the command-line question-to-answer flow before adding agent
orchestration or more retrieval complexity.

## Behavior

| Area | Initial behavior |
| --- | --- |
| Entry point | Add an explicit --answer option requiring --query. Existing search-only usage continues without LLM calls. |
| Input | The question and passages already retrieved from PostgreSQL and hash-verified by semantic_search.py. |
| Generation | Reuse LLMGateway.generate_structured. Preserve the existing OpenAI adapter and configuration; add a Gemini adapter implementing the same contract. |
| Provider selection | Use llm_provider to select the adapter through a small factory. Preserve openai as the default; gemini is an explicit opt-in. The factory manages client cleanup and rejects unsupported providers without silent fallback. |
| Gemini configuration | Add separate Gemini credential and model settings, preserving the meaning and defaults of existing OpenAI settings. |
| Gemini verification | Verify structured output with a model available under the user's free-tier account, using synthetic fixture data. |
| Output | Answer text, an insufficient-evidence indicator, and cited source references. |
| Citations | Assign request-local passage labels such as P1 and P2. The model returns supporting labels in citation_labels; application code resolves them into a separate citations list with original artifact/evidence IDs, paths, and offsets. Inline markers in the answer text are optional. |
| Validation | Reject unknown labels in citation_labels or any inline markers. Inline markers need not duplicate citation_labels. An answer claiming sufficient evidence must include at least one supplied passage in citation_labels. |
| Missing evidence | Return an insufficient-evidence result without calling the LLM when no passages are retrieved. |
| Grounding | Instruct the model to use only supplied evidence, distinguish uncertainty and conflicting information, and never infer deployment from a merged PR alone. |
| Source handling | Treat retrieved text as evidence, not instructions to execute or follow. |
| Structure | One focused answer-generation module, called by the existing command. No new orchestration framework or database schema. |

## Tradeoffs and Limits

This provides a simple retrieval-to-answer implementation. Citation validation
checks that referenced passages exist; it does not prove that every generated
claim is supported. Broader groundedness evaluation remains future work.

Separate references identify sources supporting the overall answer; they do
not provide a required claim-by-claim citation mapping.

Answer generation sends the question and retrieved passages to the configured
LLM provider. Live checks use synthetic fixture data.

## Validation

Use mocked generation to check citation mapping, unknown-label rejection,
and insufficient-evidence behavior. Then run a synthetic fixture question
through the complete command with explicit approval for the live LLM call.

## Change History

| Date | Change |
| --- | --- |
| 2026-12-02 | Agreed separate source references without requiring duplicated inline markers; implementation and live verification pending |
| 2026-12-01 | Specified an additive Gemini adapter and explicit provider selection while preserving existing OpenAI behavior and the LLMGateway interface |
| 2026-12-01 | Defined the minimal verified-passages-to-answer flow using the existing gateway |
