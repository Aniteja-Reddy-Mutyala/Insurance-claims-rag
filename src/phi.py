"""PHI detection, redaction and pseudonymization. Enforced in code, never by prompt.

Fail CLOSED: any internal failure raises `RedactionError` (or `safe_redact`
returns a withheld marker). Regexes catch structured identifiers; free-text
person names are only caught when known from the record (field-aware) or when
introduced by a cue such as "Dr.", "Patient", "Name:". That is a documented
limitation: a production system needs a clinical NER model on top.
"""
from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass, field

from src import config
from src.errors import RedactionError

WITHHELD = "[WITHHELD: redaction failed]"

# (label, compiled pattern). Order matters: more specific first.
_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("SSN", re.compile(r"(?i)\b(?:ssn|social security(?: number)?)[\s:#]*\d{9}\b")),
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("PHONE", re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?!\d)")),
    ("MEMBER", re.compile(r"\b(?:MBR|MEM|SUB|HIC)\d{8,10}\b")),
    ("MEMBER", re.compile(r"(?i:\b(?:member|subscriber|policy)\s*(?:id|number|#)[\s:#]*)(?=[A-Z0-9-]*\d)[A-Z0-9-]{6,}\b")),
    ("MRN", re.compile(r"(?i)\bMRN[\s:#]*\d{5,}\b")),
    ("DATE", re.compile(r"\b\d{4}-\d{2}-\d{2}\b")),
    ("DATE", re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b")),
    ("DATE", re.compile(
        r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}\b")),
    ("ADDRESS", re.compile(
        r"\b\d{1,5}\s+(?:[A-Z][a-z]+\.?\s){1,3}(?:St|Street|Ave|Avenue|Rd|Road|Blvd|Boulevard|Dr|Drive|Ln|Lane|Way|Ct|Court)\b\.?")),
    ("ZIP", re.compile(r"\b[A-Z]{2}\s\d{5}(?:-\d{4})?\b")),
    ("IP", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    # Cue-based names: "Dr. Jane Smith", "Patient John Doe", "Name: John Doe".
    ("NAME", re.compile(
        r"\b(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+[A-Z][a-z]+(?:\s[A-Z][a-z]+)?\b")),
    ("NAME", re.compile(
        r"(?i:\b(?:patient|member|insured|subscriber|claimant|name)\b[\s:]+)([A-Z][a-z]+(?:\s[A-Z][a-z]+){0,2})\b")),
]

_TOKEN_RE = re.compile(r"\[[A-Z]+_[0-9A-F]{8}\]")


def token(kind: str, value: str) -> str:
    """Stable pseudonym: same (kind, value) -> same token under one key."""
    digest = hmac.new(config.token_key(), f"{kind}|{value}".encode(), hashlib.sha256).hexdigest()
    return f"[{kind.upper()}_{digest[:8].upper()}]"


@dataclass
class KnownPHI:
    """Identifiers known from the structured record (field-aware redaction)."""
    names: list[str] = field(default_factory=list)
    values: dict[str, list[str]] = field(default_factory=dict)  # kind -> exact strings

    @classmethod
    def from_fields(cls, name: str = "", **kind_values: str) -> "KnownPHI":
        k = cls()
        if name:
            k.names.append(name)
        for kind, v in kind_values.items():
            if v:
                k.values.setdefault(kind.upper(), []).append(str(v))
        return k


def _sub_known(text: str, known: KnownPHI) -> str:
    # Exact structured values first (emails/phones contain name fragments), then names.
    for kind, vals in known.values.items():
        for v in vals:
            if v:
                text = re.sub(re.escape(v), token(kind, v), text, flags=re.IGNORECASE)
    for name in known.names:
        parts = [name] + [p for p in re.split(r"[\s,]+", name) if len(p) >= 3]
        for p in sorted(set(parts), key=len, reverse=True):
            text = re.sub(rf"\b{re.escape(p)}\b", token("NAME", name), text, flags=re.IGNORECASE)
    return text


def redact_text(text, known: KnownPHI | None = None) -> str:
    """Replace PHI with stable tokens. Raises RedactionError on any failure."""
    try:
        if text is None:
            return ""
        if not isinstance(text, str):
            raise TypeError(f"expected str, got {type(text).__name__}")
        out = _sub_known(text, known) if known else text
        for label, pat in _PATTERNS:
            if pat.groups:  # cue-based: keep the cue, tokenize the captured name
                out = pat.sub(lambda m, l=label: m.group(0).replace(m.group(1), token(l, m.group(1))), out)
            else:
                out = pat.sub(lambda m, l=label: token(l, m.group(0)), out)
        return out
    except RedactionError:
        raise
    except Exception as e:  # noqa: BLE001 - boundary: fail closed
        raise RedactionError(f"redaction failed: {e}") from e


def safe_redact(text, known: KnownPHI | None = None) -> str:
    """Never raises: on failure returns the withheld marker (fail closed)."""
    try:
        return redact_text(text, known)
    except RedactionError:
        return WITHHELD


def find_phi(text: str) -> list[str]:
    """Scanner: labels of residual PHI patterns in `text` (tokens are ignored)."""
    if not isinstance(text, str):
        raise RedactionError("scan input must be str")
    stripped = _TOKEN_RE.sub(" ", text)
    hits = []
    for label, pat in _PATTERNS:
        if pat.search(stripped):
            hits.append(label)
    return sorted(set(hits))


def assert_clean(text: str) -> str:
    """Return text if no PHI patterns remain, else raise RedactionError."""
    hits = find_phi(text)
    if hits:
        raise RedactionError(f"residual PHI patterns: {hits}")
    return text


def mask_ssn(ssn: str) -> str:
    d = re.sub(r"\D", "", ssn or "")
    return f"***-**-{d[-4:]}" if len(d) >= 4 else "***-**-****"


def age_band(age: int | None) -> str:
    """Safe Harbor style: ages 90+ aggregated; otherwise 10-year bands."""
    if age is None:
        return "unknown"
    if age >= 90:
        return "90+"
    lo = (age // 10) * 10
    return f"{lo}-{lo + 9}"
