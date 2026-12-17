---
name: run-evaluation-suite
description: Use before measuring retrieval quality or recording numbers in docs/.
---

```bash
.venv/bin/python scripts/generate_synthetic.py 5000   # seed 42
.venv/bin/python scripts/build_index.py
.venv/bin/python scripts/run_eval.py 5                # writes docs/RETRIEVAL_EVAL.md
```
Kinds: `id`, `attrs`, `member` (lexically easy) and `para` (paraphrase, the hard case). Report all four, not just overall. Fixed seed 0; compare before/after on the same data and index; keep a change only if nothing regresses. Real Kaggle data: `DATA_DIR=data/kaggle_run` with a copy of the same commands (do not let run_eval overwrite the docs file with non-synthetic numbers; record those separately). Cost: zero (no LLM, no embeddings API).
