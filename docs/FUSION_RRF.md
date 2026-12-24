# Fusion comparison: weighted vs RRF (synthetic, seed 0)

> **Stale baseline:** this was measured on the synthetic notes before the #13 fix. The data was regenerated afterward (lexical default: para 0.008, overall 0.752), so the lexical column and every delta below predate it. Re-run `scripts/run_eval.py 5` with `EMBEDDING_PROVIDER=voyage` after rebuilding `dense.npz` to refresh.

- k: 5; claims: 5000; cases: 400; min cosine 0.5 (inert on this data).
- RRF: `1/(k0+rank_lex) + 1/(k0+rank_dense)` over role/filter-allowed rows; rows with lexical score 0 get no lexical term; ties share a rank; the claim-ID boost is applied after fusion, unchanged.
- Eval seeds 0 and 1 produce the SAME `para` cases (all qualifying reason/ICD-10 keys are used), and other kinds only partly differ, so there is no held-out claim here; this is a single-seed comparison.

| mode | id | attrs | member | para | overall | no kind below lexical |
|---|---|---|---|---|---|---|
| lexical | 1.0 | 1.0 | 1.0 | 0.0425 | 0.7606 | yes |
| weighted (w=0.5) | 1.0 | 1.0 | 1.0 | 0.302 | 0.8255 | yes |
| rrf k0=10 | 1.0 | 0.995 | 0.6975 | 0.397 | 0.7724 | no |
| rrf k0=30 | 1.0 | 0.99 | 0.5495 | 0.345 | 0.7211 | no |
| rrf k0=60 | 1.0 | 0.985 | 0.3173 | 0.347 | 0.6623 | no |
| rrf k0=100 | 1.0 | 0.985 | 0.2545 | 0.337 | 0.6441 | no |

Adopt `EMBEDDING_FUSION=rrf` as a default only if a row beats weighted (w=0.5) overall with no kind below lexical; otherwise keep `weighted` and record the result in README limitations.
