"""CSV -> data/claims.db (raw, access-controlled) -> data/index (de-identified vectors).

Usage: python scripts/build_index.py [claims.csv ...] [--beneficiary Beneficiary.csv] [--limit N]
Default input: data/claims_synthetic.csv. Use DATA_DIR=<dir> to keep a separate store/index (e.g. for real Kaggle data).
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import audit, claims as claims_mod, config, embeddings, ingest  # noqa: E402
from src.errors import EmbeddingUnavailable, RedactionError  # noqa: E402
from src.store import ClaimStore  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="*", type=Path)
    ap.add_argument("--beneficiary", type=Path, help="Kaggle provider-fraud Beneficiary CSV (joins DOB by BeneID)")
    ap.add_argument("--limit", type=int, default=None, help="max rows per CSV")
    a = ap.parse_args()
    paths = a.csv or [config.data_dir() / "claims_synthetic.csv"]
    t0 = time.time()
    store = ClaimStore()
    n = 0
    dobs = claims_mod.load_beneficiary_dobs(a.beneficiary) if a.beneficiary else {}
    for p in paths:
        n += store.upsert_many(claims_mod.iter_claims_with_dob(p, dobs, a.limit))
    vs, rep = ingest.build_index(store, progress=lambda c: print(f"  indexed {c} claims", end="\r"))
    dense_msg = ""
    emb = embeddings.get_embedder()  # None unless EMBEDDING_PROVIDER=voyage (billed; opt-in)
    if emb is not None:
        try:
            vs.build_dense(emb)
            dense_msg = f"; dense vectors: {len(vs)} x {vs.dense.shape[1]} ({emb.model})"
        except (EmbeddingUnavailable, RedactionError) as e:  # fall back to lexical-only, keep the build
            dense_msg = f"; dense build FAILED ({type(e).__name__}: {e}); lexical-only index saved"
    vs.save(ingest.index_dir())
    audit.AuditLog().append("cli", "system", "ingest", "ok", detail={"files": [p.name for p in paths], "claims": n, "chunks": rep.chunks})
    print(f"\nloaded {n} claims; {rep.chunks} claim chunks + {rep.policy_chunks} policy chunks; "
          f"{len(rep.skipped_phi)} claims skipped by PHI guard; {time.time() - t0:.1f}s{dense_msg}")
