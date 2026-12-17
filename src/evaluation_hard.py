"""HARD retrieval eval suite (opt-in, SYNTHETIC data, offline). `src/evaluation.py` is untouched: its
numbers (docs/RETRIEVAL_EVAL*.md) are saturated on three of four kinds and its held-out seed is not
independent, so this suite adds harder, genuinely seed-dependent kinds and a true held-out split.

Queries are built from de-identified fields only (member tokens via phi.token, never raw member ids or
names). Ground truth comes from structured claim fields, never from the index.

Kinds (each case also carries a `sub` label):
  para_multi - 3-4 hand-written paraphrases per denial reason; the seed picks the wording. Subs: `icd`
               (paraphrase + ICD-10, relevant = denied with that reason and ICD-10) and `noicd`
               (paraphrase only, relevant = every denied claim with that reason; `noicd` keys include the
               wording, so a held-out wording is never seen in tune).
  typo       - id_intact (typo in the words, claim ID intact), id_damaged (one digit dropped or substituted
               in the ID; only if the damaged ID is not another claim's ID; relevant = the original claim),
               attrs (typos in provider name and words), member_intact, member_damaged (one hex char of the
               token changed; only if it is not another member's token; relevant = that member's claims).
  abbrev     - abbreviations/synonyms ("PA missing", "OON", "COB", "med nec") for the denial reason (sub
               `reason`), and status synonyms ("rejected", "reimbursed", "in review") with provider + ICD-10
               + year (sub `status`, relevant sets of 1..50 claims).
  mixed      - two or three natural-language constraints (status + provider + year, or payer + reason + year);
               relevant = all claims matching; empty or >50 relevant skipped.
  negative   - a claim ID that does not exist; relevant = empty. Metric `no_hit_rate` = fraction of queries
               for which `ClaimsService.ask` (the real path, incl. the not-found guard) returns no claim
               hit; `retriever_no_hit_rate` = same for raw `retrieve` (no guard), for contrast.

Held-out split. Every case has a `key` from a namespaced key space: `para:<reason>|<icd10>` (para_multi
`icd` and abbrev `reason`), `parawording:<reason>|<wording idx>` (noicd), `claim:<claim_id>` (typo id/attrs),
`member:<token>`, `mixed:<tuple>`, `status:<tuple>`, `neg:<fake id>`. The split is a stable sha256 hash of
the key (not of the seed), so a key lands in `tune` or `heldout` for every seed and the two sets never
share a key. Different seeds change which keys are sampled and which wording/typo is used, never the
partition. Caveat: keys are partitioned within a family; two families can describe overlapping claims.

Metrics per kind over the claim-id ranking (deduplicated, top-k, doc_type=claim): recall@k (same definition
as evaluation.py: |top-k & relevant| / min(k, |relevant|)), MRR (1/rank of the first relevant claim in the
top-k, else 0), nDCG@k (binary relevance, ideal = min(k, |relevant|) hits on top), precision@k
(|top-k & relevant| / k; its ceiling is |relevant|/k when few claims are relevant).
"""
from __future__ import annotations

import hashlib
import math
import random
import tempfile
from collections import defaultdict
from pathlib import Path

from src import phi
from src.retriever import retrieve
from src.store import ClaimStore
from src.vectorstore import VectorStore

SPLITS = ("tune", "heldout")
MAX_RELEVANT = 50

