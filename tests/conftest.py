import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import audit, ingest, synthetic  # noqa: E402
from src.claims import iter_claims_csv  # noqa: E402
from src.service import ClaimsService  # noqa: E402
from src.store import ClaimStore  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for k in ("PHI_ENCRYPTION_KEY", "PHI_TOKEN_KEY", "ANSWER_PROVIDER", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)


@pytest.fixture(scope="session")
def corpus(tmp_path_factory):
    """1500 SYNTHETIC claims, raw rows + store + de-identified index + service (session-scoped)."""
    d = tmp_path_factory.mktemp("corpus")
    csv_path = d / "claims.csv"
    synthetic.write_csv(csv_path, n=1500, seed=7)
    store = ClaimStore(d / "claims.db")
    ingest.load_csv(csv_path, store)
    vs, report = ingest.build_index(store)
    log = audit.AuditLog(d / "audit.jsonl")
    return {"dir": d, "csv": csv_path, "store": store, "vs": vs, "report": report, "log": log,
            "claims": list(iter_claims_csv(csv_path)), "service": ClaimsService(store, vs, log)}
