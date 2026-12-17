"""Retention / purge helper. Dry-run by default; purge removes DB rows AND index vectors."""
from __future__ import annotations

from datetime import date, timedelta

from src import config
from src.store import ClaimStore
from src.vectorstore import VectorStore


def cutoff(today: date | None = None, days: int | None = None) -> str:
    return ((today or date.today()) - timedelta(days=days or config.retention_days())).isoformat()


def expired_claims(store: ClaimStore, today: date | None = None, days: int | None = None) -> list[str]:
    return store.expired_ids(cutoff(today, days))


def purge(store: ClaimStore, vs: VectorStore | None = None, today: date | None = None,
          days: int | None = None, dry_run: bool = True) -> dict:
    """Returns counts and ids only (no PHI). Caller is responsible for writing the audit entry."""
    ids = expired_claims(store, today, days)
    result = {"cutoff": cutoff(today, days), "expired": len(ids), "deleted": 0, "vectors_removed": 0,
              "dry_run": dry_run, "claim_ids": ids}
    if dry_run or not ids:
        return result
    result["deleted"] = store.delete(ids)
    if vs is not None:
        result["vectors_removed"] = vs.remove_claims(set(ids))
    return result