PARAPHRASES = {
    "Prior authorization missing": [
        "no advance approval was obtained for the service",
        "the insurer was never asked to pre-clear this procedure",
        "pre-service clearance was not secured before treatment",
        "approval required beforehand was absent",
    ],
    "Service not covered under plan": [
        "benefit excluded by the policy",
        "the plan does not pay for this kind of treatment",
        "this care falls outside what the member's coverage includes",
        "not a payable benefit under the contract",
    ],
    "Duplicate claim submitted": [
        "same service billed twice",
        "an identical bill was already received earlier",
        "repeat submission of a claim already on file",
        "the provider sent the same charge a second time",
    ],
    "Out-of-network provider": [
        "doctor does not participate with the insurer network",
        "the treating clinic has no contract with the payer",
        "care was delivered by a practitioner outside the preferred panel",
        "provider is not in the plan's list of contracted physicians",
    ],
    "Timely filing limit exceeded": [
        "submitted after the filing deadline",
        "the bill arrived too late to be processed",
        "claim was sent past the allowed submission window",
        "the deadline to file this charge had expired",
    ],
    "Medical necessity not established": [
        "clinical justification insufficient",
        "records did not show the treatment was warranted",
        "reviewer found the care unjustified by the patient's condition",
        "evidence that the service was needed is lacking",
    ],
    "Coordination of benefits required": [
        "another insurer may be primary",
        "the member has other coverage that should pay first",
        "a second health plan must be billed before this one",
        "primary payer responsibility sits with a different carrier",
    ],
    "Incorrect diagnosis/procedure pairing": [
        "diagnosis does not support the procedure code",
        "the condition listed does not justify the billed service",
        "procedure and diagnosis codes are inconsistent with each other",
        "billed treatment does not match the reported illness",
    ],
}

ABBREVIATIONS = {
    "Prior authorization missing": ["PA missing", "no PA on file", "prior auth not obtained"],
    "Service not covered under plan": ["non-covered service", "excluded benefit", "not a covered benefit"],
    "Duplicate claim submitted": ["dup claim", "dupe submission", "duplicate billing"],
    "Out-of-network provider": ["OON provider", "non-par provider", "out of network"],
    "Timely filing limit exceeded": ["TFL exceeded", "late filing", "past timely filing"],
    "Medical necessity not established": ["med nec denial", "not medically necessary", "lack of med nec"],
    "Coordination of benefits required": ["COB issue", "COB required", "other payer primary (COB)"],
    "Incorrect diagnosis/procedure pairing": ["dx/CPT mismatch", "dx-procedure mismatch", "dx proc pairing error"],
}

STATUS_SYNONYMS = {
    "denied": ["rejected", "turned down", "declined"],
    "paid": ["reimbursed", "settled", "paid out"],
    "pending": ["in review", "awaiting adjudication", "unresolved"],
}


def split_of(key: str) -> str:
    """Stable, seed-independent partition of a namespaced key into `tune` / `heldout`."""
    return SPLITS[hashlib.sha256(f"hard-eval-split|{key}".encode()).digest()[0] & 1]


# ---- typo helpers -----------------------------------------------------------------------------
def typo_word(word: str, rng: random.Random) -> str:
    """Transpose two adjacent interior letters or drop one interior character. Words < 4 chars unchanged."""
    if len(word) < 4 or not word.isalpha():
        return word
    i = rng.randrange(1, len(word) - 2)
    if rng.random() < 0.5 and word[i] != word[i + 1]:
        return word[:i] + word[i + 1] + word[i] + word[i + 2:]
    return word[:i] + word[i + 1:]


def typo_text(text: str, rng: random.Random, n_words: int = 1) -> str:
    words = text.split()
    idx = [i for i, w in enumerate(words) if len(w) >= 4 and w.isalpha()]
    for i in rng.sample(idx, min(n_words, len(idx))):
        words[i] = typo_word(words[i], rng)
    return " ".join(words)


def _damage_id(cid: str, rng: random.Random) -> str:
    digits = cid[3:]
    i = rng.randrange(len(digits))
    if rng.random() < 0.5:
        return "CLM" + digits[:i] + digits[i + 1:]
    d = rng.choice([c for c in "0123456789" if c != digits[i]])
    return "CLM" + digits[:i] + d + digits[i + 1:]


