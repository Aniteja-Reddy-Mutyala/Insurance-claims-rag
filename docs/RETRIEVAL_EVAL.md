# Retrieval eval (synthetic data, offline, hashed TF-IDF)

- claims: 5000, chunks: 7997, cases: 400, seed: 0, k: 5
- eval wall time: 2.5s

| query kind | recall@k |
|---|---|
| id | 1.0 |
| attrs | 1.0 |
| member | 1.0 |
| para | 0.0425 |
| overall | 0.7606 |

Ground truth is derived from structured claim fields; queries use de-identified attributes only.
Regenerate: `python scripts/generate_synthetic.py 5000 && python scripts/build_index.py && python scripts/run_eval.py`
