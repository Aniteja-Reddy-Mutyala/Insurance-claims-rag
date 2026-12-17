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
FOLLOWUP_NOTE = ("Note: this assistant does not keep conversation context, so it cannot tell which claim "
                 "you mean. Please include the claim ID (e.g. CLM0000123).")


def apply_query_guards(question: str, hits: list[Hit]) -> tuple[list[Hit], str]:
    """Deterministic guards run in code before answering. Returns (hits to present, static notice).

    - A claim ID in the query that no retrieved claim carries is reported as not found, and if none of
      the requested IDs was found the unrelated claim hits are dropped (policy passages stay).
    - A context-dependent follow-up with no claim ID gets a note that no context is kept.
    Never raises."""
    try:
        ids = list(dict.fromkeys(i.upper() for i in CLAIM_ID_RE.findall(question or "")))
        if ids:
            found = {h.claim_id.upper() for h in hits if h.claim_id}
            missing = [i for i in ids if i not in found]
            if not missing:
                return hits, ""
            if len(missing) == len(ids):
                hits = [h for h in hits if not h.claim_id]
            return hits, f"Claim {', '.join(missing)} was not found."
        if FOLLOWUP_RE.search(question or ""):
            return hits, FOLLOWUP_NOTE
    except Exception:  # noqa: BLE001 - guard must never break answering
        pass
    return hits, ""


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
