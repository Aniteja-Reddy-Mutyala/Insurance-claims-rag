"""Retention purge. Dry-run unless --execute. Usage: python scripts/purge_expired.py [--days N] [--execute]"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import audit, ingest, retention  # noqa: E402
from src.store import ClaimStore  # noqa: E402
from src.vectorstore import VectorStore  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=None)
    ap.add_argument("--execute", action="store_true")
    a = ap.parse_args()
    store = ClaimStore()
    vs = VectorStore.load(ingest.index_dir()) if (ingest.index_dir() / "vectors.npz").exists() else None
    r = retention.purge(store, vs, days=a.days, dry_run=not a.execute)
    if a.execute and vs is not None:
        vs.save(ingest.index_dir())
    audit.AuditLog().append("cli", "system", "purge", "dry_run" if r["dry_run"] else "ok",
                            detail={k: r[k] for k in ("cutoff", "expired", "deleted", "vectors_removed")})
    print({k: v for k, v in r.items() if k != "claim_ids"})
