"""Append-only, hash-chained audit log (JSONL). No raw PHI is ever written.

Each entry stores prev-hash + sha256 of its canonical JSON, so editing or
removing any middle entry breaks `verify()`. Truncating the TAIL is not detectable
from the file alone; anchor `head()` externally (documented limitation).
Free-text queries are stored only as a sha256 + length.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import time
from pathlib import Path

from src import config, phi
from src.errors import AuditUnavailable

GENESIS = "0" * 64


def query_fingerprint(q: str) -> dict:
    return {"query_sha256": hashlib.sha256((q or "").encode()).hexdigest()[:16], "query_len": len(q or "")}


def _digest(entry: dict) -> str:
    body = {k: v for k, v in entry.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class AuditLog:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else config.audit_path()

    def _last(self) -> dict | None:
        if not self.path.exists():
            return None
        with self.path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            if size == 0:
                return None
            fh.seek(max(0, size - 65536))
            lines = fh.read().splitlines()
        return json.loads(lines[-1]) if lines else None

    def head(self) -> str:
        last = self._last()
        return last["hash"] if last else GENESIS

    def append(self, user: str, role: str, action: str, outcome: str,
               resources: list[str] | None = None, detail: dict | None = None) -> dict:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a+b") as fh:
                fcntl.flock(fh, fcntl.LOCK_EX)
                try:
                    last = self._last()
                    entry = {
                        "seq": (last["seq"] + 1) if last else 0,
                        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "user": str(user), "role": str(role), "action": action, "outcome": outcome,
                        "resources": list(resources or []), "detail": dict(detail or {}),
                        "prev": last["hash"] if last else GENESIS,
                    }
                    # Breach-safe: if anything in the entry looks like PHI, drop the free-form parts.
                    if phi.find_phi(json.dumps({k: entry[k] for k in ("user", "resources", "detail")})):
                        entry["resources"], entry["detail"] = [], {"scrubbed": True}
                    entry["hash"] = _digest(entry)
                    fh.write((json.dumps(entry, sort_keys=True) + "\n").encode())
                    fh.flush()
                    os.fsync(fh.fileno())
                finally:
                    fcntl.flock(fh, fcntl.LOCK_UN)
            return entry
        except Exception as e:  # noqa: BLE001 - boundary
            raise AuditUnavailable(f"cannot write audit log: {e}") from e

    def read(self, limit: int | None = None) -> list[dict]:
        try:
            if not self.path.exists():
                return []
            rows = [json.loads(l) for l in self.path.read_text().splitlines() if l.strip()]
            return rows[-limit:] if limit else rows
        except (OSError, json.JSONDecodeError) as e:
            raise AuditUnavailable(f"cannot read audit log: {e}") from e

    def verify(self) -> tuple[bool, int | None]:
        """(True, None) if chain intact, else (False, first_bad_seq_index)."""
        try:
            lines = [l for l in self.path.read_text().splitlines() if l.strip()] if self.path.exists() else []
        except OSError:
            return False, 0
        prev = GENESIS
        for i, line in enumerate(lines):
            try:
                e = json.loads(line)
                if e.get("prev") != prev or e.get("seq") != i or e.get("hash") != _digest(e):
                    return False, i
            except (json.JSONDecodeError, TypeError, AttributeError):
                return False, i
            prev = e["hash"]
        return True, None
