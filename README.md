# Insurance Claims RAG (HIPAA-aware)

A locally-runnable retrieval-augmented system for searching and asking questions over thousands of health-insurance claims, with HIPAA-style safeguards built into the code path: PHI redaction and pseudonymization, minimum-necessary role-based access, a tamper-evident audit log, retention/purge and encryption-at-rest hooks. No cloud services, no GPU and no API keys are needed by default.

> **HIPAA disclaimer.** This is a technical aid, not a legal compliance certification and not legal advice. Using it does not make an organization HIPAA compliant. Use only synthetic or de-identified data unless a business associate agreement (BAA), a risk analysis, SSO, disk encryption, network controls and the rest of your organization's safeguards are in place. The bundled `policies/` texts are plain-language summaries written for this project, not the regulation.

## What it does

Given a question such as *"denied claims where prior authorization was missing"* or a claim ID, the system:

1. **Authorizes** the request by role (adjuster, auditor, analyst). Unknown roles are denied (fail closed).
2. **Retrieves** from a de-identified index, with the role's allowed document types applied as a filter before ranking, plus optional metadata filters (status, payer, year, ICD-10, CPT, denial reason). Claim IDs in the question are boosted.
3. **Answers** with an extractive, cited summary by default (free, offline). Optionally `ANSWER_PROVIDER=anthropic` asks Claude to compose the answer from the retrieved, already de-identified passages; the output is validated in code (no residual PHI patterns, only retrieved claim IDs cited) and falls back to the extractive answer on any problem.
4. **Audits** every search, claim view and audit-log view in an append-only, hash-chained log containing no raw PHI (queries are stored as a SHA-256 only). If the audit write fails, data is withheld.

Claim detail pages project each record through the role's field policy (full, masked, token, redacted, age band, month, hidden).

## Example queries

- *"denied claims prior authorization missing"* (filter Status = denied)
- *"what happened with CLM0000042"*
- *"claims for member [MEMBER_1C1CAA44]"* (pseudonym token, usable by every role)
- *"how long must HIPAA documentation be retained"* (policy documents)
- *"explain the out-of-network denial reason"*

Aggregate questions ("how many claims were denied in 2022") are not answered by retrieval; the Ingestion page shows non-PHI aggregates from the store.

## Dataset

**Always available offline: a synthetic generator** (`src/synthetic.py`, seeded, default seed 42, 5,000 claims). Every person is fake: SSNs use the never-issued 900-999 area range, phones use 555-01xx, emails use example.com. It includes names, DOB, SSN, phone, email, address, member ID, provider, payer, ICD-10/CPT, billed/allowed/paid amounts, status, denial reasons and free-text adjuster notes that embed PHI (to exercise the redactor).

**Kaggle (real files, fetched 2026-12-17; details in [docs/KAGGLE_RUN.md](docs/KAGGLE_RUN.md)):**

| key | slug | content |
|---|---|---|
| `claims` | `leandrenash/enhanced-health-insurance-claims-dataset` | 4,500 claims, ICD/CPT-like codes, amounts, status |
| `fraud` | `rohitrox/healthcare-provider-fraud-detection-analysis` | Medicare-style inpatient/outpatient claims (about 560k in the train files) + beneficiary DOBs |
| `costs` | `mirichoi0218/insurance` | 1,338 rows of age/BMI/charges, no claim ID (not ingestible) |

```bash
# Credentials: any one of KAGGLE_API_TOKEN, ~/.kaggle/access_token, KAGGLE_USERNAME+KAGGLE_KEY, ~/.kaggle/kaggle.json
.venv/bin/pip install kagglehub
.venv/bin/python scripts/download_data.py --list
.venv/bin/python scripts/download_data.py --dataset all      # -> data/kaggle/ (gitignored)
K=data/kaggle/datasets
DATA_DIR=data/kaggle_run .venv/bin/python scripts/build_index.py \
  $K/leandrenash/enhanced-health-insurance-claims-dataset/versions/1/enhanced_health_insurance_claims.csv
F=$K/rohitrox/healthcare-provider-fraud-detection-analysis/versions/1
DATA_DIR=data/kaggle_run .venv/bin/python scripts/build_index.py $F/Train_Inpatientdata-*.csv \
  --beneficiary $F/Train_Beneficiarydata-*.csv --limit 20000
DATA_DIR=data/kaggle_run .venv/bin/streamlit run app_ui.py
```

Without credentials the script exits with a typed `DatasetUnavailable` message (exit code 2) and the synthetic path keeps working. The script only checks that a credential exists; it never prints or reads it. Kaggle datasets can contain real or realistic PHI: use only ones documented as synthetic/de-identified.

## Stack

