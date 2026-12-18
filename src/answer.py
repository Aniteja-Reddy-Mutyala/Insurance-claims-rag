"""Answer generation. Default: extractive/template (free, offline). Optional: Anthropic Claude.

Guarantees live in code: the model only ever sees de-identified retrieved text; its output is
validated (no residual PHI patterns, cited claim IDs must be in the retrieved set) and any
failure degrades to the extractive answer. Prompts are hints, not controls.
"""
from __future__ import annotations

import os
import re
from types import SimpleNamespace

from src import config, phi
from src.errors import LLMUnavailable, RedactionError
from src.retriever import CLAIM_ID_RE, Hit

SYSTEM_PROMPT = (
    "You answer questions about health insurance claims using ONLY the numbered context passages. "
    "Cite claim IDs like CLM0000001 for every claim fact. If the context is insufficient, say so. "
    "Never guess or output personal identifiers; pseudonym tokens such as [MEMBER_AB12CD34] may be quoted as-is."
)
NO_EVIDENCE = "No matching claims or policy passages were found for your role and filters."
WITHHELD_MSG = "The generated answer was withheld because it failed the PHI/citation safety check."


FOLLOWUP_RE = re.compile(
    r"\b(?:that|this|the\s+same|same)\s+(?:one|claim)\b|\bthe\s+(?:previous|last|earlier)\b", re.IGNORECASE)
# Pronoun follow-ups with no antecedent. Deliberately narrow: "what/how about it(s)", "its <claim field>",
# and "was/did/has it <claim status verb>". Plain "is it called ..." / "is it possible ..." do not match.
_CLAIM_FIELD = (r"(?:paid|billed|allowed|status|amount|denial|payer|provider|service|date|cpt|icd\d*|"
                r"diagnosis|procedure|reason|notes?|appeal)")
_STATUS_VERB = (r"(?:appealed|denied|paid|approved|rejected|resolved|processed|pending|adjusted|reversed|"
                r"closed|submitted|resubmitted|reopened|overturned)")
PRONOUN_FOLLOWUP_RE = re.compile(
    rf"\b(?:what|wat|how)\s+about\s+(?:it|its|them|those)\b"
    rf"|\bits\s+{_CLAIM_FIELD}\b"
    rf"|\b(?:was|is|did|does|has|had|were)\s+it\s+{_STATUS_VERB}\b", re.IGNORECASE)
FOLLOWUP_NOTE = ("Note: this assistant does not keep conversation context, so it cannot tell which claim "
                 "you mean. Please include the claim ID (e.g. CLM0000123).")
IDENTIFIER_NOTE = ("Identifiers such as SSN, phone number or email cannot be searched. Please use a claim ID "
                   "or describe the claim (payer, status, service).")

_FILTER_LABELS = {"status": "status", "payer": "payer", "year": "service year", "denial_reason": "denial reason",
                  "icd10": "ICD-10", "cpt": "CPT", "claim_id": "claim ID"}

# Query keywords -> (record field, label). Which of them the role can NOT see comes from rbac.FIELD_POLICY.
_NAME_EXCLUDE = {"provider", "payer", "doctor", "dr", "facility", "hospital", "drug", "plan", "policy", "company",
                 "file", "service", "insurer", "clinic", "physician", "organization", "insurance"}
_FIELD_KEYWORDS = (
    ("ssn", "SSN", re.compile(r"\bssn\b|\bsocial(?:\s+security)?\b|\b\d{3}-\d{2}-\d{4}\b", re.I)),
    ("phone", "phone", re.compile(r"\bphone\b|\btelephone\b|\bcell\b|\bmobile\s+number\b", re.I)),
    ("email", "email", re.compile(r"\be-?mail\b", re.I)),
    ("address", "address", re.compile(
        r"\b(?:home|mailing|street|member|patient|physical|residential|their|his|her|email|billing)\s+address(?:es)?\b"
        r"|\b(?:name|phone|ssn|dob|email)s?\b[^.?!]{0,25}\baddress(?:es)?\b"
        r"|\baddress(?:es)?\b[^.?!]{0,25}\b(?:name|phone|ssn|dob|email)\b", re.I)),
    ("dob", "date of birth", re.compile(r"\bdob\b|\bbirth\s?dates?\b|\bdate\s+of\s+birth\b|\bbirthday\b", re.I)),
    ("adjuster_notes", "notes", re.compile(r"\bnotes?\b", re.I)),
)
_NAME_RE = re.compile(r"(?:(\w+)\s+)?\bnames?\b", re.I)


def _requested_fields(question: str) -> list[tuple[str, str]]:
    out = [(f, label) for f, label, pat in _FIELD_KEYWORDS if pat.search(question)]
    if any(m.group(1) is None or m.group(1).lower() not in _NAME_EXCLUDE for m in _NAME_RE.finditer(question)):
        out.insert(1, ("member_name", "names"))
    return out


