---
name: run-evaluation-suite
description: Use before measuring retrieval quality, running scripts/run_eval.py, recording numbers in docs/, or interpreting an eval result. Covers the pipeline, ground-truth design, controlled before/after measurement, partial-run hazards, and the secrets convention.
---

## What this is, and what it isn't

The eval is a manual quality snapshot, separate from `tests/`. It answers "how
good is retrieval at scale", not "does the code work". It is not part of the
default `pytest` run and has no CI wiring: run it when you change retrieval,
chunking, filters or the embedder, not on every change.

## The pipeline

```bash
.venv/bin/python scripts/generate_synthetic.py 5000   # free, deterministic, seed 42
.venv/bin/python scripts/build_index.py               # free, local index
.venv/bin/python scripts/run_eval.py 5                # recall@5, seed 0; writes docs/RETRIEVAL_EVAL.md
```

Cost is zero: no LLM, no embeddings API. Real Kaggle data uses the same
commands with `DATA_DIR=data/kaggle_run`.

## Kinds: report all of them, not just the overall number

- `id`, `attrs`, `member`: lexically easy; expect about 1.0.
- `para` (paraphrased denial reason): the hard case and the real weakness of the
  hashed TF-IDF index (measured 0.0425 on synthetic data).

An overall number averages away the hard kind. Always report every kind. A
change that lifts overall by improving the easy kinds while `para` regresses is
not an improvement.

## Ground truth: derive it from the data, don't hand-pick

Cases are generated from the claims themselves, so the expected claim ID is
known. Don't narrow a case to match one variant's output, and never edit eval
cases to raise a number. If a case looks wrong, fix the generator and say so.

## This eval is structural, not semantic

Recall@k only checks that the right claim was retrieved. It never reads the
answer for meaning. Citing the right claim is not the same as answering
correctly (the Financial-agents project found 99.9% structural citation accuracy
against only 64.9% semantic correctness on a judged sample). If you ever claim
answer quality, add a judged sample (a different model or provider from the one
that wrote the answers, to avoid self-evaluation bias) and say it was judged.

## Controlled before/after measurement

A single small run is not evidence that a change helped.

1. **Same data, same seed, same index build.** Compare on the same 5,000 claims,
   seed 0. A new random dataset changes the numbers by itself.
2. **Enough cases per kind.** A kind with a handful of cases swings 10-20 points
   on one flip. Use the full case set, not a slice.
3. **Remove generation noise.** If the optional Anthropic provider is involved,
   use temperature 0; the default extractive answerer is already deterministic.
4. **Keep a change only if overall and every kind are no worse.** Otherwise
   revert it and record the limitation in the README's "Honest limitations".
   Re-test with repeated runs; one run is an anecdote.

## Partial runs overwrite results: don't commit them

`run_eval.py` writes `docs/RETRIEVAL_EVAL.md`. A run on non-synthetic data, a
`--limit`ed index or a filtered set overwrites it with numbers that don't
describe the synthetic benchmark. Don't commit that over the real record:
record real-data numbers separately (for example `docs/KAGGLE_RUN.md`) or treat
them as scratch. Check the case count and data source in the file header before
staging.

## Secrets: never echo them

Nothing auto-loads `.env`. Never `cat`, `grep` or `source` a secrets file in a
way whose error path could print a value. Verify a key is set by length only
(`${#VAR}`), never by printing it. Never put a token in a URL, a log, a doc or
this skill. The Kaggle token lives in `~/.kaggle`; never read it, only check the
file exists and is non-empty.

## Running cheaply

Pilot a change on a small index first (`build_index.py --limit N`), then
re-run the full set. Record the numbers with their data source, seed and date.