- Python 3.13, numpy/scipy/scikit-learn (hashed TF-IDF sparse index), pandas, Streamlit, cryptography (optional Fernet), pytest. `anthropic` and `kagglehub` are opt-in extras (`pip install anthropic kagglehub`), not in `requirements.txt` except as noted in `.env.example`.
- **Embeddings:** local hashed (2^18) sublinear TF-IDF over unigrams and bigrams. Free, deterministic, no model download; it is lexical, so paraphrases are its weak spot (measured below).
- **Dense retrieval (opt-in):** `EMBEDDING_PROVIDER=voyage` (`VOYAGE_API_KEY`, `VOYAGE_MODEL`, default `voyage-3.5-lite`; `src/embeddings.py`, urllib only) makes `scripts/build_index.py` also embed the already-redacted chunk text into `data/index/dense.npz` (stamped with a model + content fingerprint). At query time the redacted query is embedded once and fused with the lexical score: `lex/max(lex) + w * minmax(cosine)` over the role/filter-allowed rows (`w` = `EMBEDDING_DENSE_WEIGHT`, default 0.5), so exact claim-ID/member/code matches keep weight 1; chunks with no lexical overlap need cosine >= `EMBEDDING_MIN_COSINE`. Any Voyage failure, missing key, timeout (`EMBEDDING_REQUEST_TIMEOUT`), redaction failure or stale/missing `dense.npz` falls back to the lexical path with a trace note. Measure with `EMBEDDING_PROVIDER=voyage .venv/bin/python scripts/run_eval.py 5` (billed; writes `docs/RETRIEVAL_EVAL_VOYAGE.md`, never `RETRIEVAL_EVAL.md`).
- **Vector store:** scipy sparse matrix + metadata (`data/index/vectors.npz`, `meta.jsonl`), batch ingestion, boolean-mask metadata filters. 19,206 chunks build in about 7 s and answer a filtered query in about 11 ms (measured by `tests/test_retrieval_and_scale.py`).
- **Claim store:** SQLite `data/claims.db`; direct identifiers live in one `phi` blob, Fernet-encrypted when `PHI_ENCRYPTION_KEY` is set (refuses to open if the key is set but unusable). Raw PHI exists only here; the index never contains it.
- **LLM (optional):** Claude via `ANSWER_PROVIDER=anthropic`, default model `claude-haiku-5-5`, temperature 0, timeout `LLM_REQUEST_TIMEOUT`.

### HIPAA control map (what the code does, not a certification)

| Concern | Implementation |
|---|---|
| De-identification (Safe Harbor style) | `src/phi.py`: regexes for SSN, phone, email, dates, member/MRN IDs, addresses, ZIP; field-aware replacement of the record's known name/ID/email values; stable HMAC tokens (`PHI_TOKEN_KEY`); age bands, 90+ aggregated |
| Only de-identified text is indexed | `ingest.chunks_for` + `VectorStore.add` run `phi.assert_clean`; failures are skipped and counted, never indexed |
| Minimum necessary / RBAC | `src/rbac.py` field policy per role; doc types filtered before ranking; unknown role or field denied/hidden |
| Audit controls | `src/audit.py` hash-chained JSONL, flock + fsync, PHI scrub, `verify()` |
| Breach-safe logging | audit stores IDs and query hashes only; tests assert no PHI in the log |
| Output safety | generated answers scanned and citation-checked; failure withholds or falls back |
| Retention | `src/retention.py` + `scripts/purge_expired.py`: default 2,190 days (6 years), dry-run default, removes DB rows and index vectors |
| Encryption at rest | optional Fernet on the PHI blob; use disk/volume encryption for everything else |
| Transmission security | not handled here; terminate TLS in front of Streamlit |

## Running it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# 1. synthetic claims (fake PHI), deterministic
.venv/bin/python scripts/generate_synthetic.py 5000

# 2. load into the claim store and build the de-identified index (~4 s for 5,000 claims)
.venv/bin/python scripts/build_index.py

# 3. web UI (or click "Generate synthetic data and build index" on the Ingestion page)
.venv/bin/streamlit run app_ui.py

