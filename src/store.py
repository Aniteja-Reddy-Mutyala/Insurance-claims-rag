"""SQLite claim store. Direct identifiers live in one `phi` column, optionally Fernet-encrypted.

Encryption at rest: set PHI_ENCRYPTION_KEY (Fernet key). If set but unusable the
store refuses to open (fail closed) rather than silently writing plaintext.
Disk/volume encryption (FileVault, LUKS, EBS) is still required for the rest of the DB.
"""
from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import fields
from pathlib import Path
from typing import Iterable, Iterator

from src import config
from src.claims import Claim, PHI_FIELDS
from src.errors import StoreUnavailable

_SCHEMA = """
CREATE TABLE IF NOT EXISTS claims (
  claim_id TEXT PRIMARY KEY, service_date TEXT, service_year INTEGER, status TEXT, payer TEXT,
  icd10 TEXT, cpt TEXT, provider_id TEXT, provider_name TEXT, denial_reason TEXT,
  billed_amount REAL, allowed_amount REAL, paid_amount REAL, phi TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_status ON claims(status);
CREATE INDEX IF NOT EXISTS idx_date ON claims(service_date);
"""
_PLAIN = [f.name for f in fields(Claim) if f.name not in PHI_FIELDS and f.name != "claim_id"]


class _Codec:
    def __init__(self):
        key = os.environ.get("PHI_ENCRYPTION_KEY")
        self.fernet = None
        if key:
            try:
                from cryptography.fernet import Fernet
                self.fernet = Fernet(key.encode())
            except Exception as e:  # noqa: BLE001 - missing package or bad key -> fail closed
                raise StoreUnavailable(f"PHI_ENCRYPTION_KEY set but unusable: {e}") from e

    def enc(self, obj: dict) -> str:
        raw = json.dumps(obj).encode()
        return ("enc:" + self.fernet.encrypt(raw).decode()) if self.fernet else ("plain:" + raw.decode())

    def dec(self, s: str) -> dict:
        if s.startswith("enc:"):
            if not self.fernet:
                raise StoreUnavailable("encrypted record but PHI_ENCRYPTION_KEY not set")
            return json.loads(self.fernet.decrypt(s[4:].encode()))
        return json.loads(s[6:])


class ClaimStore:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else config.data_dir() / "claims.db"
        self.codec = _Codec()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self._conn() as c:
                c.executescript(_SCHEMA)
        except sqlite3.Error as e:
            raise StoreUnavailable(f"cannot open claim store {self.path}: {e}") from e

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def upsert_many(self, claims: Iterable[Claim], batch: int = 2000) -> int:
        n = 0
        try:
            with self._conn() as c:
                buf = []
                for cl in claims:
                    d = cl.to_dict()
                    buf.append((cl.claim_id, cl.service_date, cl.service_year, cl.status, cl.payer, cl.icd10,
                                cl.cpt, cl.provider_id, cl.provider_name, cl.denial_reason, cl.billed_amount,
                                cl.allowed_amount, cl.paid_amount,
                                self.codec.enc({k: d[k] for k in PHI_FIELDS})))
                    if len(buf) >= batch:
                        n += self._flush(c, buf)
                        buf = []
                if buf:
                    n += self._flush(c, buf)
            return n
        except sqlite3.Error as e:
            raise StoreUnavailable(f"upsert failed: {e}") from e

    @staticmethod
    def _flush(c, buf) -> int:
        c.executemany("INSERT OR REPLACE INTO claims VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", buf)
        return len(buf)

    def _row_to_claim(self, r: sqlite3.Row) -> Claim:
        d = {"claim_id": r["claim_id"]}
        d.update({k: r[k] for k in _PLAIN if k in r.keys()})
        d.update(self.codec.dec(r["phi"]))
        return Claim(**d)

    def get(self, claim_id: str) -> Claim | None:
        try:
            with self._conn() as c:
                c.row_factory = sqlite3.Row
                r = c.execute("SELECT * FROM claims WHERE claim_id=?", (claim_id,)).fetchone()
            return self._row_to_claim(r) if r else None
        except (sqlite3.Error, ValueError, KeyError) as e:
            raise StoreUnavailable(f"read failed: {e}") from e

    def iter_all(self, batch: int = 2000) -> Iterator[Claim]:
        try:
            with self._conn() as c:
                c.row_factory = sqlite3.Row
                cur = c.execute("SELECT * FROM claims ORDER BY claim_id")
                while True:
                    rows = cur.fetchmany(batch)
                    if not rows:
                        break
                    for r in rows:
                        yield self._row_to_claim(r)
        except sqlite3.Error as e:
            raise StoreUnavailable(f"scan failed: {e}") from e

    def count(self) -> int:
        try:
            with self._conn() as c:
                return c.execute("SELECT COUNT(*) FROM claims").fetchone()[0]
        except sqlite3.Error as e:
            raise StoreUnavailable(str(e)) from e

    def stats(self) -> dict:
        """Aggregate, non-PHI statistics."""
        try:
            with self._conn() as c:
                by_status = dict(c.execute("SELECT status, COUNT(*) FROM claims GROUP BY status").fetchall())
                years = c.execute("SELECT MIN(service_year), MAX(service_year) FROM claims").fetchone()
                denial = c.execute("SELECT denial_reason, COUNT(*) FROM claims WHERE denial_reason<>'' "
                                   "GROUP BY denial_reason ORDER BY 2 DESC").fetchall()
            return {"total": sum(by_status.values()), "by_status": by_status,
                    "year_range": list(years), "denial_reasons": dict(denial)}
        except sqlite3.Error as e:
            raise StoreUnavailable(str(e)) from e

    def expired_ids(self, cutoff_iso: str) -> list[str]:
        try:
            with self._conn() as c:
                return [r[0] for r in c.execute(
                    "SELECT claim_id FROM claims WHERE service_date<>'' AND service_date < ?", (cutoff_iso,))]
        except sqlite3.Error as e:
            raise StoreUnavailable(str(e)) from e

    def delete(self, ids: list[str]) -> int:
        try:
            with self._conn() as c:
                for i in range(0, len(ids), 500):
                    part = ids[i:i + 500]
                    c.execute(f"DELETE FROM claims WHERE claim_id IN ({','.join('?' * len(part))})", part)
            return len(ids)
        except sqlite3.Error as e:
            raise StoreUnavailable(str(e)) from e
