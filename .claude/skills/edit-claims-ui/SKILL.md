---
name: edit-claims-ui
description: Use before changing app_ui.py or pages/ (Streamlit): role selector, search/Q&A, claim detail, audit viewer, ingestion status.
---

## Layout
`app_ui.py` = search/Q&A. `pages/1_Claim_Detail.py`, `2_Audit_Log.py`, `3_Ingestion_Status.py` are auto-discovered by Streamlit. Shared sidebar/cached service in `src/ui_common.py`.

## Rules
- Presentation only. No redaction, RBAC or audit logic in pages: call `ClaimsService` and render what it returns.
- Every page calls `sidebar()` (role + user) and `require_data()` where data is needed. The role selector is a demo stand-in for SSO; do not build auth unasked.
- Escape `$` with `ui_common.esc` before `st.markdown` (amounts are everywhere).
- Never show raw `Claim` objects, raw notes, or log query text. Never put PHI in `st.session_state` keys, URLs or query params.
- After rebuilding the index call `cached_service.clear()`.
- Tests: `tests/test_ui_smoke.py` (AppTest) must stay green; also run `run-ui` and look at each page for each role.
