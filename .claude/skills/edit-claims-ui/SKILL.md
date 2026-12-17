---
name: edit-claims-ui
description: Use before changing app_ui.py or anything under pages/ (Streamlit): the role selector, search and Q&A, claim detail, audit viewer, ingestion status. Covers the presentation-only rule, caching, session state, per-page isolation and how to test a UI change.
---

## Layout

`app_ui.py` is search and cited Q&A. `pages/1_Claim_Detail.py`, `2_Audit_Log.py`
and `3_Ingestion_Status.py` are auto-discovered by Streamlit (any `.py` under
`pages/` next to `app_ui.py`); none of them required changes to `app_ui.py`, and
that should stay true. Shared sidebar and cached service live in
`src/ui_common.py`.

## Presentation only: no business logic here

If you are writing redaction, RBAC, audit, retrieval or prompt logic in a page,
it belongs in `src/` (`edit-hipaa-redaction`, `edit-retrieval`). Call
`ClaimsService` and render what it returns. Pages that perform an action outside
the service (ingestion) must still ask `svc.authorize(user, role, action)`, which
audits denials; never gate by hiding a button alone.

## Every other page keeps its own file: don't fold them in

Keeping each page separate lets it be exercised in isolation per role. Don't
consolidate them into `app_ui.py` because they look redundant, and don't add
page-specific logic to `app_ui.py` "since it's already open".

## Rules

- Every page calls `sidebar()` (role and user) and `require_data()` where data is
  needed. `require_data` distinguishes "no data yet" from "store loaded but index
  missing". The role selector is a demo stand-in for SSO; do not build auth
  unasked.
- **Identity must survive page changes.** Streamlit widgets without a stable
  session key reset when you navigate. `sidebar()` keeps the user and role in
  plain `st.session_state` keys (`identity_user`, `identity_role`) and seeds the
  widgets from them. Don't reintroduce a bare `st.selectbox` for the role.
- Escape `$` with `ui_common.esc` before `st.markdown` (amounts are everywhere).
- Never show raw `Claim` objects, raw notes or log query text. Never put PHI in
  `st.session_state` keys, URLs or query params. Don't show server paths or key
  hygiene to roles that can't ingest.
- An empty required input shows a message (`st.warning`), never a silent no-op.

## Caching: don't rebuild the service per interaction

`cached_service()` wraps `@st.cache_resource` and is keyed on
`service.data_signature()` (mtime and size of `claims.db` and the index files),
so a rebuild from the CLI or another session is picked up without a restart.
Don't revert to an unkeyed cache. After an in-UI rebuild call
`cached_service.clear()`. If you add a setting that changes how the service is
built, fold it into the cache key; don't build a second service inline.

## The toggle story: this UI is free by default

There is no provider selector. Answers are extractive and cited; the Anthropic
path is an env-var opt-in (`ANSWER_PROVIDER=anthropic`) and degrades to the
extractive answer on any failure. Don't describe any mode as free or offline in
UI text without saying the opt-in is billed.

## Server restarts

Editing a file under `src/` while the server runs does NOT take effect: page
scripts re-run, but imported modules are cached. Restart the server
(`preview_stop`, then `preview_start`) after any change under `src/`, as `run-ui`
says. Page files re-run on their own.

## Testing a change

1. `.venv/bin/python -m pytest tests/test_ui_smoke.py` (AppTest) must stay green.
   Add a test per behavior: a page renders with and without data, a denial, a
   persisted role.
2. Then load `run-ui` and look at each page as each role. One or two real
   queries are enough; this UI costs nothing, but don't loop pointlessly.
3. Check rendering the tests can't: the `$` amounts, the evidence expander,
   the audit table (a canvas, so read it with a screenshot) and the sidebar on
   a narrow viewport.
4. For a broader sweep, use `ui-bug-hunt`.
