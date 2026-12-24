# Fusion sweep (synthetic, 5,000 claims; tuned on seed 0, validated on held-out seed 1)

> **Stale baseline:** this was measured on the synthetic notes before the #13 fix. The data was regenerated afterward (lexical default: para 0.008, overall 0.752), so the lexical column and every delta below predate it. Re-run `scripts/run_eval.py 5` with `EMBEDDING_PROVIDER=voyage` after rebuilding `dense.npz` to refresh.

- k: 5; lexical baseline seed 0: id 1.0, attrs 1.0, member 1.0, para 0.0425, overall 0.7606

| weight | min cosine | id | attrs | member | para | overall | no kind below lexical |
|---|---|---|---|---|---|---|---|
| 0.25 | 0.0 | 1.0 | 1.0 | 1.0 | 0.144 | 0.786 | yes |
| 0.25 | 0.3 | 1.0 | 1.0 | 1.0 | 0.144 | 0.786 | yes |
| 0.25 | 0.4 | 1.0 | 1.0 | 1.0 | 0.144 | 0.786 | yes |
| 0.25 | 0.5 | 1.0 | 1.0 | 1.0 | 0.144 | 0.786 | yes |
| 0.25 | 0.6 | 1.0 | 1.0 | 1.0 | 0.144 | 0.786 | yes |
| 0.5 | 0.0 | 1.0 | 1.0 | 1.0 | 0.302 | 0.8255 | yes |
| 0.5 | 0.3 | 1.0 | 1.0 | 1.0 | 0.302 | 0.8255 | yes |
| 0.5 | 0.4 | 1.0 | 1.0 | 1.0 | 0.302 | 0.8255 | yes |
| 0.5 | 0.5 | 1.0 | 1.0 | 1.0 | 0.302 | 0.8255 | yes |
| 0.5 | 0.6 | 1.0 | 1.0 | 1.0 | 0.302 | 0.8255 | yes |
| 1.0 | 0.0 | 1.0 | 1.0 | 0.9955 | 0.5255 | 0.8803 | no |
| 1.0 | 0.3 | 1.0 | 1.0 | 0.9955 | 0.5255 | 0.8803 | no |
| 1.0 | 0.4 | 1.0 | 1.0 | 0.9955 | 0.5255 | 0.8803 | no |
| 1.0 | 0.5 | 1.0 | 1.0 | 0.9955 | 0.5255 | 0.8803 | no |
| 1.0 | 0.6 | 1.0 | 1.0 | 0.9955 | 0.5255 | 0.8803 | no |
| 2.0 | 0.0 | 1.0 | 1.0 | 0.6705 | 0.6625 | 0.8333 | no |
| 2.0 | 0.3 | 1.0 | 1.0 | 0.6705 | 0.6625 | 0.8333 | no |
| 2.0 | 0.4 | 1.0 | 1.0 | 0.6705 | 0.6625 | 0.8333 | no |
| 2.0 | 0.5 | 1.0 | 1.0 | 0.6705 | 0.6625 | 0.8333 | no |
| 2.0 | 0.6 | 1.0 | 1.0 | 0.6705 | 0.6625 | 0.8333 | no |
| 4.0 | 0.0 | 1.0 | 0.99 | 0.2332 | 0.7415 | 0.7412 | no |
| 4.0 | 0.3 | 1.0 | 0.99 | 0.2332 | 0.7415 | 0.7412 | no |
| 4.0 | 0.4 | 1.0 | 0.99 | 0.2332 | 0.7415 | 0.7412 | no |
| 4.0 | 0.5 | 1.0 | 0.99 | 0.2332 | 0.7415 | 0.7412 | no |
| 4.0 | 0.6 | 1.0 | 0.99 | 0.2332 | 0.7415 | 0.7412 | no |

Best on seed 0: weight 0.5, min cosine 0.0 (overall 0.8255).
Held-out seed 1: lexical overall 0.7606, para 0.0425; fused overall 0.826, para 0.304; no kind below lexical: yes.
Adopt a new default only if the held-out check passes and it beats the current 0.5 / 0.5 on both seeds.
