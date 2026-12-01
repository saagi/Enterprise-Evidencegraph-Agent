# Initial Answer Generation

Last updated: 2026-12-01

Status: Agreed initial behavior; implementation pending.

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
| Citations | Assign request-local passage labels such as P1 and P2. The model cites those labels; application code resolves them to the original artifact/evidence IDs, paths, and offsets. |
| Validation | Reject unknown citation labels. An answer claiming sufficient evidence must cite at least one supplied passage. |
| Missing evidence | Return an insufficient-evidence result without calling the LLM when no passages are retrieved. |
| Grounding | Instruct the model to use only supplied evidence, distinguish uncertainty and conflicting information, and never infer deployment from a merged PR alone. |
| Source handling | Treat retrieved text as evidence, not instructions to execute or follow. |
| Structure | One focused answer-generation module, called by the existing command. No new orchestration framework or database schema. |

## Tradeoffs and Limits

This provides a simple retrieval-to-answer implementation. Citation validation
checks that referenced passages exist; it does not prove that every generated
claim is supported. Broader groundedness evaluation remains future work.

Answer generation sends the question and retrieved passages to the configured
LLM provider. Live checks use synthetic fixture data.

## Validation

Use mocked generation to check citation mapping, unknown-label rejection,
and insufficient-evidence behavior. Then run a synthetic fixture question
through the complete command with explicit approval for the live LLM call.

## Change History

| Date | Change |
| --- | --- |
| 2026-12-01 | Specified an additive Gemini adapter and explicit provider selection while preserving existing OpenAI behavior and the LLMGateway interface |
| 2026-12-01 | Defined the minimal verified-passages-to-answer flow using the existing gateway |
