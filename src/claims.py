"""Normalized claim record + CSV loader (synthetic or Kaggle, via column aliases)."""
from __future__ import annotations

import csv
from dataclasses import dataclass, asdict, fields
from datetime import date, datetime
from pathlib import Path
from typing import Iterator

from src.errors import IngestError

# Fields that are direct identifiers or free text that may embed them.
PHI_FIELDS = ("age", "member_name", "ssn", "dob", "phone", "email", "address", "member_id", "adjuster_notes")


@dataclass
class Claim:
    claim_id: str
    member_id: str = ""
    member_name: str = ""
    dob: str = ""            # ISO date
    age: int | None = None   # for sources that give age but no DOB
    ssn: str = ""
    phone: str = ""
    email: str = ""
    address: str = ""
    provider_id: str = ""
    provider_name: str = ""
    payer: str = ""
    service_date: str = ""   # ISO date
    icd10: str = ""
    cpt: str = ""
    billed_amount: float = 0.0
    allowed_amount: float = 0.0
    paid_amount: float = 0.0
    status: str = "pending"  # paid | denied | pending
    denial_reason: str = ""
    adjuster_notes: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def service_year(self) -> int | None:
        return _year(self.service_date)

    def age_at_service(self) -> int | None:
        try:
            d = date.fromisoformat(self.dob)
            s = date.fromisoformat(self.service_date)
        except ValueError:
            return self.age if isinstance(self.age, int) else None
        return s.year - d.year - ((s.month, s.day) < (d.month, d.day))


def _year(iso: str) -> int | None:
    try:
        return int(iso[:4])
    except (ValueError, TypeError):
        return None


# Canonical field -> accepted CSV headers (lowercased). Includes the headers of
# the Kaggle "Healthcare Provider Fraud Detection" claim files (BeneID, ClaimID, ...).
ALIASES: dict[str, tuple[str, ...]] = {
    "claim_id": ("claim_id", "claimid", "claim id", "claim_number"),
    "member_id": ("member_id", "beneid", "patient_id", "patientid", "memberid", "subscriber_id"),
    "member_name": ("member_name", "patient_name", "name"),
    "dob": ("dob", "date_of_birth", "birthdate"),
    "age": ("age", "patientage"),
    "ssn": ("ssn",),
    "phone": ("phone", "phone_number"),
    "email": ("email",),
    "address": ("address",),
    "provider_id": ("provider_id", "providerid", "provider", "provider_npi", "npi"),
    "provider_name": ("provider_name",),
    "payer": ("payer", "insurance_provider", "insurer"),
    "service_date": ("service_date", "claimdate", "claimstartdt", "date_of_service", "admission_date"),
    "icd10": ("icd10", "clmdiagnosiscode_1", "diagnosiscode", "diagnosis_code", "diagnosis"),
    "cpt": ("cpt", "clmprocedurecode_1", "procedurecode", "procedure_code", "procedure"),
    "billed_amount": ("billed_amount", "billing_amount", "claimamount", "claim_amount", "charges"),
    "allowed_amount": ("allowed_amount",),
    "paid_amount": ("paid_amount", "inscclaimamtreimbursed", "amount_paid"),
    "status": ("status", "claimstatus", "claim_status"),
    "denial_reason": ("denial_reason", "reason_denied"),
    "adjuster_notes": ("adjuster_notes", "notes", "clinical_notes"),
}
_FLOATS = {"billed_amount", "allowed_amount", "paid_amount"}


def _norm_date(v: str) -> str:
    v = (v or "").strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(v, fmt).date().isoformat()
        except ValueError:
            continue
    return v if not v else ""  # unparseable dates are dropped, not guessed


def _to_float(v: str) -> float:
    try:
        return round(float(str(v).replace("$", "").replace(",", "").strip() or 0), 2)
    except ValueError:
        return 0.0


def _norm_status(s: str) -> str:
    s = (s or "").strip().lower()
    if s in ("paid", "approved", "accepted"):
        return "paid"
    if s in ("denied", "rejected", "declined"):
        return "denied"
    return "pending"


def row_to_claim(row: dict[str, str], line_no: int = 0) -> Claim:
    low = {(k or "").strip().lower(): v for k, v in row.items()}
    data: dict = {}
    for canon, names in ALIASES.items():
        for n in names:
            if n in low and low[n] is not None and low[n].strip().upper() not in ("", "NA", "N/A", "NULL"):
                data[canon] = low[n].strip()
                break
    if not data.get("claim_id"):
        raise IngestError(f"line {line_no}: missing claim_id")
    for k in _FLOATS:
        if k in data:
            data[k] = _to_float(data[k])
    for k in ("dob", "service_date"):
        if k in data:
            data[k] = _norm_date(data[k])
    if "age" in data:
        try:
            data["age"] = int(float(data["age"]))
        except ValueError:
            del data["age"]
    # Sources with no status column (e.g. Medicare-style reimbursement files): a reimbursed claim is paid.
    if "status" not in data and data.get("paid_amount", 0) > 0:
        data["status"] = "paid"
    data["status"] = _norm_status(data.get("status", ""))
    allowed = {f.name for f in fields(Claim)}
    return Claim(**{k: v for k, v in data.items() if k in allowed})


def iter_claims_csv(path: str | Path) -> Iterator[Claim]:
    """Stream claims so tens of thousands of rows never sit in memory twice."""
    p = Path(path)
    try:
        with p.open(newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            if not reader.fieldnames:
                raise IngestError(f"{p}: empty file or no header")
            lowered = {h.strip().lower() for h in reader.fieldnames}
            if not lowered & set(ALIASES["claim_id"]):
                raise IngestError(f"{p}: no claim id column (expected one of {ALIASES['claim_id']})")
            for i, row in enumerate(reader, start=2):
                yield row_to_claim(row, i)
    except OSError as e:
        raise IngestError(f"cannot read {p}: {e}") from e
    except (UnicodeDecodeError, csv.Error) as e:
        raise IngestError(f"malformed CSV {p}: {e}") from e


def load_beneficiary_dobs(path: str | Path) -> dict[str, str]:
    """BeneID -> ISO DOB from the Kaggle provider-fraud Beneficiary file (BeneID, DOB, ...)."""
    out: dict[str, str] = {}
    try:
        with Path(path).open(newline="", encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                if row.get("BeneID") and row.get("DOB"):
                    out[row["BeneID"]] = _norm_date(row["DOB"])
    except (OSError, csv.Error, UnicodeDecodeError) as e:
        raise IngestError(f"cannot read beneficiary file {path}: {e}") from e
    return out


def iter_claims_with_dob(path: str | Path, dobs: dict[str, str], limit: int | None = None) -> Iterator[Claim]:
    """Claim stream with DOB joined by member_id (used for the provider-fraud inpatient/outpatient files)."""
    for i, c in enumerate(iter_claims_csv(path)):
        if limit is not None and i >= limit:
            return
        c.dob = c.dob or dobs.get(c.member_id, "")
        yield c
