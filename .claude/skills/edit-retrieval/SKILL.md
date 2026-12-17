---
name: edit-retrieval
description: Use before changing src/vectorstore.py, src/retriever.py, src/answer.py or the chunking in src/ingest.py: the hashed TF-IDF index, metadata filters, claim-ID boosting, answer generation (extractive default, optional Anthropic), citation validation. Covers the offline/online split, stale index, chunking, scoring and how to measure a change.
---

## Two-stage design: don't blur these

1. **Offline, on demand:** `scripts/build_index.py` (and the Ingestion page) read
   the claim store plus `policies/`, chunk, de-identify and write the index
   (`data/index/vectors.npz` + `meta.jsonl`). Run it whenever claims, policies,
   the chunking or the embedder change. It is not part of app startup.
2. **Online, per query:** `load_service()` only reads the saved files. A query
   does a sparse dot product against the matrix: fast, in memory, no network.
   If anything at import time or in `load_service` makes a network call, stage
   1 leaked into stage 2; that is a bug.

## The index is a cache that can go stale

The saved index must describe exactly the claims and policies currently in the
store. Nothing detects "same count, different content": editing a policy text or
re-ingesting changed claims silently serves old vectors until you rebuild.
Rebuild after any change to `claims.db` contents, `policies/` or chunking. The UI
notices a rebuilt file via `data_signature()`; the rebuild itself is still manual.

## Design

- `VectorStore`: hashed (2^18) sublinear-TF sparse rows with query-time IDF.
  Free, offline, deterministic. Weak on paraphrase (see
  `docs/RETRIEVAL_EVAL.md`, kind `para`). A dense embedder would be a new,
  opt-in, env-gated provider with its own typed `EmbeddingUnavailable` that
  falls back to this one.
- `retriever.retrieve` applies the role's allowed `doc_type`s as a filter BEFORE
  ranking and intersects (never widens) any UI-supplied doc_type. Only keys in
  `ALLOWED_FILTERS` are honoured.
- `answer.generate` never raises. LLM failure, residual PHI or a cited claim ID
  that wasn't retrieved degrades to the extractive answer. Temperature 0. The
  prompt is a hint; `validate_generated` is the guarantee.

## Chunking

Only de-identified text is ever indexed. Chunk per claim and per heading block
of a policy (~700 chars), on sentence boundaries, never mid-sentence; a raw
character slice can silently drop the clause that matters. **Changing the
chunker or its size always requires a rebuild**, and the chunk count changes
(expect a different total, not a bug). Keep any context expansion (neighbouring
chunk, leading chunk) bounded to a fixed small number per hit, never
proportional to document length.

## If you change the scoring metric, recalibrate every threshold

Anything that treats a score as meaningful (a minimum score, a "grounded"
cut-off, claim-ID boost weights) is tuned to the current metric's distribution.
Switching to a dense embedder or a different weighting changes what "relevant"
looks like. Run known-relevant and known-off-topic queries through it and check
where their scores land before trusting an old threshold; change it deliberately
with real queries checked before and after, not by guessing a number.

## Measure

Change retrieval only with before/after numbers from `run-evaluation-suite`
(seed 0, same data). Keep a change only if overall and every kind are no worse;
otherwise revert and record it in the README's "Honest limitations". Never edit
eval cases to raise numbers. A section-level or other tried-and-rejected idea
goes in the README so nobody retries it blindly.

## Testing: fake split, one gated live

- `tests/test_retrieval_and_scale.py`: retrieval machinery (filters, boosting,
  empty-query short-circuit, scale) on the synthetic corpus. Free.
- `tests/test_answer_service_retention_eval.py`: answer fallbacks and service
  plumbing with fakes. The one live test is gated:
  `RUN_LIVE_LLM_TESTS=1 ANTHROPIC_API_KEY=... pytest -k live` (billed).
- Real-relevance assertions on real data are not free tests; keep them out of
  the default suite.
