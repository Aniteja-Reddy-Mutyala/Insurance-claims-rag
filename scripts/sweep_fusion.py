"""Sweep EMBEDDING_DENSE_WEIGHT x EMBEDDING_MIN_COSINE. Usage: python scripts/sweep_fusion.py [K]

BILLED but tiny (needs VOYAGE_API_KEY, EMBEDDING_PROVIDER=voyage): it only embeds queries (about 400 per seed,
each embedded once and cached); it never builds chunk vectors, so data/index/dense.npz must already be fresh
(run scripts/run_eval.py or build_index.py with the provider first). Tunes on eval seed 0, then checks the
best setting on held-out seed 1. The best setting is the highest overall with NO kind below lexical.
Writes docs/FUSION_SWEEP.md only; it never changes the defaults or docs/RETRIEVAL_EVAL*.md.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import embeddings, evaluation, ingest  # noqa: E402
from src.errors import EmbeddingUnavailable, RedactionError  # noqa: E402
from src.store import ClaimStore  # noqa: E402
from src.vectorstore import VectorStore  # noqa: E402

DOCS = Path(__file__).resolve().parent.parent / "docs"
WEIGHTS = (0.25, 0.5, 1.0, 2.0, 4.0)
COSINES = (0.0, 0.3, 0.4, 0.5, 0.6)
KINDS = ("id", "attrs", "member", "para", "overall")


def main(k: int) -> int:
    emb = embeddings.get_embedder()
    if emb is None:
        print("Set EMBEDDING_PROVIDER=voyage (and VOYAGE_API_KEY).")
        return 2
    store, vs = ClaimStore(), VectorStore.load(ingest.index_dir())
    vs.load_dense(ingest.index_dir(), emb)
    if vs.dense is None:
        print(f"No fresh dense vectors ({vs.dense_note}). Run scripts/run_eval.py first. Nothing written.")
        return 2
    cache, failed = {}, {"n": 0}
    orig = vs.query_vector

    def cached(q):
        if q not in cache:
            v = orig(q)
            if v is None:  # failure (or dense switched off): never cache it
                failed["n"] += 1
                return None
            cache[q] = v
        return cache[q]

    dense, vs.dense = vs.dense, None
    base = {s: evaluation.run_eval(store, vs, k=k, seed=s) for s in (0, 1)}  # lexical, unwrapped
    vs.dense = dense
    vs.query_vector = cached
    if cached("pre-flight: denied claims for prior authorization") is None:  # fail fast with the real reason
        print(f"ABORT pre-flight: dense query embedding failed: {vs.dense_note or 'dense layer not attached'}; "
              f"dense={'set' if vs.dense is not None else 'None'}, embedder={'set' if vs.embedder is not None else 'None'}.")
        return 1

    rows = []
    for w in WEIGHTS:
        for c in COSINES:
            os.environ["EMBEDDING_DENSE_WEIGHT"], os.environ["EMBEDDING_MIN_COSINE"] = str(w), str(c)
            r = evaluation.run_eval(store, vs, k=k, seed=0)
            ok = all(r[x] >= base[0][x] for x in KINDS if x in base[0])
            rows.append((w, c, r, ok))
            print(f"w={w} cos={c} overall={r['overall']} para={r['para']} no_regress={ok}", flush=True)
    if failed["n"]:
        print(f"ABORT: {failed['n']} query embeddings failed ({vs.dense_note}); nothing written.")
        return 1

    good = [x for x in rows if x[3]]
    best = max(good, key=lambda x: (x[2]["overall"], x[2]["para"])) if good else None
    lines = ["# Fusion sweep (synthetic, 5,000 claims; tuned on seed 0, validated on held-out seed 1)", "",
             f"- k: {k}; lexical baseline seed 0: " + ", ".join(f"{x} {base[0][x]}" for x in KINDS if x in base[0]),
             "", "| weight | min cosine | id | attrs | member | para | overall | no kind below lexical |",
             "|---|---|---|---|---|---|---|---|"]
    for w, c, r, ok in rows:
        lines.append(f"| {w} | {c} | {r['id']} | {r['attrs']} | {r['member']} | {r['para']} | {r['overall']} | {'yes' if ok else 'no'} |")
    if best:
        w, c = best[0], best[1]
        os.environ["EMBEDDING_DENSE_WEIGHT"], os.environ["EMBEDDING_MIN_COSINE"] = str(w), str(c)
        h = evaluation.run_eval(store, vs, k=k, seed=1)
        held_ok = all(h[x] >= base[1][x] for x in KINDS if x in base[1])
        lines += ["", f"Best on seed 0: weight {w}, min cosine {c} (overall {best[2]['overall']}).",
                  f"Held-out seed 1: lexical overall {base[1]['overall']}, para {base[1]['para']}; fused overall {h['overall']}, "
                  f"para {h['para']}; no kind below lexical: {'yes' if held_ok else 'NO'}.",
                  "Adopt a new default only if the held-out check passes and it beats the current 0.5 / 0.5 on both seeds."]
    else:
        lines += ["", "No setting kept every kind at or above lexical; keep the current defaults."]
    (DOCS / "FUSION_SWEEP.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 5))
    except (EmbeddingUnavailable, RedactionError) as e:
        print(f"Sweep aborted ({type(e).__name__}: {e}). Nothing written.")
        sys.exit(2)
