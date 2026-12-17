"""Deterministic SYNTHETIC claims generator. All people, SSNs, phones etc. are FAKE.

SSNs use the 900-999 area range (never issued), phones use 555-01xx, emails use
example.com. Do not mix with real data. Same seed -> byte-identical CSV.
"""
from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

FIRST = ["Alex", "Maria", "James", "Priya", "Wei", "Fatima", "Omar", "Linda", "Carlos", "Aisha", "Noah",
         "Grace", "Ivan", "Sofia", "Daniel", "Hannah", "Mateo", "Yuki", "Ethan", "Zara", "Liam", "Chloe"]
LAST = ["Nguyen", "Garcia", "Smith", "Patel", "Chen", "Khan", "Silva", "Johnson", "Okafor", "Kim", "Brown",
        "Lopez", "Ivanov", "Rossi", "Miller", "Cohen", "Haddad", "Tanaka", "Walker", "Singh", "Moore", "Reyes"]
STREETS = ["Maple", "Oak", "Cedar", "Pine", "Elm", "Lake", "Hill", "River", "Sunset", "Park"]
SUFFIX = ["St", "Ave", "Rd", "Blvd", "Dr", "Ln"]
STATES = ["CA", "NY", "TX", "FL", "WA", "IL", "OH", "MA"]
PAYERS = ["Northwind Health", "Contoso Mutual", "Acme Assurance", "Evergreen Care"]
PROVIDERS = ["Riverside Medical Group", "Lakeview Hospital", "Summit Orthopedics", "Harbor Imaging Center",
             "Cedar Family Clinic", "Metro Cardiology", "Sunrise Pediatrics", "Valley Urgent Care"]
# (ICD-10, description-free code), plausible CPT pairings
ICD_CPT = [("E11.9", "99213"), ("I10", "99214"), ("J45.909", "94640"), ("M54.5", "97110"), ("S83.511A", "29881"),
           ("K21.9", "43239"), ("F32.9", "90837"), ("N39.0", "81001"), ("Z00.00", "99395"), ("I25.10", "93306"),
           ("C50.911", "77067"), ("O80", "59400"), ("J18.9", "71046"), ("R07.9", "93000")]
DENIALS = ["Prior authorization missing", "Service not covered under plan", "Duplicate claim submitted",
           "Out-of-network provider", "Timely filing limit exceeded", "Medical necessity not established",
           "Coordination of benefits required", "Incorrect diagnosis/procedure pairing"]
NOTE_TEMPLATES = [
    "Spoke with {name} at {phone} regarding the {topic}. Callback requested.",
    "Patient {name} (DOB {dob}) reports {topic}; mailed letter to {address}.",
    "Provider office confirmed {topic}. Member ID {mid} verified. Email sent to {email}.",
    "Reviewed records for {name}; {topic}. SSN {ssn} matched enrollment file.",
    "Appeal received on {date}. {topic}. No further action pending.",
]
TOPICS = ["prior authorization status", "a billing discrepancy", "a denied imaging service",
          "an out-of-network referral", "a duplicate submission", "coverage questions after surgery"]
CSV_COLUMNS = ["claim_id", "member_id", "member_name", "dob", "ssn", "phone", "email", "address",
               "provider_id", "provider_name", "payer", "service_date", "icd10", "cpt",
               "billed_amount", "allowed_amount", "paid_amount", "status", "denial_reason", "adjuster_notes"]


def generate_rows(n: int = 5000, seed: int = 42, n_members: int | None = None) -> list[dict]:
    rng = random.Random(seed)
    n_members = n_members or max(10, n // 4)
    members = []
    for i in range(n_members):
        first, last = rng.choice(FIRST), rng.choice(LAST)
        dob = date(1935, 1, 1) + timedelta(days=rng.randint(0, 365 * 80))
        members.append({
            "member_id": f"MBR{rng.randint(10**8, 10**9 - 1)}",
            "name": f"{first} {last}",
            "dob": dob,
            "ssn": f"{rng.randint(900, 999)}-{rng.randint(10, 99)}-{rng.randint(1000, 9999)}",
            "phone": f"({rng.randint(200, 999)}) 555-01{rng.randint(0, 99):02d}",
            "email": f"{first}.{last}{i}@example.com".lower(),
            "address": f"{rng.randint(10, 9999)} {rng.choice(STREETS)} {rng.choice(SUFFIX)}, "
                       f"{rng.choice(STATES)} {rng.randint(10000, 99999)}",
        })
    rows = []
    for i in range(n):
        m = rng.choice(members)
        icd, cpt = rng.choice(ICD_CPT)
        svc = date(2019, 1, 1) + timedelta(days=rng.randint(0, 365 * 6))
        billed = round(rng.uniform(80, 18000), 2)
        allowed = round(billed * rng.uniform(0.35, 0.9), 2)
        status = rng.choices(["paid", "denied", "pending"], weights=[68, 20, 12])[0]
        denial = rng.choice(DENIALS) if status == "denied" else ""
        paid = round(allowed * 0.8, 2) if status == "paid" else 0.0
        note = ""
        if rng.random() < 0.6:
            note = rng.choice(NOTE_TEMPLATES).format(
                name=m["name"], phone=m["phone"], dob=m["dob"].strftime("%m/%d/%Y"), address=m["address"],
                mid=m["member_id"], email=m["email"], ssn=m["ssn"], topic=rng.choice(TOPICS),
                date=(svc + timedelta(days=30)).isoformat())
        rows.append({
            "claim_id": f"CLM{i + 1:07d}", "member_id": m["member_id"], "member_name": m["name"],
            "dob": m["dob"].isoformat(), "ssn": m["ssn"], "phone": m["phone"], "email": m["email"],
            "address": m["address"], "provider_id": f"NPI{rng.randint(10**9, 10**10 - 1)}",
            "provider_name": rng.choice(PROVIDERS), "payer": rng.choice(PAYERS),
            "service_date": svc.isoformat(), "icd10": icd, "cpt": cpt,
            "billed_amount": billed, "allowed_amount": allowed, "paid_amount": paid,
            "status": status, "denial_reason": denial, "adjuster_notes": note,
        })
    return rows


def write_csv(path: str | Path, n: int = 5000, seed: int = 42) -> int:
    rows = generate_rows(n, seed)
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    return len(rows)
