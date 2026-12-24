# Retrieval eval: lexical vs. Voyage fusion (synthetic data)

- model: voyage-3.5-lite, dense weight 0.5, min cosine 0.5
- claims: 5000, chunks: 7997, cases: 400, seed: 0, k: 5

| query kind | lexical | lexical+Voyage | delta |
|---|---|---|---|
| id | 1.0 | 1.0 | +0.0000 |
| attrs | 1.0 | 1.0 | +0.0000 |
| member | 1.0 | 1.0 | +0.0000 |
| para | 0.008 | 0.3113 | +0.3033 |
| overall | 0.752 | 0.8278 | +0.0758 |

Redacted chunk text and redacted queries are sent to Voyage; needs a BAA before real PHI.
Keep the fusion only if overall and every kind are no worse than lexical (CLAUDE.md rule 1).
