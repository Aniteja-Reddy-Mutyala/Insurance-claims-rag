---
name: edit-ingestion
description: Use before changing src/claims.py, src/synthetic.py, src/ingest.py, src/store.py or scripts/build_index.py / download_data.py: CSV column aliases, Kaggle mappings, chunking, the SQLite claim store (encryption at rest), batch indexing.
---

## Pipeline
`CSV -> claims.iter_claims_csv (alias-mapped, streamed) -> ClaimStore (SQLite; PHI columns in one blob, Fernet-encrypted when PHI_ENCRYPTION_KEY is set) -> ingest.build_index (redact -> assert_clean -> VectorStore.add, batches of 2000) -> data/index`.

## Rules
- Only de-identified text is embedded or saved in the index. A claim whose chunk fails `phi.assert_clean` is skipped and listed in `IngestReport.skipped_phi` (fail closed). Never "fix" a skip by loosening the scanner; fix the redaction.
- A new dataset = new entries in `claims.ALIASES` (lowercase headers) plus a test in `tests/test_kaggle_schema.py` using a fixture CSV with that dataset's real headers. Treat "NA"/empty as missing; never guess dates (unparseable dates become empty).
- Sources with no status column infer `paid` from a positive reimbursement; say so in README if you add more inference.
- New PHI-bearing Claim field: add it to `claims.PHI_FIELDS` (goes in the encrypted blob), add a mode for every role in `rbac.FIELD_POLICY` (unlisted = hidden), and extend `tests/test_phi_leak.py`.
- Store/file failures raise `StoreUnavailable` / `IngestError`; callers (service, UI) catch them and show a static message.
- Real Kaggle data goes in `data/kaggle/` (gitignored). Use `DATA_DIR=data/kaggle_run` to keep a separate store/index from the synthetic one.
- Re-run the full suite: `.venv/bin/python -m pytest`.