def _damage_token(tok: str, rng: random.Random) -> str:
    body = tok[len("[MEMBER_"):-1]
    i = rng.randrange(len(body))
    c = rng.choice([x for x in "0123456789ABCDEF" if x != body[i]])
    return f"[MEMBER_{body[:i]}{c}{body[i + 1:]}]"


# ---- case building ----------------------------------------------------------------------------
def _sample(cands: list[tuple], n: int, seed: int, tag: str) -> list[tuple]:
    """cands: (key, payload). Sample n/2 per split with a tag-specific RNG (so the split filter is stable)."""
    out = []
    for sp in SPLITS:
        pool = sorted((c for c in cands if split_of(c[0]) == sp), key=lambda c: c[0])
        rng = random.Random(f"{seed}|{tag}|{sp}")
        out += rng.sample(pool, min(max(1, n // 2), len(pool)))
    return out


def build_hard_cases(store: ClaimStore, n_per_kind: int = 100, seed: int = 0, split: str | None = None) -> list[dict]:
    """Hard cases: dicts with kind, sub, query, relevant (set of claim ids), key, split. `split` filters."""
    if split not in (None, *SPLITS):
        raise ValueError(f"split must be one of {SPLITS} or None")
    claims = list(store.iter_all())
    ids = {c.claim_id for c in claims}
    by_attrs, by_member = defaultdict(set), defaultdict(set)
    by_reason_icd, by_reason = defaultdict(set), defaultdict(set)
    by_status_fields, by_prov_status_year = defaultdict(set), defaultdict(set)
    by_payer_reason_year = defaultdict(set)
    for c in claims:
        yr = c.service_date[:4]
        by_attrs[(c.provider_name, c.icd10, c.cpt, c.status, c.service_date[:7])].add(c.claim_id)
        by_member[c.member_id].add(c.claim_id)
        by_status_fields[(c.provider_name, c.status, yr, c.icd10)].add(c.claim_id)
        by_prov_status_year[(c.provider_name, c.status, yr)].add(c.claim_id)
        if c.denial_reason:
            by_reason_icd[(c.denial_reason, c.icd10)].add(c.claim_id)
            by_reason[c.denial_reason].add(c.claim_id)
            by_payer_reason_year[(c.payer, c.denial_reason, yr)].add(c.claim_id)
    cases: list[dict] = []

    def add(kind, sub, key, query, relevant):
        cases.append({"kind": kind, "sub": sub, "query": query, "relevant": set(relevant), "key": key,
                      "split": split_of(key)})

    def rng_for(tag):
        return random.Random(f"{seed}|{tag}|text")

    # para_multi
    n_icd, n_no = max(2, n_per_kind * 2 // 3), max(2, n_per_kind // 3)
    cands = [(f"para:{r}|{i}", (r, i)) for (r, i), v in by_reason_icd.items() if len(v) >= 2 and r in PARAPHRASES]
    rng = rng_for("para_icd")
    for key, (r, i) in _sample(cands, n_icd, seed, "para_icd"):
        add("para_multi", "icd", key, f"denied claims where {rng.choice(PARAPHRASES[r])}, diagnosis {i}",
            by_reason_icd[(r, i)])
    cands = [(f"parawording:{r}|{w}", (r, w)) for r in PARAPHRASES for w in range(len(PARAPHRASES[r])) if by_reason.get(r)]
    for key, (r, w) in _sample(cands, n_no, seed, "para_no"):
        add("para_multi", "noicd", key, f"denied claims where {PARAPHRASES[r][w]}", by_reason[r])

    # typo
    n_sub = max(2, n_per_kind // 5)
    rng = rng_for("typo")
    cands = [(f"claim:{c.claim_id}", c) for c in claims]
    for key, c in _sample(cands, n_sub, seed, "typo_id_intact"):
        add("typo", "id_intact", key, f"{typo_text('details of the claim', rng, 2)} {c.claim_id}", {c.claim_id})
    kept: dict[str, int] = defaultdict(int)
    for key, c in _sample(cands, n_sub * 3, seed, "typo_id_damaged"):  # oversample: some are skipped
        bad = _damage_id(c.claim_id, rng)
        if bad not in ids and kept[split_of(key)] < max(1, n_sub // 2):
            kept[split_of(key)] += 1
            add("typo", "id_damaged", key, f"details of claim {bad}", {c.claim_id})
    for key, c in _sample(cands, n_sub, seed, "typo_attrs"):
        prov = typo_text(c.provider_name, rng, 1)
        q = (f"{c.status} claim at {prov} diagnosis {c.icd10} {typo_word('procedure', rng)} {c.cpt} "
             f"service month {c.service_date[:7]}")
        add("typo", "attrs", key, q, by_attrs[(c.provider_name, c.icd10, c.cpt, c.status, c.service_date[:7])])
    tokens = {m: phi.token("MEMBER", m) for m in by_member}
    token_set = set(tokens.values())
    cands = [(f"member:{tokens[m]}", m) for m, v in by_member.items() if len(v) >= 2]
    for key, m in _sample(cands, n_sub, seed, "typo_member_intact"):
        add("typo", "member_intact", key, f"{typo_text('claims for member', rng, 2)} {tokens[m]}", by_member[m])
    kept = defaultdict(int)
    for key, m in _sample(cands, n_sub * 2, seed, "typo_member_damaged"):
        bad = _damage_token(tokens[m], rng)
        if bad not in token_set and kept[split_of(key)] < max(1, n_sub // 2):
            kept[split_of(key)] += 1
            add("typo", "member_damaged", key, f"claims for member {bad}", by_member[m])

    # abbrev
    rng = rng_for("abbrev")
    cands = [(f"para:{r}|{i}", (r, i)) for (r, i), v in by_reason_icd.items() if len(v) >= 2 and r in ABBREVIATIONS]
    for key, (r, i) in _sample(cands, max(2, n_per_kind * 2 // 3), seed, "abbrev_reason"):
        add("abbrev", "reason", key, f"{rng.choice(ABBREVIATIONS[r])} denials dx {i}", by_reason_icd[(r, i)])
    cands = [(f"status:{k}", k) for k, v in by_status_fields.items() if 1 <= len(v) <= MAX_RELEVANT]
    for key, k in _sample(cands, max(2, n_per_kind // 3), seed, "abbrev_status"):
        prov, st, yr, icd = k
        add("abbrev", "status", key, f"{rng.choice(STATUS_SYNONYMS[st])} claims at {prov} dx {icd} in {yr}",
            by_status_fields[k])

    # mixed
    rng = rng_for("mixed")
    cands = [(f"mixed:prov|{k}", ("prov", k)) for k, v in by_prov_status_year.items() if 1 <= len(v) <= MAX_RELEVANT]
    cands += [(f"mixed:payer|{k}", ("payer", k)) for k, v in by_payer_reason_year.items() if 1 <= len(v) <= MAX_RELEVANT]
    for key, (t, k) in _sample(cands, n_per_kind, seed, "mixed"):
        if t == "prov":
            prov, st, yr = k
            add("mixed", t, key, f"{st} claims at {prov} in {yr}", by_prov_status_year[k])
        else:
            payer, reason, yr = k
            add("mixed", t, key, f"{payer} claims denied for {reason.lower()} in {yr}", by_payer_reason_year[k])

    # negative: ids that do not exist
    nums = [int(i[3:]) for i in ids if i[3:].isdigit()]
    top = max(nums, default=0)
    rng = rng_for("negative")
    templates = ["details of claim {}", "what is the status of claim {}", "denial reason for claim {}"]
    fakes = sorted({f"CLM{top + rng.randint(1, 9000):07d}" for _ in range(n_per_kind * 3)} - ids)
    cands = [(f"neg:{f}", f) for f in fakes]
    for key, f in _sample(cands, n_per_kind, seed, "negative"):
        add("negative", "missing_id", key, rng.choice(templates).format(f), set())

    return [c for c in cases if split in (None, c["split"])]


# ---- metrics ----------------------------------------------------------------------------------
def rank_metrics(ranked: list[str], relevant: set[str], k: int) -> dict:
    """ranked: claim ids best-first (duplicates ignored). Binary relevance."""
    seen, top = set(), []
    for cid in ranked:
        if cid not in seen:
            seen.add(cid)
            top.append(cid)
        if len(top) == k:
            break
    rel = [cid in relevant for cid in top]
    n_hit = sum(rel)
    denom = min(k, len(relevant))
    dcg = sum(1 / math.log2(i + 2) for i, r in enumerate(rel) if r)
    idcg = sum(1 / math.log2(i + 2) for i in range(denom))
    mrr = next((1 / (i + 1) for i, r in enumerate(rel) if r), 0.0)
    return {"recall": n_hit / denom if denom else 0.0, "mrr": mrr,
            "ndcg": dcg / idcg if idcg else 0.0, "precision": n_hit / k if k else 0.0}


METRICS = ("recall", "mrr", "ndcg", "precision")


def _mean(rows: list[dict], key: str) -> float:
    return round(sum(r[key] for r in rows) / len(rows), 4)


def run_hard_eval(store: ClaimStore, vs: VectorStore, k: int = 5, n_per_kind: int = 100, seed: int = 0,
                  split: str | None = None, service=None) -> dict:
    """{split: {kind: {n, recall, mrr, ndcg, precision}, negative: {n, no_hit_rate, retriever_no_hit_rate},
    'overall': {n, recall, mrr, ndcg, precision}}, plus 'by_sub' per split, and metadata."""
    cases = build_hard_cases(store, n_per_kind, seed, split)
    tmp = None
    if service is None and any(c["kind"] == "negative" for c in cases):
        from src import audit
        from src.service import ClaimsService
        tmp = tempfile.TemporaryDirectory()
        service = ClaimsService(store, vs, audit.AuditLog(Path(tmp.name) / "audit.jsonl"))
    rows: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    subs: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    neg: dict[str, list] = defaultdict(list)
    try:
        for c in cases:
            if c["kind"] == "negative":
                res = service.ask("hard-eval", "auditor", c["query"], None, k)
                svc_ok = not any(h.claim_id for h in res.hits)
                raw = retrieve(vs, c["query"], "auditor", {"doc_type": "claim"}, k=k)
                neg[c["split"]].append({"svc": float(svc_ok), "raw": float(not raw)})
                continue
            hits = retrieve(vs, c["query"], "auditor", {"doc_type": "claim"}, k=k)
            m = rank_metrics([h.claim_id for h in hits], c["relevant"], k)
            rows[c["split"]][c["kind"]].append(m)
            subs[c["split"]][f"{c['kind']}:{c['sub']}"].append(m)
    finally:
        if tmp:
            tmp.cleanup()
    out: dict = {"k": k, "seed": seed, "n_per_kind": n_per_kind, "n_cases": len(cases), "n_claims": store.count()}
    for sp in SPLITS:
        if split not in (None, sp):
            continue
        block = {kind: {"n": len(v), **{m: _mean(v, m) for m in METRICS}} for kind, v in rows[sp].items()}
        allrows = [m for v in rows[sp].values() for m in v]
        if allrows:
            block["overall"] = {"n": len(allrows), **{m: _mean(allrows, m) for m in METRICS}}
        if neg[sp]:
            block["negative"] = {"n": len(neg[sp]), "no_hit_rate": _mean(neg[sp], "svc"),
                                 "retriever_no_hit_rate": _mean(neg[sp], "raw")}
        block["by_sub"] = {s: {"n": len(v), **{m: _mean(v, m) for m in METRICS}} for s, v in subs[sp].items()}
        out[sp] = block
    return out
