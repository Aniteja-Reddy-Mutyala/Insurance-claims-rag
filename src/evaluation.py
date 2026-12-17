"""Retrieval sanity eval on the SYNTHETIC set. Ground truth comes from the structured claim
fields, never from the index, and queries are built from de-identified attributes only.

Query kinds:
  id      - "details of claim CLM0000123"            relevant = that claim
  attrs   - provider + ICD-10 + CPT + status + month relevant = all claims sharing those fields
  member  - "claims for member [MEMBER_xxxx]"         relevant = all claims of that member
  para    - paraphrased denial reason + ICD-10     relevant = denied claims with that reason and ICD-10
            (only partial lexical overlap with the indexed text: the hard case for a non-neural embedder)
Metric: recall@k = |top-k claim ids intersect relevant| / min(k, |relevant|)  (doc_type=claim only).
"""
from __future__ import annotations

import random
from collections import defaultdict

from src import phi
from src.retriever import retrieve
from src.store import ClaimStore
from src.vectorstore import VectorStore


PARAPHRASE = {
    "Prior authorization missing": "no advance approval was obtained for the service",
    "Service not covered under plan": "benefit excluded by the policy",
    "Duplicate claim submitted": "same service billed twice",
    "Out-of-network provider": "doctor does not participate with the insurer network",
    "Timely filing limit exceeded": "submitted after the filing deadline",
    "Medical necessity not established": "clinical justification insufficient",
    "Coordination of benefits required": "another insurer may be primary",
    "Incorrect diagnosis/procedure pairing": "diagnosis does not support the procedure code",
}


def build_cases(store: ClaimStore, n_per_kind: int = 100, seed: int = 0) -> list[dict]:
    rng = random.Random(seed)
    claims = list(store.iter_all())
    by_attrs, by_member = defaultdict(set), defaultdict(set)
    for c in claims:
        by_attrs[(c.provider_name, c.icd10, c.cpt, c.status, c.service_date[:7])].add(c.claim_id)
        by_member[c.member_id].add(c.claim_id)
    cases = []
    for c in rng.sample(claims, min(n_per_kind, len(claims))):
        cases.append({"kind": "id", "query": f"details of claim {c.claim_id}", "relevant": {c.claim_id}})
    for c in rng.sample(claims, min(n_per_kind, len(claims))):
        key = (c.provider_name, c.icd10, c.cpt, c.status, c.service_date[:7])
        cases.append({"kind": "attrs", "relevant": by_attrs[key], "query":
                      f"{c.status} claim at {c.provider_name} diagnosis {c.icd10} procedure {c.cpt} "
                      f"service month {c.service_date[:7]}"})
    by_reason = defaultdict(set)
    for c in claims:
        if c.denial_reason:
            by_reason[(c.denial_reason, c.icd10)].add(c.claim_id)
    keys = sorted(k for k, v in by_reason.items() if len(v) >= 2)
    for key in rng.sample(keys, min(n_per_kind, len(keys))):
        cases.append({"kind": "para", "relevant": by_reason[key],
                      "query": f"denied claims where {PARAPHRASE[key[0]]}, diagnosis {key[1]}"})
    members = [m for m, ids in by_member.items() if len(ids) >= 2]
    for m in rng.sample(members, min(n_per_kind, len(members))):
        cases.append({"kind": "member", "relevant": by_member[m],
                      "query": f"claims for member {phi.token('MEMBER', m)}"})
    return cases


def run_eval(store: ClaimStore, vs: VectorStore, k: int = 5, n_per_kind: int = 100, seed: int = 0) -> dict:
    cases = build_cases(store, n_per_kind, seed)
    per: dict[str, list[float]] = defaultdict(list)
    for case in cases:
        hits = retrieve(vs, case["query"], "auditor", {"doc_type": "claim"}, k=k)
        got = {h.claim_id for h in hits}
        per[case["kind"]].append(len(got & case["relevant"]) / min(k, len(case["relevant"])))
    out = {kind: round(sum(v) / len(v), 4) for kind, v in per.items()}
    out["overall"] = round(sum(sum(v) for v in per.values()) / sum(len(v) for v in per.values()), 4)
    out.update({"k": k, "n_cases": len(cases), "seed": seed, "n_claims": store.count()})
    return out
