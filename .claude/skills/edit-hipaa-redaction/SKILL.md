---
name: edit-hipaa-redaction
description: Use before changing src/phi.py, src/rbac.py, src/audit.py or src/retention.py: PHI patterns, pseudonym tokens, role field policy, audit hash chain, retention purge.
---

## Non-negotiables (guarantees live in code)
- Redaction, access control and audit are fail CLOSED: `redact_text` raises `RedactionError`; `safe_redact` returns `WITHHELD`; unknown role raises `AccessDenied`; unknown field is `[hidden]`; if the audit log cannot be written, `get_claim` / `ask` withhold the data.
- Never rely on a prompt to keep PHI out. Every outbound string (answers, index chunks, audit entries) is scanned by `phi.find_phi`.
- Tokens are HMAC(PHI_TOKEN_KEY) so they are stable and non-reversible; the dev default key is guessable (UI warns).
- Audit entries hold user/role/action/claim IDs and a query SHA-256 only. Chain: `hash = sha256(prev + body)`; `verify()` returns the first bad index. Tail truncation is not detectable from the file alone (anchor `head()` externally).
- Retention: `retention.purge` is dry-run by default, deletes DB rows AND index vectors, and returns IDs/counts only.

## Known limit
Free-text names are only caught when known from the record or after a cue (Dr., Patient, Name:). A clinical NER model is the production answer; do not claim more in docs.

## Changing a pattern
Add a positive test in `tests/test_phi.py` and a false-positive guard (codes, amounts, NPI, ICD/CPT must not be flagged: `test_codes_and_amounts_not_flagged`). Rebuild the index and confirm `skipped_phi == 0` on synthetic data.
