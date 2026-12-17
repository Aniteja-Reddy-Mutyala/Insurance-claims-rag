"""Hard suite, lexical vs. opt-in Voyage weighted fusion. Usage: python scripts/run_hard_voyage.py [K]

BILLED but tiny (needs VOYAGE_API_KEY, EMBEDDING_PROVIDER=voyage): it only embeds QUERIES, each distinct query
once (cached); it never builds chunk vectors, so data/index/dense.npz must already be fresh (exit 2 otherwise;
build it with scripts/run_eval.py or build_index.py under the provider first). Runs src/evaluation_hard.py on
both splits (seed 0, n_per_kind 100, same cases as docs/RETRIEVAL_EVAL_HARD.md) with the CURRENT fusion
defaults (it never changes them), lexical first (dense off, before the cache wrapper), then fused.
Aborts (exit 1, nothing written) if the pre-flight embedding or any query embedding failed.
Writes docs/RETRIEVAL_EVAL_HARD_VOYAGE.md only; never docs/RETRIEVAL_EVAL*.md's other files.
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import audit, config, embeddings, evaluation_hard as eh, ingest  # noqa: E402
from src.errors import EmbeddingUnavailable, RedactionError  # noqa: E402
from src.service import ClaimsService  # noqa: E402
from src.store import ClaimStore  # noqa: E402
from src.vectorstore import VectorStore  # noqa: E402

DOCS = Path(__file__).resolve().parent.parent / "docs"
OUT_NAME = "RETRIEVAL_EVAL_HARD_VOYAGE.md"
PREFLIGHT_QUERY = "pre-flight: denied claims for prior authorization"
METRICS = (("recall", "recall@{k}"), ("mrr", "MRR"), ("ndcg", "nDCG@{k}"))


def _run(store, vs, k, n_per_kind, seed):
    with tempfile.TemporaryDirectory() as td:
        svc = ClaimsService(store, vs, audit.AuditLog(Path(td) / "audit.jsonl"))
        return eh.run_hard_eval(store, vs, k=k, n_per_kind=n_per_kind, seed=seed, service=svc)


def main(k: int = 5, n_per_kind: int = 100, seed: int = 0) -> int:
    emb = embeddings.get_embedder()
    if emb is None:
        print("Set EMBEDDING_PROVIDER=voyage (and VOYAGE_API_KEY). Nothing written.")
        return 2
    store, vs = ClaimStore(), VectorStore.load(ingest.index_dir())
    vs.load_dense(ingest.index_dir(), emb)
    if vs.dense is None:
        print(f"No fresh dense vectors ({vs.dense_note}). Build them first with scripts/run_eval.py; "
              "this script never builds chunk vectors. Nothing written.")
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
    base = _run(store, vs, k, n_per_kind, seed)  # lexical, BEFORE the cache wrapper is installed
    vs.dense = dense
    vs.query_vector = cached
    if cached(PREFLIGHT_QUERY) is None:
        print(f"ABORT pre-flight: dense query embedding failed: {vs.dense_note or 'dense layer not attached'}; "
              f"dense={'set' if vs.dense is not None else 'None'}, embedder={'set' if vs.embedder is not None else 'None'}.")
        return 1
    fused = _run(store, vs, k, n_per_kind, seed)
    if failed["n"]:
        print(f"ABORT: {failed['n']} query embeddings failed ({vs.dense_note}); nothing written.")
        return 1
    neg_queries = [c["query"] for c in eh.build_hard_cases(store, n_per_kind, seed) if c["kind"] == "negative"]
    neg_dense = sum(q in cache for q in neg_queries)

    w, cos = config.embedding_dense_weight(), config.embedding_min_cosine()
    lines = ["# Hard retrieval eval: lexical vs. Voyage weighted fusion (synthetic data)", "",
             f"- model: {emb.model}, dense weight {w}, min cosine {cos} (current defaults, unchanged)",
             f"- claims: {fused['n_claims']}, chunks: {len(vs)}, cases: {fused['n_cases']}, seed: {seed}, k: {k}, "
             f"n_per_kind: {n_per_kind}; distinct queries embedded (billed): {len(cache)}",
             "- Same cases as docs/RETRIEVAL_EVAL_HARD.md. Sub-kind counts are small (about 10 each), so trust the per-kind "
             "and per-split totals, not individual sub-kind rows.", ""]
    head = ["| split | kind | n | " + " | ".join(f"{lbl.format(k=k)} lex | fused | delta" for _, lbl in METRICS) + " |",
            "|---|---|---|" + "---|---|---|" * len(METRICS)]
    for title, getter in (("Per kind", lambda b: {x: v for x, v in b.items() if x not in ("by_sub", "negative")}),
                          ("Per sub-kind (small n)", lambda b: b["by_sub"])):
        lines += [f"## {title}", ""] + head
        for sp in eh.SPLITS:
            f_rows, b_rows = getter(fused[sp]), getter(base[sp])
            for name, fm in f_rows.items():
                bm = b_rows.get(name)
                if bm is None:
                    continue
                cells = " | ".join(f"{bm[m]} | {fm[m]} | {fm[m] - bm[m]:+.4f}" for m, _ in METRICS)
                lines.append(f"| {sp} | {name} | {fm['n']} | {cells} |")
        lines.append("")
    lines += ["## No kind below lexical (recall, every kind except overall/negative)", "",
              "| split | no kind below lexical | kinds below |", "|---|---|---|"]
    for sp in eh.SPLITS:
        below = [x for x, fm in fused[sp].items() if x not in ("by_sub", "negative", "overall")
                 and fm["recall"] < base[sp][x]["recall"]]
        lines.append(f"| {sp} | {'yes' if not below else 'NO'} | {', '.join(below) or '-'} |")
    lines += ["", "## Negative kind (nonexistent claim ID; ClaimsService.ask incl. not-found guard)", "",
              "| split | n | no claim hit, lexical | no claim hit, fused (ask) | raw retrieve no hit, lexical | raw retrieve no hit, fused |",
              "|---|---|---|---|---|---|"]
    for sp in eh.SPLITS:
        b, f = base[sp]["negative"], fused[sp]["negative"]
        lines.append(f"| {sp} | {f['n']} | {b['no_hit_rate']} | {f['no_hit_rate']} | "
                     f"{b['retriever_no_hit_rate']} | {f['retriever_no_hit_rate']} |")
    lines += ["", f"Dense path exercised on negative queries: {neg_dense}/{len(neg_queries)} had a query vector.",
              "", "Redacted queries are sent to Voyage; needs a BAA before real PHI. Defaults are not changed by this run.",
              "Regenerate: `set -a && source .env && set +a && EMBEDDING_PROVIDER=voyage python scripts/run_hard_voyage.py 5`"]
    (DOCS / OUT_NAME).write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 5))
    except (EmbeddingUnavailable, RedactionError) as e:
        print(f"Aborted ({type(e).__name__}: {e}). Nothing written.")
        sys.exit(2)