# 4. retention dry run / purge, retrieval eval
.venv/bin/python scripts/purge_expired.py [--days N] [--execute]
.venv/bin/python scripts/run_eval.py 5
```

Optional environment (see `.env.example`; source it explicitly, nothing auto-loads it): `PHI_TOKEN_KEY`, `PHI_ENCRYPTION_KEY`, `CLAIM_RETENTION_DAYS`, `ANSWER_PROVIDER=anthropic` + `ANTHROPIC_API_KEY`, `DATA_DIR`, `AUDIT_LOG_PATH`. Set `PHI_TOKEN_KEY` for any real use; the built-in dev key makes tokens guessable.

## Web UI

`app_ui.py` is the main page; `pages/` holds the rest (Streamlit multipage). A sidebar role selector and user ID stand in for SSO.

- **Search** (`app_ui.py`): question, filters, role-limited document types, cited answer, evidence and trace.
- **Claim Detail**: enter a claim ID; see the role's minimum-necessary projection (tokens, masked SSN, `[hidden]`).
- **Audit Log**: auditors only; shows the entries and whether the hash chain verifies.
- **Ingestion Status**: counts, non-PHI aggregates, PHI token key warning, synthetic data build button, retention dry run.

## Testing

```bash
.venv/bin/python -m pytest                      # offline, free: 73 passed, 1 skipped
RUN_LIVE_LLM_TESTS=1 ANTHROPIC_API_KEY=... .venv/bin/python -m pytest -k live   # billed, opt-in
```

Coverage highlights: PHI patterns, tokens, fail-closed paths and false-positive guards (`test_phi.py`); PHI-leak tests over the index, saved files, answers for every role and the audit log (`test_phi_leak.py`); RBAC for all roles including doc-type filter widening (`test_rbac.py`); audit chain edit/delete/reorder/garbage tamper detection and audit-failure fail-closed (`test_audit.py`); encrypted-at-rest store, malformed CSV, Kaggle column mappings and credential detection (`test_store_and_ingest.py`, `test_kaggle_schema.py`); scale (12,000 claims, 19k chunks); extractive/LLM fallback and output rejection, retention purge, recall@k (`test_answer_service_retention_eval.py`); Streamlit `AppTest` smoke for every page.

### Retrieval eval

Recall@5 on the 5,000-claim synthetic set, seed 0, 400 cases ([docs/RETRIEVAL_EVAL.md](docs/RETRIEVAL_EVAL.md)):

| kind | recall@5 |
|---|---|
| id (claim ID in query) | 1.00 |
| attrs (provider + ICD-10 + CPT + status + month) | 1.00 |
| member token | 1.00 |
| para (paraphrased denial reason + ICD-10) | 0.01 |

Measured on the regenerated data (notes now match each claim's status and denial reason, issue #13); overall is 0.752. Before that fix the old notes copied denial wording onto unrelated claims, which inflated lexical paraphrase recall (0.0425, overall 0.7606), so those older numbers are not comparable. The first three are lexically easy. The paraphrase kind is the honest weak spot of a lexical embedder. With the opt-in Voyage fusion, re-measured on the regenerated data (`voyage-3.5-lite`, dense weight 0.5, min cosine 0.5, same cases; [docs/RETRIEVAL_EVAL_VOYAGE.md](docs/RETRIEVAL_EVAL_VOYAGE.md)) nothing regressed and paraphrase improved:

| kind | lexical | lexical + Voyage |
|---|---|---|
| id / attrs / member | 1.00 | 1.00 |
| para | 0.008 | 0.311 |
| overall | 0.752 | 0.828 |

Paraphrase recall is still weak at 0.311. The dense weight and cosine floor were swept on seed 0 ([docs/FUSION_SWEEP.md](docs/FUSION_SWEEP.md), `scripts/sweep_fusion.py`) and the 0.5 / 0.5 defaults were kept (that sweep ran on the old notes and was not repeated): higher weights lifted paraphrase (weight 1.0: 0.5255) but cost member-token recall (0.9955 at 1.0), so a kind fell below lexical. The cosine floor had no effect anywhere in 0.0-0.6. This is synthetic data only. On 24,500 real Kaggle claims the easy kinds scored 0.996 to 1.0 ([docs/KAGGLE_RUN.md](docs/KAGGLE_RUN.md)).

**Hard suite (opt-in; lexical is free, Voyage is billed).** The original suite above is saturated: id, attrs and member are templated from the very fields the index holds (1.00), and `para` uses one fixed paraphrase per reason, so changing the seed changes nothing. `python scripts/run_eval.py 5 --hard` runs `src/evaluation_hard.py` (multi-wording paraphrases, typos, abbreviations, two-constraint queries, nonexistent claim IDs) with recall@k, MRR, nDCG@k and precision@k, on a `tune` / `heldout` split that partitions the underlying keys by a stable hash so they never share a key, and writes [docs/RETRIEVAL_EVAL_HARD.md](docs/RETRIEVAL_EVAL_HARD.md). The original `build_cases`/`run_eval` and their numbers are unchanged. With the opt-in Voyage fusion (same defaults and cases, `scripts/run_hard_voyage.py`, [docs/RETRIEVAL_EVAL_HARD_VOYAGE.md](docs/RETRIEVAL_EVAL_HARD_VOYAGE.md)) no kind fell below lexical on either split. Held-out recall@5:

| kind | lexical | lexical + Voyage |
|---|---|---|
| multi-wording paraphrase | 0.033 | 0.278 |
| typos | 0.511 | 0.533 |
| abbreviations | 0.311 | 0.648 |
| two constraints | 0.205 | 0.654 |
| overall | 0.266 | 0.529 |

Queries with a damaged claim ID or member token still score at or near 0 with either path. For nonexistent claim IDs the "not found" guard returned no claim hit in every case; raw retrieval without the guard always returned one.

## Project layout

```
app_ui.py                 Streamlit search page
pages/                    Claim_Detail, Audit_Log, Ingestion_Status
src/                      phi, rbac, audit, retention, claims, synthetic, store, ingest,
                          vectorstore, retriever, answer, service, evaluation, ui_common, config, errors
