---
name: write-compliance-tests
description: Use before adding or changing any test: offline-by-default layout, fixtures, PHI-leak / RBAC / audit-tamper conventions, live-test gating.
---

## Conventions
- Default `pytest` is offline, free, deterministic (synthetic seed, hashing embedder, extractive answerer). `tests/conftest.py` builds a session-scoped 1500-claim corpus.
- Live tests (billed or networked) skip unless their own env var is set: `RUN_LIVE_LLM_TESTS=1` (Anthropic). One env var per external boundary. Never read real credentials in tests.
- One boundary -> one typed exception -> one fallback -> one test: for any new store/LLM/file/search call add a test that forces the failure and asserts the static fallback (see `test_audit_failure_fails_closed`, `test_llm_failure_falls_back`).
- Every new feature ships with tests in the same change. PHI guards need a LEAK test (raw value absent from index, answers, logs) and a false-positive test.
- RBAC changes: extend `tests/test_rbac.py` for all three roles. Audit changes: keep the tamper tests (edit, delete, reorder, garbage).
- Streamlit: `tests/test_ui_smoke.py` uses `AppTest`; set DATA_DIR/AUDIT_LOG_PATH to tmp.
- A test that depends on a measured number states where it was measured (docs/RETRIEVAL_EVAL.md) and leaves margin.

Run: `.venv/bin/python -m pytest`
