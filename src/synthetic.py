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
    "Spoke with {name} at {phone} regarding {topic}. Callback requested.",
    "Patient {name} (DOB {dob}) reports {topic}; mailed letter to {address}.",
    "Provider office confirmed {topic}. Member ID {mid} verified. Email sent to {email}.",
    "Reviewed records for {name}; {topic}. SSN {ssn} matched enrollment file.",
    "Appeal received on {date}. {Topic}. No further action pending.",
]
# Index of the appeal template: only meaningful on denied claims (see _note_for).
_APPEAL_TEMPLATE = 4
_NON_APPEAL_FALLBACK = "Follow-up logged on {date}. {Topic}. No further action pending."
# Legacy draw list: kept only so the RNG draw count/order is unchanged (its length is 6).
TOPICS = ["prior authorization status", "a billing discrepancy", "a denied imaging service",
          "an out-of-network referral", "a duplicate submission", "coverage questions after surgery"]
# Topics are article-complete noun phrases, so templates never add their own article.
DENIED_TOPICS = {
    "Prior authorization missing": ["a denial for missing prior authorization", "the prior authorization denial",
                                     "a prior authorization requirement not met", "a denied service lacking prior authorization",
                                     "the missing prior authorization", "a denial pending prior authorization"],
    "Service not covered under plan": ["a denial because the service is not covered under the plan",
                                       "a non-covered service denial", "a denied service excluded by the plan",
                                       "the plan exclusion", "a denial for a non-covered benefit",
                                       "a service not covered by the plan"],
    "Duplicate claim submitted": ["a duplicate submission", "a denied duplicate claim",
                                  "a duplicate claim denial", "a claim already submitted earlier",
                                  "the duplicate submission", "a denial for a duplicate claim"],
    "Out-of-network provider": ["an out-of-network provider denial", "a denial for an out-of-network provider",
                                "an out-of-network denial", "a provider outside the plan network",
                                "the out-of-network status", "a denied out-of-network service"],
    "Timely filing limit exceeded": ["a timely filing denial", "a claim filed past the filing limit",
                                     "a denial for exceeding the timely filing limit", "the late submission",
                                     "the timely filing limit", "a denied late-filed claim"],
    "Medical necessity not established": ["a medical necessity denial", "a denial for unestablished medical necessity",
                                          "a denied service lacking medical necessity", "the medical necessity review",
                                          "the medical necessity question", "a denial pending clinical justification"],
    "Coordination of benefits required": ["a coordination of benefits denial", "a denial pending coordination of benefits",
                                          "the coordination of benefits requirement", "another payer's primary coverage",
                                          "a denied claim needing coordination of benefits", "the other insurer's coverage"],
    "Incorrect diagnosis/procedure pairing": ["a diagnosis and procedure mismatch denial",
                                              "a denial for an incorrect diagnosis and procedure pairing",
                                              "a denied claim with a mismatched procedure code",
                                              "the diagnosis and procedure coding error",
                                              "the incorrect code pairing", "a coding mismatch denial"],
}
_GENERIC_DENIED = ["a denied claim", "the claim denial", "a denied service", "the denial", "a denial on this claim",
                   "the denied claim"]
NEUTRAL_TOPICS = {
    "paid": ["prior authorization status", "a billing discrepancy", "an out-of-network referral",
             "coverage questions after surgery", "the payment timeline", "the paid amount"],
    "pending": ["prior authorization status", "a billing discrepancy", "an out-of-network referral",
                "coverage questions after surgery", "the claim still under review", "the pending status"],
}


def _note_for(status: str, denial: str, template_idx: int, topic_idx: int) -> tuple[str, str]:
    """Pick (template, topic) consistent with the structured fields, from already-drawn indexes only
    (no extra RNG draws, so structured columns stay byte-identical for a given seed)."""
    if status == "denied":
        pool = DENIED_TOPICS.get(denial, _GENERIC_DENIED)
        return NOTE_TEMPLATES[template_idx], pool[topic_idx % len(pool)]
    pool = NEUTRAL_TOPICS.get(status, NEUTRAL_TOPICS["pending"])
    tmpl = _NON_APPEAL_FALLBACK if template_idx == _APPEAL_TEMPLATE else NOTE_TEMPLATES[template_idx]
    return tmpl, pool[topic_idx % len(pool)]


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
            # Same two draws as before (template, topic); only the text is derived from status/denial.
            template_idx = NOTE_TEMPLATES.index(rng.choice(NOTE_TEMPLATES))
            topic_idx = TOPICS.index(rng.choice(TOPICS))
            tmpl, topic = _note_for(status, denial, template_idx, topic_idx)
            note = tmpl.format(
                name=m["name"], phone=m["phone"], dob=m["dob"].strftime("%m/%d/%Y"), address=m["address"],
                mid=m["member_id"], email=m["email"], ssn=m["ssn"], topic=topic,
                Topic=topic[:1].upper() + topic[1:],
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
