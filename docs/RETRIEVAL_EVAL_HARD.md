# Hard retrieval eval (synthetic data, offline, lexical hashed TF-IDF only)

- claims: 5000, chunks: 7997, cases: 496, seed: 0, k: 5, n_per_kind: 100
- eval wall time: 4.3s
- `tune` and `heldout` partition the underlying keys (reason x ICD-10, wording, member, claim) by a stable hash,
  so they never share a key; the original suite (RETRIEVAL_EVAL.md) is unchanged and saturated.

| split | kind | n | recall@5 | MRR | nDCG@5 | precision@5 |
|---|---|---|---|---|---|---|
| tune | para_multi | 49 | 0.1102 | 0.1293 | 0.1124 | 0.1102 |
| tune | typo | 50 | 0.5513 | 0.45 | 0.4843 | 0.196 |
| tune | abbrev | 49 | 0.402 | 0.3357 | 0.3598 | 0.3837 |
| tune | mixed | 50 | 0.1917 | 0.335 | 0.1838 | 0.176 |
| tune | overall | 198 | 0.3144 | 0.3133 | 0.2856 | 0.2162 |
| heldout | para_multi | 49 | 0.0408 | 0.0432 | 0.0357 | 0.0408 |
| heldout | typo | 50 | 0.511 | 0.4823 | 0.485 | 0.184 |
| heldout | abbrev | 49 | 0.3105 | 0.2497 | 0.2709 | 0.298 |
| heldout | mixed | 50 | 0.1913 | 0.3347 | 0.1998 | 0.168 |
| heldout | overall | 198 | 0.2643 | 0.2788 | 0.2488 | 0.1727 |

Per sub-kind:

| split | kind | n | recall@5 | MRR | nDCG@5 | precision@5 |
|---|---|---|---|---|---|---|
| tune | para_multi:icd | 33 | 0.1273 | 0.1313 | 0.1264 | 0.1273 |
| tune | para_multi:noicd | 16 | 0.075 | 0.125 | 0.0837 | 0.075 |
| tune | typo:id_intact | 10 | 1.0 | 1.0 | 1.0 | 0.2 |
| tune | typo:id_damaged | 10 | 0.0 | 0.0 | 0.0 | 0.0 |
| tune | typo:attrs | 10 | 1.0 | 0.9 | 0.9262 | 0.3 |
| tune | typo:member_intact | 10 | 0.7567 | 0.35 | 0.4954 | 0.48 |
| tune | typo:member_damaged | 10 | 0.0 | 0.0 | 0.0 | 0.0 |
| tune | abbrev:reason | 33 | 0.5657 | 0.4747 | 0.5155 | 0.5515 |
| tune | abbrev:status | 16 | 0.0646 | 0.049 | 0.0386 | 0.0375 |
| tune | mixed:payer | 34 | 0.2172 | 0.3446 | 0.2003 | 0.1941 |
| tune | mixed:prov | 16 | 0.1375 | 0.3146 | 0.149 | 0.1375 |
| heldout | para_multi:icd | 33 | 0.0303 | 0.0338 | 0.0227 | 0.0303 |
| heldout | para_multi:noicd | 16 | 0.0625 | 0.0625 | 0.0625 | 0.0625 |
| heldout | typo:id_intact | 10 | 1.0 | 1.0 | 1.0 | 0.2 |
| heldout | typo:id_damaged | 10 | 0.0 | 0.0 | 0.0 | 0.0 |
| heldout | typo:attrs | 10 | 1.0 | 1.0 | 1.0 | 0.28 |
| heldout | typo:member_intact | 10 | 0.555 | 0.4117 | 0.4252 | 0.44 |
| heldout | typo:member_damaged | 10 | 0.0 | 0.0 | 0.0 | 0.0 |
| heldout | abbrev:reason | 33 | 0.4121 | 0.3232 | 0.3691 | 0.4121 |
| heldout | abbrev:status | 16 | 0.101 | 0.0979 | 0.0684 | 0.0625 |
| heldout | mixed:payer | 32 | 0.2115 | 0.3953 | 0.2286 | 0.175 |
| heldout | mixed:prov | 18 | 0.1556 | 0.2269 | 0.1487 | 0.1556 |

Negative (claim ID that does not exist; relevant = empty):

| split | n | no claim hit via ClaimsService.ask | no claim hit via raw retrieve |
|---|---|---|---|
| tune | 50 | 1.0 | 0.0 |
| heldout | 50 | 1.0 | 0.0 |

Regenerate: `python scripts/run_eval.py 5 --hard`
