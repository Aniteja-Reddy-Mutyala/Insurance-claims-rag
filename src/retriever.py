"""Retrieval with metadata filters. Role-based doc-type filtering happens BEFORE ranking."""
from __future__ import annotations

import re
from dataclasses import dataclass

from src import rbac
from src.errors import IndexUnavailable
from src.vectorstore import VectorStore

CLAIM_ID_RE = re.compile(r"\bCLM\d{4,}\b", re.IGNORECASE)
ALLOWED_FILTERS = {"status", "payer", "year", "denial_reason", "icd10", "cpt", "claim_id", "doc_type"}


@dataclass
class Hit:
    score: float
    claim_id: str
    doc_type: str
    text: str
    source: str = ""


def sanitize_filters(filters: dict | None) -> dict:
    """Only whitelisted keys, empty values dropped (UI 'any')."""
    return {k: v for k, v in (filters or {}).items()
            if k in ALLOWED_FILTERS and v not in (None, "", [], "any", "Any")}


def retrieve(vs: VectorStore | None, query: str, role: str, filters: dict | None = None, k: int = 5) -> list[Hit]:
    """Top-k hits the role may see. Exact claim IDs in the query are boosted via an id filter."""
    if vs is None:
        raise IndexUnavailable("no index loaded")
    f = sanitize_filters(filters)
    allowed = rbac.allowed_doc_types(role)
    if "doc_type" in f:
        wanted = f["doc_type"] if isinstance(f["doc_type"], list) else [f["doc_type"]]
        f["doc_type"] = [d for d in wanted if d in allowed]  # intersect; never widen
    else:
        f["doc_type"] = list(allowed)
    if not f["doc_type"]:
        return []
    qvec = vs.query_vector(query)  # None unless the opt-in dense layer is loaded and the call succeeds
    hits: list[Hit] = []
    seen: set[tuple] = set()
    ids = [i.upper() for i in CLAIM_ID_RE.findall(query)]
    if ids:
        for s, m in vs.search(query, k=k, filters={**f, "claim_id": ids}, qvec=qvec):
            hits.append(_hit(s + 1.0, m))
            seen.add((m["claim_id"], m["doc_type"], m["text"]))
    for s, m in vs.search(query, k=k, filters=f, qvec=qvec):
        key = (m["claim_id"], m["doc_type"], m["text"])
        if key not in seen:
            hits.append(_hit(s, m))
    return hits[:k]


def _hit(score: float, m: dict) -> Hit:
    return Hit(score, m.get("claim_id", ""), m["doc_type"], m["text"], m.get("source", ""))
