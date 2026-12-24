# Hard retrieval eval: lexical vs. Voyage weighted fusion (synthetic data)

- model: voyage-3.5-lite, dense weight 0.5, min cosine 0.5 (current defaults, unchanged)
- claims: 5000, chunks: 7997, cases: 496, seed: 0, k: 5, n_per_kind: 100; distinct queries embedded (billed): 497
- Same cases as docs/RETRIEVAL_EVAL_HARD.md. Sub-kind counts are small (about 10 each), so trust the per-kind and per-split totals, not individual sub-kind rows.

## Per kind

| split | kind | n | recall@5 lex | fused | delta | MRR lex | fused | delta | nDCG@5 lex | fused | delta |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tune | para_multi | 49 | 0.1102 | 0.2735 | +0.1633 | 0.1327 | 0.2684 | +0.1357 | 0.1133 | 0.2464 | +0.1331 |
| tune | typo | 50 | 0.5513 | 0.5883 | +0.0370 | 0.45 | 0.5717 | +0.1217 | 0.4843 | 0.5614 | +0.0771 |
| tune | abbrev | 49 | 0.402 | 0.7146 | +0.3126 | 0.3357 | 0.6622 | +0.3265 | 0.3598 | 0.6571 | +0.2973 |
| tune | mixed | 50 | 0.1867 | 0.621 | +0.4343 | 0.315 | 0.7767 | +0.4617 | 0.1782 | 0.6234 | +0.4452 |
| tune | overall | 198 | 0.3131 | 0.5499 | +0.2368 | 0.3091 | 0.5708 | +0.2617 | 0.2844 | 0.5228 | +0.2384 |
| heldout | para_multi | 49 | 0.0327 | 0.2776 | +0.2449 | 0.0398 | 0.3007 | +0.2609 | 0.0304 | 0.2614 | +0.2310 |
| heldout | typo | 50 | 0.511 | 0.533 | +0.0220 | 0.4823 | 0.5517 | +0.0694 | 0.485 | 0.521 | +0.0360 |
| heldout | abbrev | 49 | 0.3105 | 0.6483 | +0.3378 | 0.2497 | 0.5803 | +0.3306 | 0.2709 | 0.5819 | +0.3110 |
| heldout | mixed | 50 | 0.2053 | 0.6537 | +0.4484 | 0.353 | 0.7623 | +0.4093 | 0.2082 | 0.6313 | +0.4231 |
| heldout | overall | 198 | 0.2658 | 0.5288 | +0.2630 | 0.2826 | 0.5498 | +0.2672 | 0.2496 | 0.4997 | +0.2501 |

## Per sub-kind (small n)

