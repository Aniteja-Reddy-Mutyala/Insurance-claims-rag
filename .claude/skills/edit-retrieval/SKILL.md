---
name: edit-retrieval
description: Use before changing src/vectorstore.py, src/retriever.py or src/answer.py: the hashed TF-IDF index, metadata filters, claim-ID boosting, answer generation (extractive default, optional Anthropic), citation validation.
---

## Design
- `VectorStore`: hashed (2^18) sublinear-TF sparse rows + query-time IDF; persisted as `vectors.npz` + `meta.jsonl`. Free, offline, deterministic. Weak on paraphrase (see docs/RETRIEVAL_EVAL.md `para`); a dense embedder would be a new, opt-in, env-gated provider with its own typed `EmbeddingUnavailable` fallback to this one.
- `retriever.retrieve` applies the role's allowed `doc_type`s as a filter BEFORE ranking and intersects (never widens) any UI-supplied doc_type. Only keys in `ALLOWED_FILTERS` are honoured.
- `answer.generate` never raises: LLM failure or output that has residual PHI / cites unretrieved claim IDs degrades to the extractive answer. Temperature 0. The prompt is a hint; `validate_generated` is the guarantee.

## Measure
Change retrieval only with before/after numbers: `.venv/bin/python scripts/run_eval.py 5` (seed 0, same data). Keep a change only if overall and every kind are no worse; otherwise revert and record the limitation in README "Honest limitations". Never edit eval cases to raise numbers.
Live LLM test: `RUN_LIVE_LLM_TESTS=1 ANTHROPIC_API_KEY=... pytest tests/test_answer_service_retention_eval.py -k live` (billed).
