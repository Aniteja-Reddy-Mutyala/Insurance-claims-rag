"""Role-based access + minimum-necessary field projection. Enforced in code.

Unknown role / unknown field -> denied / hidden (fail closed).
Modes: full | masked | token | redacted | band | month | hidden
"""
from __future__ import annotations

from src import phi
from src.errors import AccessDenied

ROLES = ("adjuster", "auditor", "analyst")

ACTIONS = {
    "adjuster": {"search", "view_claim", "view_status", "ingest"},
    "auditor": {"search", "view_claim", "view_status", "view_audit"},
    "analyst": {"search", "view_claim", "view_status"},
}

# Which indexed doc types a role may retrieve (applied as a retrieval filter, not post-hoc).
DOC_TYPES = {
    "adjuster": ("claim", "notes", "policy"),
    "auditor": ("claim", "notes", "policy"),
    "analyst": ("claim", "policy"),
}

_COMMON = {
    "claim_id": "full", "provider_id": "full", "provider_name": "full", "payer": "full", "icd10": "full",
    "cpt": "full", "billed_amount": "full", "allowed_amount": "full", "paid_amount": "full",
    "status": "full", "denial_reason": "full",
}
FIELD_POLICY: dict[str, dict[str, str]] = {
    "adjuster": {**_COMMON, "member_id": "full", "member_name": "full", "dob": "full", "ssn": "masked",
                 "phone": "full", "email": "hidden", "address": "hidden", "service_date": "full",
                 "adjuster_notes": "redacted"},
    "auditor": {**_COMMON, "member_id": "token", "member_name": "token", "dob": "band", "ssn": "hidden",
                "phone": "hidden", "email": "hidden", "address": "hidden", "service_date": "full",
                "adjuster_notes": "redacted"},
    "analyst": {**_COMMON, "member_id": "token", "member_name": "hidden", "dob": "band", "ssn": "hidden",
                "phone": "hidden", "email": "hidden", "address": "hidden", "service_date": "month",
                "adjuster_notes": "hidden"},
}
HIDDEN = "[hidden]"


def check_role(role: str) -> str:
    if role not in ROLES:
        raise AccessDenied(f"unknown role: {role!r}")
    return role


def require(role: str, action: str) -> None:
    check_role(role)
    if action not in ACTIONS[role]:
        raise AccessDenied(f"role {role!r} may not {action}")


def allowed_doc_types(role: str) -> tuple[str, ...]:
    return DOC_TYPES[check_role(role)]


def known_phi(claim) -> phi.KnownPHI:
    k = phi.KnownPHI.from_fields(
        claim.member_name, member=claim.member_id, ssn=claim.ssn, phone=claim.phone,
        email=claim.email, address=claim.address, date=claim.dob)
    if claim.dob and len(claim.dob) == 10:
        y, m, d = claim.dob.split("-")
        k.values.setdefault("DATE", []).append(f"{m}/{d}/{y}")
    return k


def project_claim(claim, role: str) -> dict:
    """Return only the fields `role` may see, transformed per policy. Never raises on bad data:
    a transform failure hides the field (fail closed)."""
    policy = FIELD_POLICY[check_role(role)]
    kn = known_phi(claim)
    out: dict = {}
    for name, value in claim.to_dict().items():
        mode = policy.get(name, "hidden")
        try:
            if mode == "full":
                out[name] = value
            elif mode == "masked":
                out[name] = phi.mask_ssn(value) if name == "ssn" else phi.token(name, str(value))
            elif mode == "token":
                out[name] = phi.token("MEMBER" if name == "member_id" else "NAME", str(value)) if value else ""
            elif mode == "redacted":
                out[name] = phi.redact_text(value, kn)
            elif mode == "band":
                out["age_band"] = phi.age_band(claim.age_at_service())
            elif mode == "month":
                out[name] = (value or "")[:7]
            else:
                out[name] = HIDDEN
        except Exception:  # noqa: BLE001 - fail closed per field
            out[name] = HIDDEN
    return out
