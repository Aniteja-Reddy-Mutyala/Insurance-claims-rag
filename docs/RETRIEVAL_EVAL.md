# Retrieval eval (synthetic data, offline, hashed TF-IDF)

- claims: 5000, chunks: 7997, cases: 400, seed: 0, k: 5
- eval wall time: 2.7s

| query kind | recall@k |
|---|---|
| id | 1.0 |
| attrs | 1.0 |
| member | 1.0 |
| para | 0.008 |
| overall | 0.752 |

Ground truth is derived from structured claim fields; queries use de-identified attributes only.
Regenerate: `python scripts/generate_synthetic.py 5000 && python scripts/build_index.py && python scripts/run_eval.py`
