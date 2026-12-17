"""Run the retrieval eval. Usage: python scripts/run_eval.py [K]

Default: lexical eval, writes docs/RETRIEVAL_EVAL.md.
EMBEDDING_PROVIDER=voyage (BILLED, needs VOYAGE_API_KEY): embeds the indexed chunks (reusing a fresh
data/index/dense.npz if present, else building and saving it), evaluates lexical vs. fused on the same
cases, prints a per-kind before/after table and writes docs/RETRIEVAL_EVAL_VOYAGE.md. It never touches
docs/RETRIEVAL_EVAL.md. If any query silently fell back to lexical, nothing is written.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import config, embeddings, evaluation, ingest  # noqa: E402
from src.errors import EmbeddingUnavailable, RedactionError  # noqa: E402
from src.store import ClaimStore  # noqa: E402
from src.vectorstore import VectorStore  # noqa: E402

DOCS = Path(__file__).resolve().parent.parent / "docs"
KINDS = ("id", "attrs", "member", "para", "overall")


def _lexical(k, store, vs):
    t = time.time()
    r = evaluation.run_eval(store, vs, k=k)
    lines = ["# Retrieval eval (synthetic data, offline, hashed TF-IDF)", "",
             f"- claims: {r['n_claims']}, chunks: {len(vs)}, cases: {r['n_cases']}, seed: {r['seed']}, k: {r['k']}",
             f"- eval wall time: {time.time() - t:.1f}s", "", "| query kind | recall@k |", "|---|---|"]
    lines += [f"| {kind} | {r[kind]} |" for kind in KINDS if kind in r]
    lines += ["", "Ground truth is derived from structured claim fields; queries use de-identified attributes only.",
              "Regenerate: `python scripts/generate_synthetic.py 5000 && python scripts/build_index.py && python scripts/run_eval.py`"]
    (DOCS / "RETRIEVAL_EVAL.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


def _voyage(k, store, vs, emb):
    d = ingest.index_dir()
    vs.load_dense(d, emb)
    if vs.dense is None:
        print(f"building dense vectors for {len(vs)} chunks with {emb.model} (billed) ...")
        vs.build_dense(emb)
        vs.save(d)
    base_dense, base_emb = vs.dense, vs.embedder
    vs.dense = None
    before = evaluation.run_eval(store, vs, k=k)          # lexical on the same cases
    vs.dense, vs.embedder = base_dense, base_emb
    misses = {"n": 0}
    orig = vs.query_vector

    def counted(q):
        v = orig(q)
        misses["n"] += v is None
        return v
    vs.query_vector = counted
    after = evaluation.run_eval(store, vs, k=k)
    if misses["n"]:
        print(f"ABORT: {misses['n']} queries fell back to lexical ({vs.dense_note}); not writing results.")
        sys.exit(1)
    lines = [f"# Retrieval eval: lexical vs. Voyage fusion (synthetic data)", "",
             f"- model: {emb.model}, dense weight {config.embedding_dense_weight()}, min cosine {config.embedding_min_cosine()}",
             f"- claims: {after['n_claims']}, chunks: {len(vs)}, cases: {after['n_cases']}, seed: {after['seed']}, k: {after['k']}",
             "", "| query kind | lexical | lexical+Voyage | delta |", "|---|---|---|---|"]
    for kind in KINDS:
        if kind in after:
            lines.append(f"| {kind} | {before[kind]} | {after[kind]} | {after[kind] - before[kind]:+.4f} |")
    lines += ["", "Redacted chunk text and redacted queries are sent to Voyage; needs a BAA before real PHI.",
              "Keep the fusion only if overall and every kind are no worse than lexical (CLAUDE.md rule 1)."]
    (DOCS / "RETRIEVAL_EVAL_VOYAGE.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    k = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    store, vs = ClaimStore(), VectorStore.load(ingest.index_dir())
    emb = embeddings.get_embedder()
    if emb is None:
        _lexical(k, store, vs)
    else:
        try:
            _voyage(k, store, vs, emb)
        except (EmbeddingUnavailable, RedactionError) as e:
            print(f"Voyage eval aborted ({type(e).__name__}: {e}). Nothing written.")
            sys.exit(2)
