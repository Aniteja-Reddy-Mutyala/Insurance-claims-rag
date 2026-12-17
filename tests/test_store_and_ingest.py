import csv

import pytest

from src import claims, synthetic
from src.errors import IngestError, StoreUnavailable
from src.store import ClaimStore


def test_synthetic_is_deterministic_and_fake():
    a, b = synthetic.generate_rows(50, seed=3), synthetic.generate_rows(50, seed=3)
    assert a == b and a != synthetic.generate_rows(50, seed=4)
    assert all(r["ssn"].startswith("9") for r in a) and all("@example.com" in r["email"] for r in a)
    assert all("555-01" in r["phone"] for r in a)


def test_store_roundtrip(corpus):
    c = corpus["claims"][5]
    assert corpus["store"].get(c.claim_id) == c
    assert corpus["store"].count() == 1500
    assert corpus["store"].get("NOPE") is None
    assert corpus["store"].stats()["total"] == 1500


def test_encryption_at_rest(tmp_path, monkeypatch):
    from cryptography.fernet import Fernet
    monkeypatch.setenv("PHI_ENCRYPTION_KEY", Fernet.generate_key().decode())
    st = ClaimStore(tmp_path / "enc.db")
    c = claims.Claim(claim_id="CLM1", member_name="Zed Zorro", ssn="912-34-5678", service_date="2022-01-01")
    st.upsert_many([c])
    raw = (tmp_path / "enc.db").read_bytes()
    assert b"Zorro" not in raw and b"912-34-5678" not in raw
    assert st.get("CLM1") == c


def test_bad_or_missing_key_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setenv("PHI_ENCRYPTION_KEY", "not-a-fernet-key")
    with pytest.raises(StoreUnavailable):
        ClaimStore(tmp_path / "x.db")


def test_encrypted_rows_unreadable_without_key(tmp_path, monkeypatch):
    from cryptography.fernet import Fernet
    monkeypatch.setenv("PHI_ENCRYPTION_KEY", Fernet.generate_key().decode())
    ClaimStore(tmp_path / "e.db").upsert_many([claims.Claim(claim_id="C1", ssn="912-34-5678")])
    monkeypatch.delenv("PHI_ENCRYPTION_KEY")
    with pytest.raises(StoreUnavailable):
        ClaimStore(tmp_path / "e.db").get("C1")


def test_unopenable_store_raises_typed(tmp_path):
    with pytest.raises(StoreUnavailable):
        ClaimStore(tmp_path)  # a directory, not a db file


def test_kaggle_style_headers_and_normalization(tmp_path):
    p = tmp_path / "k.csv"
    with p.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["BeneID", "ClaimID", "ClaimStartDt", "Provider", "InscClaimAmtReimbursed", "ClmDiagnosisCode_1"])
        w.writerow(["BENE1", "CLM9", "04/05/2009", "PRV55", "$1,200.50", "4019"])
    (c,) = list(claims.iter_claims_csv(p))
    assert (c.claim_id, c.member_id, c.service_date, c.provider_id, c.paid_amount, c.icd10) == \
        ("CLM9", "BENE1", "2009-04-05", "PRV55", 1200.5, "4019")


def test_malformed_inputs_raise_ingest_error(tmp_path):
    with pytest.raises(IngestError):
        list(claims.iter_claims_csv(tmp_path / "missing.csv"))
    p = tmp_path / "bad.csv"
    p.write_text("foo,bar\n1,2\n")
    with pytest.raises(IngestError):
        list(claims.iter_claims_csv(p))
    p.write_text("claim_id,status\n,paid\n")
    with pytest.raises(IngestError):
        list(claims.iter_claims_csv(p))
