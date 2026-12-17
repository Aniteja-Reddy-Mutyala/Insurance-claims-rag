# Learnings and Road to Production: Insurance Claims RAG

The short, durable guide for this project. The `daily-learnings` agent
(`.claude/agents/daily-learnings.md`) adds a lesson here only when it is new,
general, costly and backed by evidence; everything else stays in `docs/daily/`.
The sibling project's guide is kept as read-only reference in
`docs/reference-financial-agents/`.

---

## Part 1 — What this project is

A HIPAA-aware RAG system over health-insurance claims: PHI is redacted before
indexing, answers are role-gated (adjuster, auditor, analyst), every access is
written to a hash-chained audit log, and a Streamlit UI sits on top.

---

## Part 2 — The learnings

### A. Data and ingestion

### B. PHI redaction and compliance controls

### C. Retrieval and answers

### D. Access control and audit

### E. UI

### F. Testing and evaluation

### G. Cost and operations

---

## Part 3 — The hardest problems, ranked

(none recorded yet)

---

## Part 4 — Production-readiness gaps

- Role selector is a demo stand-in for SSO with server-side role claims.
- Name redaction needs a clinical NER model for production.
- Audit-log tail truncation is undetectable without an external head-hash anchor.
- Not a HIPAA certification.

---

## Part 5 — Habits worth keeping

See `CLAUDE.md` (the five core habits).
