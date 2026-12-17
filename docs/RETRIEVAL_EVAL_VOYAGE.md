# Retrieval eval: lexical vs. Voyage fusion (synthetic data)

- model: voyage-3.5-lite, dense weight 0.5, min cosine 0.5
- claims: 5000, chunks: 7997, cases: 400, seed: 0, k: 5

| query kind | lexical | lexical+Voyage | delta |
|---|---|---|---|
| id | 1.0 | 1.0 | +0.0000 |
| attrs | 1.0 | 1.0 | +0.0000 |
| member | 1.0 | 1.0 | +0.0000 |
| para | 0.0425 | 0.304 | +0.2615 |
| overall | 0.7606 | 0.826 | +0.0654 |

Redacted chunk text and redacted queries are sent to Voyage; needs a BAA before real PHI.
Keep the fusion only if overall and every kind are no worse than lexical (CLAUDE.md rule 1).