scripts/                  generate_synthetic, download_data, build_index, purge_expired, run_eval (--hard)
policies/                 plain-language HIPAA/claims reference texts (indexed as `policy`)
tests/                    pytest suite (offline by default; live tests env-gated)
docs/                     RETRIEVAL_EVAL.md, KAGGLE_RUN.md
data/  logs/              gitignored: claim DB, index, Kaggle files, audit log
.claude/                  settings.json, launch.json, skills/ (see CLAUDE.md)
CLAUDE.md                 conventions and global rules for agents
```

## Honest limitations

- **Not a compliance certification.** No SSO/authentication (the role selector is a demo), no TLS, no per-user data scoping (an adjuster sees any claim, not only assigned ones), no break-glass flow, no BAA tooling.
- **Redaction is regex plus field-awareness.** Free-text names are only caught when known from the record or after a cue ("Dr.", "Patient", "Name:"). Clinical text can still contain unlisted identifiers; a clinical NER model is needed for production. Over-redaction is accepted over under-redaction.
- **Dates:** service date is kept in the claim store and shown in full to adjusters/auditors (month only for analysts); under strict Safe Harbor those are identifiers, so analyst-style views are the closest to it.
- **Answer guards are heuristic.** The not-found, no-context follow-up, restricted-field and identifier-shaped-query notes (`apply_query_guards` in `src/answer.py`) are keyword/regex rules in code. They can miss loose phrasings ("and the one before") and, rarely, fire on odd ones. With `ANSWER_PROVIDER=anthropic` the raw question text is still sent to the model.
- **Lexical retrieval** (the default) is weak on paraphrase (recall@5 0.01 on the paraphrase kind after the notes fix) and unsupported for aggregates. The Voyage dense path is opt-in; on synthetic data it lifts paraphrase recall@5 from 0.01 to 0.31 and overall from 0.75 to 0.83 with no regression on the other kinds (not measured on real data). It sends redacted chunk text and redacted queries to a third party, so it needs a BAA/organization approval before real PHI; query redaction is pattern-based, so a bare name typed into a question is not caught. Reciprocal Rank Fusion was tried as an alternative to the weighted sum and rejected (measured on the old notes): it lifted paraphrase (up to 0.40 at k0=10) but cut member-token recall to 0.25-0.70 and overall to 0.64-0.77, below lexical ([docs/FUSION_RRF.md](docs/FUSION_RRF.md); code reverted). The `EMBEDDING_MIN_COSINE` floor is inert in 0.0-0.6 on this data (see the sweep), so it is untested as a guard against off-topic queries. The Ingestion page rebuilds lexical-only (it deletes a stale `dense.npz`); rebuild dense with `build_index.py`.
- **Fusion sweep validation:** the sweep's "held-out" seed 1 produced the same lexical baseline as seed 0, so it is not an independent validation (the original `para` cases ignore the seed). The hard suite's `tune` / `heldout` split (disjoint keys, seed-dependent wording; `docs/RETRIEVAL_EVAL_HARD.md`) is the way to validate a weight/cosine choice; the sweep itself has not been re-run on it.
- **Audit log:** edits and middle deletions are detected; truncating the tail is not unless `head()` is anchored elsewhere. Single-host file with flock only; not a distributed log.
- **Encryption at rest** covers the PHI blob only when `PHI_ENCRYPTION_KEY` is set; the index (de-identified), claim amounts/codes and the audit log are plaintext files. Key management and rotation are out of scope.
- **Kaggle data:** the provider-fraud files are Medicare-style with ICD-9 codes, no denial reasons and no status column (positive reimbursement is mapped to `paid`); the enhanced claims file uses placeholder codes. Only the first 20,000 inpatient claims were indexed in the recorded run. `Test`/`Train` provider fraud labels are not used.
- **LLM path** was only exercised with stubs; the live Claude call was not run in this build.
- Retention uses service date as the clock and is CLI-driven; the audit log itself is never purged.
