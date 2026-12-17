"""Run the offline retrieval eval and write docs/RETRIEVAL_EVAL.md. Usage: python scripts/run_eval.py [K]"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import evaluation, ingest  # noqa: E402
from src.store import ClaimStore  # noqa: E402
from src.vectorstore import VectorStore  # noqa: E402

if __name__ == "__main__":
    k = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    store, vs = ClaimStore(), VectorStore.load(ingest.index_dir())
    t = time.time()
    r = evaluation.run_eval(store, vs, k=k)
    secs = time.time() - t
    lines = [f"# Retrieval eval (synthetic data, offline, hashed TF-IDF)", "",
             f"- claims: {r['n_claims']}, chunks: {len(vs)}, cases: {r['n_cases']}, seed: {r['seed']}, k: {r['k']}",
             f"- eval wall time: {secs:.1f}s", "", "| query kind | recall@k |", "|---|---|"]
    lines += [f"| {kind} | {r[kind]} |" for kind in ("id", "attrs", "member", "para", "overall") if kind in r]
    lines += ["", "Ground truth is derived from structured claim fields; queries use de-identified attributes only.",
              "Regenerate: `python scripts/generate_synthetic.py 5000 && python scripts/build_index.py && python scripts/run_eval.py`"]
    Path(__file__).resolve().parent.parent.joinpath("docs", "RETRIEVAL_EVAL.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
