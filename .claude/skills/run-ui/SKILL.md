---
name: run-ui
description: Use when asked to start, launch, run, open, or preview this project's Streamlit UI, or to visually check a page as each role. Launch it with the pre-configured claims-ui entry; no manual setup and no asking the user first.
---

## How to start it

Call the preview tool with `{"name": "claims-ui"}`. It is already configured in
`.claude/launch.json` (`.venv/bin/python -m streamlit run app_ui.py`, port 8501)
and opens `http://localhost:8501` in the Browser pane. Don't ask the user
whether to start it; just do it when this skill is invoked. Don't start it with
Bash. If the preview tool can't be used, run
`.venv/bin/python -m streamlit run app_ui.py --server.headless=true` and stop
the process you started when you finish.

One server serves every page (Streamlit's multipage discovery, not a second
launch):

- `/` = `app_ui.py`: search and cited Q&A.
- `/Claim_Detail` = `pages/1_Claim_Detail.py`: one claim, projected for the role.
- `/Audit_Log` = `pages/2_Audit_Log.py`: auditor only.
- `/Ingestion_Status` = `pages/3_Ingestion_Status.py`: counts, stats, data load
  (adjuster only), retention dry run.

If a server is already running on this port, the tool reuses it. Check
`preview_list` first if unsure whether one is already up.

## What to expect once it's open

- **It costs nothing by default.** Answers are extractive and cited, retrieval
  is a local index. `ANSWER_PROVIDER=anthropic` is a billed, explicit opt-in and
  needs `ANTHROPIC_API_KEY` in the server's environment. Don't switch it on
  unasked.
- **Nothing auto-loads `.env`.** This is deliberate. If a key isn't in the
  shell that launched the server, the Anthropic path degrades to the extractive
  answer. That is expected, not a bug. Don't bake `.env` sourcing into
  `launch.json`; if the user wants the live path, ask whether to source `.env`
  for this session.
- **First run has no data:** open Ingestion Status and click "Generate synthetic
  data and build index" as the adjuster, or run `scripts/generate_synthetic.py`
  then `scripts/build_index.py`. A store without an index shows an "index is
  missing" warning, not a crash.
- **The sidebar role is a demo stand-in for SSO.** It persists across pages.
  Check Search, Claim Detail and Audit Log as adjuster, auditor and analyst. The
  analyst must get "Access denied" on the audit log, `[hidden]` names and no
  notes; non-adjusters must be denied on ingestion.
- **The UI writes real local files:** `data/claims.db`, `data/index/` and
  `logs/audit.jsonl` (every search and view appends). Say what changed after a
  session; never revert or delete them yourself.
- **Editing a file under `src/` while the server runs does NOT take effect.**
  The page scripts (`app_ui.py`, `pages/*.py`) re-run on each interaction, but
  the modules they import are cached in `sys.modules`. Stop (`preview_stop`)
  and start the server again after any change under `src/`. Page files
  themselves do re-run.
- **A rebuilt index is picked up without a restart:** `cached_service` is keyed
  on the data files' signature. If the counts look stale, that is a bug to
  report.
