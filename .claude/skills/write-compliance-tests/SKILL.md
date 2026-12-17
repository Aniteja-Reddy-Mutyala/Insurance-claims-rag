---
name: write-compliance-tests
description: Use before adding or updating any test, and whenever a new feature (a PHI pattern, role, page, store, script or module) needs coverage to count as done. Covers which test file owns what, the offline-by-default conventions, the three-tier coverage pattern, xfail policy and how to run a subset fast.
---

## Test file ownership: don't duplicate across files

| File | Owns |
|---|---|
| `tests/test_phi.py` | `src/phi.py` patterns and tokens: one positive case per PHI kind, plus false-positive guards (codes, amounts, NPI, ICD/CPT must not be flagged). |
| `tests/test_phi_leak.py` | The end-to-end LEAK guarantee: a raw name, SSN, phone, email, DOB or member ID must be absent from the index, answers, evidence and logs for every role. |
| `tests/test_rbac.py` | `src/rbac.py`: the field policy and doc-type policy for all three roles, unknown role/field fail closed, `ingest` and `view_audit` limits. |
| `tests/test_audit.py` | `src/audit.py`: hash chain, `verify()`, and the tamper cases (edit, delete, reorder, garbage). Keep all of them. |
| `tests/test_store_and_ingest.py` | `src/claims.py`, `src/store.py`, `src/ingest.py`: CSV aliases, NA handling, encryption of the PHI blob, chunking, batch indexing. |
| `tests/test_kaggle_schema.py` | Column mappings for the real Kaggle datasets, using fixtures that mimic the real headers (never the real files). |
| `tests/test_retrieval_and_scale.py` | `vectorstore`/`retriever` machinery (filters, claim-ID boost, role doc-type filter before ranking) and a scale smoke test, on the synthetic corpus. |
| `tests/test_answer_service_retention_eval.py` | `answer`, `service` (never-raise, audit-before-disclosure, `authorize`), `retention` and the eval harness. Holds the one gated live test. |
| `tests/test_ui_smoke.py` | Streamlit `AppTest`: every page renders with and without data, role persistence, ingestion denial, empty query, missing index, cache signature. |

Before writing a new test, check whether an existing parametrized list is the
right place to add one row instead of a new function.

## Offline by default

- Default `pytest` is offline, free and deterministic: seeded synthetic data,
  the hashing embedder, the extractive answerer. `tests/conftest.py` builds a
  session-scoped 1500-claim corpus; reuse its `corpus` fixture.
- **One env var per external boundary for anything billed or networked.** The
  only live test today is `RUN_LIVE_LLM_TESTS=1` (Anthropic), skipped unless
  set. A different boundary (a new embedding API, a Kaggle download) gets its
  own gate; never reuse `RUN_LIVE_LLM_TESTS`, and never add an ungated live
  test. Never read real credentials in a test.
- **Fake the boundary, not the network layer.** A fake answer provider or fake
  embedder with the same interface as the real one, forced to fail to prove the
  fallback. Never use real Kaggle data or a real `.env` in a free test.
- One boundary -> one typed exception -> one fallback -> one test: for any new
  store, LLM, file or search call add a test that forces the failure and asserts
  the static fallback (`test_audit_failure_fails_closed`,
  `test_llm_failure_falls_back`).
- Streamlit tests set `DATA_DIR` and `AUDIT_LOG_PATH` to `tmp_path` so they
  never touch the real data or audit log.

## The three-tier coverage pattern

Every real behavior (a PHI kind, a role rule, a retrieval filter, a page) gets
three tiers:

1. **Clear-cut:** one obviously correct input, asserting the exact output.
2. **Ambiguous** (redaction and retrieval): input that plausibly spans two
   behaviors; assert only that the result is well-formed (valid role, no raw
   PHI, no crash), not a specific answer. Asserting a specific answer overfits
   the test to current quirks.
3. **Edge case:** empty, whitespace-only, punctuation-only, very long, non-English,
   special characters, `k=0`, `k` larger than the corpus, an SSN-like string in
   a query. Assert "doesn't crash, well-formed", not correctness.

A new PHI guard needs a LEAK test and a false-positive test. A new role rule
needs all three roles. A bug fix needs a test that fails on the old code:
confirm it by stashing the fix and running it (`git stash push -- src pages`).

## xfail policy

`xfail(strict=True)` is for a real, root-caused bug you are deliberately not
fixing yet, never a flaky test or placeholder. Strict mode fails loudly when the
bug gets fixed incidentally. The lifecycle is: found, `xfail`'d with a comment
naming the cause, fixed, converted to a real regression test. Never just delete
it.

## Measured numbers in tests

A test that depends on a measured number says where it was measured
(`docs/RETRIEVAL_EVAL.md`) and leaves margin. Relevance assertions on real data
are not free tests.

## Running a subset fast

```bash
.venv/bin/python -m pytest tests/test_rbac.py -v        # one file
.venv/bin/python -m pytest -k "phi and leak"             # by keyword across files
.venv/bin/python -m pytest -q                            # whole suite, offline, free
RUN_LIVE_LLM_TESTS=1 ANTHROPIC_API_KEY=... .venv/bin/python -m pytest -k live   # billed
```

Prefer `-k` over re-reading a whole test file to find a test.
