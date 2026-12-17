"""Column mapping for the real Kaggle datasets (fixtures mimic their headers; no network)."""
import csv
import importlib.util
from pathlib import Path

import pytest

from src import claims, ingest, phi
from src.errors import DatasetUnavailable


def _write(p, header, rows):
    with p.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)
    return p


def test_enhanced_claims_dataset_mapping(tmp_path):
    p = _write(tmp_path / "e.csv",
               ["ClaimID", "PatientID", "ProviderID", "ClaimAmount", "ClaimDate", "DiagnosisCode", "ProcedureCode",
                "PatientAge", "PatientGender", "ProviderSpecialty", "ClaimStatus"],
               [["c-1", "p-1", "pr-1", "3807.95", "2024-06-07", "yy006", "hd662", "16", "M", "Cardiology", "Denied"],
                ["c-2", "p-2", "pr-2", "10", "2024-06-08", "a1", "b2", "bad", "F", "X", "Approved"]])
    c1, c2 = list(claims.iter_claims_csv(p))
    assert (c1.member_id, c1.billed_amount, c1.status, c1.age, c1.icd10, c1.cpt) == ("p-1", 3807.95, "denied", 16, "yy006", "hd662")
    assert c2.status == "paid" and c2.age is None
    text = ingest.claim_chunks(c1)[0][0]
    assert "age band 10-19" in text and phi.find_phi(text) == []


def test_fraud_dataset_mapping_na_status_and_dob_join(tmp_path):
    ben = _write(tmp_path / "b.csv", ["BeneID", "DOB", "DOD"], [["BENE1", "1943-01-01", "NA"]])
    clm = _write(tmp_path / "i.csv", ["BeneID", "ClaimID", "ClaimStartDt", "Provider", "InscClaimAmtReimbursed",
                                      "ClmDiagnosisCode_1", "ClmProcedureCode_1"],
                 [["BENE1", "CLM46614", "2009-04-12", "PRV55912", "26000", "1970", "NA"],
                  ["BENE1", "CLM2", "2009-05-01", "PRV1", "0", "NA", "NA"]])
    dobs = claims.load_beneficiary_dobs(ben)
    c1, c2 = list(claims.iter_claims_with_dob(clm, dobs))
    assert c1.status == "paid" and c1.paid_amount == 26000 and c1.dob == "1943-01-01" and c1.cpt == ""
    assert c1.age_at_service() == 66 and c2.status == "pending" and c2.icd10 == ""
    assert len(list(claims.iter_claims_with_dob(clm, dobs, limit=1))) == 1


def test_age_only_claim_survives_store_roundtrip(tmp_path):
    from src.store import ClaimStore
    c = claims.Claim(claim_id="C1", member_id="p1", age=47, service_date="2024-01-01")
    st = ClaimStore(tmp_path / "a.db")
    st.upsert_many([c])
    assert st.get("C1").age == 47


def _load_download_module():
    spec = importlib.util.spec_from_file_location("download_data", Path(__file__).parent.parent / "scripts" / "download_data.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def dl(tmp_path, monkeypatch):
    for k in ("KAGGLE_API_TOKEN", "KAGGLE_USERNAME", "KAGGLE_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    return _load_download_module()


def test_download_without_credentials_is_typed_error(dl):
    assert not dl.has_credentials()
    with pytest.raises(DatasetUnavailable) as e:
        dl.download("claims")
    assert "credentials" in str(e.value)


def test_credential_detection_variants_without_reading_secret(dl, tmp_path, monkeypatch):
    (tmp_path / ".kaggle").mkdir()
    tok = tmp_path / ".kaggle" / "access_token"
    tok.write_text("")
    assert not dl.has_credentials()  # empty file is not a credential
    tok.write_text("x" * 20)
    assert dl.has_credentials()
    tok.unlink()
    monkeypatch.setenv("KAGGLE_API_TOKEN", "x")
    assert dl.has_credentials()
    monkeypatch.delenv("KAGGLE_API_TOKEN")
    monkeypatch.setenv("KAGGLE_USERNAME", "u")
    assert not dl.has_credentials()
    monkeypatch.setenv("KAGGLE_KEY", "k")
    assert dl.has_credentials()