def _field_note(question: str, role: str) -> str:
    """Static note naming only what THIS role's field policy withholds from what the question asks for."""
    from src import rbac
    policy = rbac.FIELD_POLICY.get(role)
    if policy is None:
        return ""
    hidden, limited = [], []
    for f, label in _requested_fields(question):
        mode = policy.get(f, "hidden")
        if mode == "hidden":
            hidden.append(label)
        elif mode in ("masked", "token", "band", "month"):
            limited.append((label, {"masked": "masked", "token": "a pseudonym token", "band": "an age band",
                                    "month": "month only"}[mode]))
    parts = []
    if hidden:
        parts.append(f"Your role cannot see {_join(hidden)}.")
    for label, how in limited:
        parts.append(f"{label[0].upper() + label[1:]} is available to your role only as {how}.")
    return " ".join(parts + ["Showing de-identified results."]) if parts else ""


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _user_filter_labels(filters: dict | None) -> list[str]:
    """Labels of filters the USER set (role/doc_type restrictions are not user filters)."""
    from src.retriever import sanitize_filters
    f = sanitize_filters(filters)
    return [lbl for k, lbl in _FILTER_LABELS.items() if k in f]


def apply_query_guards(question: str, hits: list[Hit], filters: dict | None = None,
                       role: str | None = None) -> tuple[list[Hit], str]:
    """Deterministic guards run in code before answering. Returns (hits to present, static notice).

    - A claim ID in the query that no retrieved claim carries is reported as not found (naming the user's
      own filters when set, never anything about role access); if none was found the unrelated claim
      hits are dropped (policy passages stay).
    - A pronoun/context-dependent follow-up with no claim ID, or an SSN/phone/email-shaped query with no
      claim ID, gets a static note and NO claim hits (policy passages stay). The typed value is never echoed.
    - When `role` is given and the question asks for fields that role cannot see, a static note says so.
    Never raises."""
    question = question if isinstance(question, str) else ""
    notes: list[str] = []
    try:
        ids = list(dict.fromkeys(i.upper() for i in CLAIM_ID_RE.findall(question)))
        if ids:
            found = {h.claim_id.upper() for h in hits if h.claim_id}
            missing = [i for i in ids if i not in found]
            if missing:
                if len(missing) == len(ids):
                    hits = [h for h in hits if not h.claim_id]
                labels = _user_filter_labels(filters)
                if labels:
                    notes.append(f"No match for {', '.join(missing)} under the current filters ({', '.join(labels)}).")
                elif len(missing) == 1:
                    notes.append(f"Claim {missing[0]} was not found.")
                else:
                    notes.append(f"Claims {', '.join(missing)} were not found.")
        elif FOLLOWUP_RE.search(question) or PRONOUN_FOLLOWUP_RE.search(question):
            hits = [h for h in hits if not h.claim_id]
            notes.append(FOLLOWUP_NOTE)
        elif {"SSN", "PHONE", "EMAIL"} & set(phi.find_phi(question)):
            hits = [h for h in hits if not h.claim_id]
            notes.append(IDENTIFIER_NOTE)
    except Exception:  # noqa: BLE001 - guard must never break answering
        pass
    try:
        if role:
            fn = _field_note(question, role)
            if fn:
                notes.append(fn)
    except Exception:  # noqa: BLE001
        pass
    return hits, " ".join(notes)


def extractive_answer(hits: list[Hit]) -> str:
    if not hits:
        return NO_EVIDENCE
    lines = []
    for h in hits:
        tag = f"[{h.claim_id}]" if h.claim_id else f"[policy: {h.source}]"
        lines.append(f"- {tag} {h.text}")
    return "Top matching passages:\n" + "\n".join(lines)


def _call_llm(question: str, hits: list[Hit]) -> str:
    """Single external boundary for the LLM. Raises LLMUnavailable on any failure."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise LLMUnavailable("ANTHROPIC_API_KEY not set")
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=key, timeout=config.llm_timeout(), max_retries=0)
        ctx = "\n".join(f"[{i + 1}] ({h.claim_id or h.source}) {h.text}" for i, h in enumerate(hits))
        msg = client.messages.create(
            model=os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5"), max_tokens=600, temperature=0,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": f"Context:\n{ctx}\n\nQuestion: {question}"}])
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()
    except Exception as e:  # noqa: BLE001 - boundary
        raise LLMUnavailable(str(e)) from e


def validate_generated(text: str, hits: list[Hit]) -> str:
    """Raise RedactionError if the text has residual PHI or cites claims not retrieved."""
    if not text.strip():
        raise RedactionError("empty answer")
    phi.assert_clean(text)
    allowed = {h.claim_id.upper() for h in hits if h.claim_id}
    cited = {c.upper() for c in CLAIM_ID_RE.findall(text)}
    if cited - allowed:
        raise RedactionError(f"cites unretrieved claims: {sorted(cited - allowed)}")
    return text


def generate(question: str, hits: list[Hit], provider: str | None = None) -> SimpleNamespace:
    """Never raises. Returns answer, provider actually used, and a note when degraded."""
    provider = provider or config.answer_provider()
    fallback = extractive_answer(hits)
    if not hits or provider != "anthropic":
        return SimpleNamespace(answer=fallback, provider="extractive", note="")
    try:
        text = validate_generated(_call_llm(question, hits), hits)
        return SimpleNamespace(answer=text, provider="anthropic", note="")
    except LLMUnavailable as e:
        return SimpleNamespace(answer=fallback, provider="extractive", note=f"LLM unavailable: {e}")
    except RedactionError as e:
        return SimpleNamespace(answer=fallback, provider="extractive", note=f"LLM output rejected: {e}")