| split | kind | n | recall@5 lex | fused | delta | MRR lex | fused | delta | nDCG@5 lex | fused | delta |
|---|---|---|---|---|---|---|---|---|---|---|---|
| tune | para_multi:icd | 33 | 0.1273 | 0.2424 | +0.1151 | 0.1364 | 0.2687 | +0.1323 | 0.1277 | 0.2289 | +0.1012 |
| tune | para_multi:noicd | 16 | 0.075 | 0.3375 | +0.2625 | 0.125 | 0.2677 | +0.1427 | 0.0837 | 0.2823 | +0.1986 |
| tune | typo:id_intact | 10 | 1.0 | 1.0 | +0.0000 | 1.0 | 1.0 | +0.0000 | 1.0 | 1.0 | +0.0000 |
| tune | typo:id_damaged | 10 | 0.0 | 0.1 | +0.1000 | 0.0 | 0.05 | +0.0500 | 0.0 | 0.0631 | +0.0631 |
| tune | typo:attrs | 10 | 1.0 | 1.0 | +0.0000 | 0.9 | 1.0 | +0.1000 | 0.9262 | 1.0 | +0.0738 |
| tune | typo:member_intact | 10 | 0.7567 | 0.8417 | +0.0850 | 0.35 | 0.8083 | +0.4583 | 0.4954 | 0.744 | +0.2486 |
| tune | typo:member_damaged | 10 | 0.0 | 0.0 | +0.0000 | 0.0 | 0.0 | +0.0000 | 0.0 | 0.0 | +0.0000 |
| tune | abbrev:reason | 33 | 0.5657 | 0.7899 | +0.2242 | 0.4747 | 0.6944 | +0.2197 | 0.5155 | 0.7342 | +0.2187 |
| tune | abbrev:status | 16 | 0.0646 | 0.5594 | +0.4948 | 0.049 | 0.5958 | +0.5468 | 0.0386 | 0.498 | +0.4594 |
| tune | mixed:payer | 34 | 0.2098 | 0.5838 | +0.3740 | 0.3152 | 0.7843 | +0.4691 | 0.1919 | 0.5959 | +0.4040 |
| tune | mixed:prov | 16 | 0.1375 | 0.7 | +0.5625 | 0.3146 | 0.7604 | +0.4458 | 0.149 | 0.6819 | +0.5329 |
| heldout | para_multi:icd | 33 | 0.0182 | 0.2485 | +0.2303 | 0.0288 | 0.2975 | +0.2687 | 0.0149 | 0.2397 | +0.2248 |
| heldout | para_multi:noicd | 16 | 0.0625 | 0.3375 | +0.2750 | 0.0625 | 0.3073 | +0.2448 | 0.0625 | 0.3062 | +0.2437 |
| heldout | typo:id_intact | 10 | 1.0 | 1.0 | +0.0000 | 1.0 | 1.0 | +0.0000 | 1.0 | 1.0 | +0.0000 |
| heldout | typo:id_damaged | 10 | 0.0 | 0.0 | +0.0000 | 0.0 | 0.0 | +0.0000 | 0.0 | 0.0 | +0.0000 |
| heldout | typo:attrs | 10 | 1.0 | 1.0 | +0.0000 | 1.0 | 1.0 | +0.0000 | 1.0 | 1.0 | +0.0000 |
| heldout | typo:member_intact | 10 | 0.555 | 0.645 | +0.0900 | 0.4117 | 0.725 | +0.3133 | 0.4252 | 0.5882 | +0.1630 |
| heldout | typo:member_damaged | 10 | 0.0 | 0.02 | +0.0200 | 0.0 | 0.0333 | +0.0333 | 0.0 | 0.017 | +0.0170 |
| heldout | abbrev:reason | 33 | 0.4121 | 0.6424 | +0.2303 | 0.3232 | 0.5753 | +0.2521 | 0.3691 | 0.5952 | +0.2261 |
| heldout | abbrev:status | 16 | 0.101 | 0.6604 | +0.5594 | 0.0979 | 0.5906 | +0.4927 | 0.0684 | 0.5543 | +0.4859 |
| heldout | mixed:payer | 32 | 0.2333 | 0.5964 | +0.3631 | 0.424 | 0.7172 | +0.2932 | 0.2417 | 0.5647 | +0.3230 |
| heldout | mixed:prov | 18 | 0.1556 | 0.7556 | +0.6000 | 0.2269 | 0.8426 | +0.6157 | 0.1487 | 0.7495 | +0.6008 |

## No kind below lexical (recall, every kind except overall/negative)

| split | no kind below lexical | kinds below |
|---|---|---|
| tune | yes | - |
| heldout | yes | - |

## Negative kind (nonexistent claim ID; ClaimsService.ask incl. not-found guard)

| split | n | no claim hit, lexical | no claim hit, fused (ask) | raw retrieve no hit, lexical | raw retrieve no hit, fused |
|---|---|---|---|---|---|
| tune | 50 | 1.0 | 1.0 | 0.0 | 0.0 |
| heldout | 50 | 1.0 | 1.0 | 0.0 | 0.0 |

Dense path exercised on negative queries: 100/100 had a query vector.

Redacted queries are sent to Voyage; needs a BAA before real PHI. Defaults are not changed by this run.
Regenerate: `set -a && source .env && set +a && EMBEDDING_PROVIDER=voyage python scripts/run_hard_voyage.py 5`
