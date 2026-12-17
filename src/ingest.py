"""CSV -> ClaimStore (raw, access-controlled) -> de-identified chunks -> VectorStore.

Only redacted text is ever embedded or persisted in the index (breach-safe: the
index alone cannot re-identify anyone). A chunk that fails redaction is skipped
and counted, never indexed (fail closed).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from src import config, phi, rbac
from src.claims import Claim, iter_claims_csv
from src.errors import RedactionError
from src.store import ClaimStore
from src.vectorstore import VectorStore


@dataclass
class IngestReport:
    claims: int = 0
    chunks: int = 0
    skipped_phi: list[str] = field(default_factory=list)   # claim ids whose chunks were blocked
    policy_chunks: int = 0


def _meta(c: Claim, doc_type: str) -> dict:
    return {"doc_type": doc_type, "claim_id": c.claim_id, "status": c.status, "payer": c.payer,
            "year": c.service_year, "icd10": c.icd10, "cpt": c.cpt, "denial_reason": c.denial_reason}


def claim_chunks(c: Claim) -> list[tuple[str, dict]]:
    """De-identified chunks for one claim: a structured summary and (if any) redacted notes."""
    kn = rbac.known_phi(c)
    member = phi.token("MEMBER", c.member_id) if c.member_id else "unknown"
    ym = (c.service_date or "")[:7] or "unknown"
    text = (f"Claim {c.claim_id} for member {member} (age band {phi.age_band(c.age_at_service())}) "
            f"at provider {c.provider_name or c.provider_id}, payer {c.payer}. Service month {ym}. "
            f"Diagnosis ICD-10 {c.icd10}; procedure CPT {c.cpt}. Billed ${c.billed_amount:,.2f}, "
            f"allowed ${c.allowed_amount:,.2f}, paid ${c.paid_amount:,.2f}. Status: {c.status}."
            + (f" Denial reason: {c.denial_reason}." if c.denial_reason else ""))
    out = [(text, _meta(c, "claim"))]
    if c.adjuster_notes:
        out.append((f"Adjuster note on claim {c.claim_id}: {phi.redact_text(c.adjuster_notes, kn)}",
                    _meta(c, "notes")))
    return out


def chunks_for(claims, report: IngestReport):
    texts, metas = [], []
    for c in claims:
        try:
            pairs = claim_chunks(c)
            for t, _ in pairs:
                phi.assert_clean(t)
        except RedactionError:
            report.skipped_phi.append(c.claim_id)
            continue
        for t, m in pairs:
            texts.append(t)
            metas.append(m)
    return texts, metas


def policy_chunks(directory: Path | None = None, max_chars: int = 700) -> tuple[list[str], list[dict]]:
    texts, metas = [], []
    for p in sorted((directory or config.policies_dir()).glob("*.md")):
        for block in re.split(r"\n(?=#{1,3} )", p.read_text(encoding="utf-8")):
            if not block.strip():
                continue
            head = block.strip().splitlines()[0].lstrip("# ").strip() or p.stem
            cur = ""
            for para in [x.strip() for x in block.split("\n\n") if x.strip()] + [""]:
                if para and len(cur) + len(para) < max_chars:
                    cur = f"{cur}\n{para}".strip()
                else:
                    if cur:
                        texts.append(cur)
                        metas.append({"doc_type": "policy", "claim_id": "", "source": p.stem, "section": head})
                    cur = para
    return texts, metas


def load_csv(path: str | Path, store: ClaimStore) -> int:
    """Stream a CSV into the claim store."""
    return store.upsert_many(iter_claims_csv(path))


def build_index(store: ClaimStore, batch: int = 2000, progress=None) -> tuple[VectorStore, IngestReport]:
    """(Re)build the full de-identified index from the claim store, in batches."""
    vs, rep = VectorStore(), IngestReport()
    buf: list[Claim] = []

    def flush():
        t, m = chunks_for(buf, rep)
        vs.add(t, m, batch=batch)
        rep.claims += len(buf)
        rep.chunks += len(t)
        buf.clear()
        if progress:
            progress(rep.claims)

    for c in store.iter_all(batch):
        buf.append(c)
        if len(buf) >= batch:
            flush()
    if buf:
        flush()
    pt, pm = policy_chunks()
    ok = [i for i, t in enumerate(pt) if not phi.find_phi(t)]  # policy text must be clean too
    pt, pm = [pt[i] for i in ok], [pm[i] for i in ok]
    vs.add(pt, pm)
    rep.policy_chunks = len(pt)
    return vs, rep


def index_dir() -> Path:
    return config.data_dir() / "index"
