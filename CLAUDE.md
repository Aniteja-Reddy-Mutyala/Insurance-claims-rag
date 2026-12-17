# CLAUDE.md

Guidance for Claude Code (or any agent) working in this repository.

`session-handoff` compacts the conversation into a handoff brief and starts a fresh session with it (fires on "wrap up"/"let's end here"). Nothing it produces gets committed.

## What this project is

A locally-runnable RAG system over thousands of health-insurance claims, built around HIPAA-style controls: PHI redaction and pseudonymization, minimum-necessary role-based access (adjuster, auditor, analyst), a hash-chained audit log, retention/purge, and encryption-at-rest hooks. Retrieval is a local hashed TF-IDF index (free, offline); answers are extractive by default with optional Anthropic Claude (`ANSWER_PROVIDER=anthropic`). UI is Streamlit. See [README.md](README.md) for architecture. This is a technical aid, not a compliance certification.

Modules in `src/`, each independent and testable:

- `phi.py` redaction/tokens/scanner; `rbac.py` roles + field projection; `audit.py` hash-chained log; `retention.py` purge.
- `claims.py` normalized `Claim` + CSV aliases (synthetic and Kaggle); `synthetic.py` seeded fake-PHI generator; `store.py` SQLite claim store (optional Fernet encryption); `ingest.py` chunking + batch indexing.
- `vectorstore.py` sparse index; `retriever.py` role/metadata-filtered retrieval; `answer.py` extractive/Claude answers with output validation; `service.py` `ClaimsService` (`ask`, `get_claim`, `audit_view`), the only entry the UI uses; `evaluation.py` recall@k.
- `app_ui.py` + `pages/` Streamlit; `scripts/` CLIs (generate, download, build index, purge, eval).

Entry points (`ClaimsService.*`, `load_service`, `answer.generate`) never raise. **Memory/accounts/SSO are not implemented**: the UI role selector is a demo stand-in. Don't add auth or persistence as a side effect.

## Running things

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/generate_synthetic.py 5000      # fake PHI, seed 42 -> data/claims_synthetic.csv
.venv/bin/python scripts/build_index.py                  # -> data/claims.db + data/index
.venv/bin/streamlit run app_ui.py                        # or preview_start "claims-ui"
.venv/bin/python -m pytest                               # offline, free
.venv/bin/python scripts/run_eval.py 5                   # recall@5 -> docs/RETRIEVAL_EVAL.md
.venv/bin/python scripts/download_data.py --dataset all  # Kaggle, needs a token (see download-kaggle-data)
.venv/bin/python scripts/purge_expired.py [--execute]    # retention, dry-run by default
RUN_LIVE_LLM_TESTS=1 .venv/bin/python -m pytest -k live  # billed, own env var
```

- Keys live in a project-local `.env` (gitignored); nothing auto-loads it. Never print, log or commit secrets; `~/.kaggle/*` is denied to Read in `.claude/settings.json`.
- Env knobs: `PHI_TOKEN_KEY`, `PHI_ENCRYPTION_KEY`, `CLAIM_RETENTION_DAYS`, `ANSWER_PROVIDER`, `ANTHROPIC_MODEL`, `LLM_REQUEST_TIMEOUT`, `DATA_DIR`, `AUDIT_LOG_PATH`. See `.env.example`.
- Never put real PHI in the repo, tests, logs or prompts. Data files in `data/` are gitignored (except `.gitkeep` / a tiny sample).

## Global rules (apply to every change)

1. **Measure before and after; revert fixes that don't generalize.** Fixed seed (data seed 42, eval seed 0), temperature 0, enough samples. Keep a change only if it beats the baseline in `docs/RETRIEVAL_EVAL.md` and regresses nothing; otherwise revert and document the limitation.
2. **One external boundary -> one typed exception -> one fallback -> one test.** Every LLM, store, index, audit and file call catches its failure and degrades to a static answer. Entry points never raise. Typed errors live in `src/errors.py`.
3. **Guarantees go in code, hints go in prompts.** PHI redaction and access control are enforced in code, never by prompt: prompt, then parse, then validate/repair in code. Compute dates and arithmetic in code; never trust an LLM-produced field the source doesn't support.
4. **Anything that costs money is opt-in.** Live LLM tests have their own env var per boundary; the default is the free local path (hashed TF-IDF + extractive answerer). Decide fail-open vs fail-closed per guard: PHI redaction, access checks, output scanning and audit-before-disclosure fail CLOSED.
5. **Confirm scope before building; don't add features as side effects.** Settle simulation vs real integration first (everything here is local; the identity is simulated), and keep unrelated work out of unrelated changes.

## Load the matching skill before changing an area

`edit-ingestion` (claims/synthetic/ingest/store/download), `edit-retrieval` (vectorstore/retriever/answer), `edit-hipaa-redaction` (phi/rbac/audit/retention), `edit-claims-ui` (app_ui.py, pages/), `write-compliance-tests`, `run-evaluation-suite`, `add-regulation-doc` (policies/), `download-kaggle-data`, `run-ui`, `ui-bug-hunt`, `session-handoff`.

Before touching `src/phi.py`, `src/rbac.py` or `src/audit.py`: run the whole suite, not one file; leak tests span the index, answers and logs.

## Conventions

- **Commits/PRs are the user's alone**: don't commit or push unless asked.
- Small, dependency-light modules (numpy/scipy/sklearn/pandas/streamlit/cryptography), runnable standalone where it makes sense. No heavy framework.
- **Every new feature gets tests in the same change.** Streamlit pages get an `AppTest` smoke test, not full coverage.
- Known limitations (lexical-only retrieval weak on paraphrase, name redaction limited to known/cued names, tail truncation of the audit log undetectable alone, demo identity, aggregates unsupported) live in README.md's "Honest limitations". Don't silently "fix" them without updating it there.
