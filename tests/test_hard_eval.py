"""Offline tests for the opt-in hard eval suite (src/evaluation_hard.py). Numbers it produces on the
5,000-claim index are recorded in docs/RETRIEVAL_EVAL_HARD.md; nothing here depends on them."""
import hashlib
import json
import math
import re

import pytest

from src import evaluation, evaluation_hard as eh, phi


def test_default_eval_unchanged(corpus):
    """Pinned BEFORE the hard suite was added (1500-claim corpus, n_per_kind=60, seed 0)."""
    cases = evaluation.build_cases(corpus["store"], 60, 0)
    h = hashlib.sha256(json.dumps([[c["kind"], c["query"], sorted(c["relevant"])] for c in cases]).encode()).hexdigest()
    assert len(cases) == 240
    assert h == "63e8161d4146cbd112fa26e3e3cc725166a7a9759e724ae4428821478e46c0ef"
    r = evaluation.run_eval(corpus["store"], corpus["vs"], k=5, n_per_kind=60, seed=0)
    assert (r["id"], r["attrs"], r["para"], r["member"], r["overall"]) == (1.0, 1.0, 0.1153, 1.0, 0.7788)


def test_hard_cases_are_seed_dependent(corpus):
    a = eh.build_hard_cases(corpus["store"], 60, 0)
    b = eh.build_hard_cases(corpus["store"], 60, 1)
    assert [c["query"] for c in a] == [c["query"] for c in eh.build_hard_cases(corpus["store"], 60, 0)]  # deterministic
    for kind in ("para_multi", "typo", "abbrev", "mixed", "negative"):
        qa = {c["query"] for c in a if c["kind"] == kind}
        qb = {c["query"] for c in b if c["kind"] == kind}
        assert qa and qb and qa != qb, kind
    # paraphrase wording differs per seed for the same key
    pa = {c["key"]: c["query"] for c in a if c["sub"] == "icd"}
    pb = {c["key"]: c["query"] for c in b if c["sub"] == "icd"}
    shared = set(pa) & set(pb)
    assert shared and any(pa[k] != pb[k] for k in shared)


def test_tune_and_heldout_never_share_a_key(corpus):
    for seed in (0, 1, 2):
        cases = eh.build_hard_cases(corpus["store"], 100, seed)
        keys = {sp: {c["key"] for c in cases if c["split"] == sp} for sp in eh.SPLITS}
        assert keys["tune"] and keys["heldout"] and not (keys["tune"] & keys["heldout"])
        assert all(eh.split_of(c["key"]) == c["split"] for c in cases)
    # the split filter returns exactly that side, and the partition does not depend on the seed
    tune = eh.build_hard_cases(corpus["store"], 100, 0, split="tune")
    assert tune and {c["split"] for c in tune} == {"tune"}
    assert eh.split_of("para:x|I10") == eh.split_of("para:x|I10")
    with pytest.raises(ValueError):
        eh.build_hard_cases(corpus["store"], 10, 0, split="nope")


def test_ground_truth_nonempty_except_negative(corpus):
    ids = {c.claim_id for c in corpus["claims"]}
    cases = eh.build_hard_cases(corpus["store"], 100, 0)
    for c in cases:
        if c["kind"] == "negative":
            assert c["relevant"] == set()
            assert not (set(re.findall(r"CLM\d+", c["query"])) & ids)
        else:
            assert c["relevant"] and c["relevant"] <= ids, c
        if c["kind"] == "mixed":
            assert len(c["relevant"]) <= eh.MAX_RELEVANT
    kinds = {c["kind"] for c in cases}
    assert kinds == {"para_multi", "typo", "abbrev", "mixed", "negative"}
    # damaged identifiers never collide with another real claim ID / member token
    damaged = [c for c in cases if c["sub"] == "id_damaged"]
    assert damaged and all(not (set(re.findall(r"CLM\d+", c["query"])) & ids) for c in damaged)


def test_no_raw_phi_in_queries(corpus):
    cases = eh.build_hard_cases(corpus["store"], 100, 0)
    raw = set()
    for r in corpus["claims"]:
        raw |= {r.member_id, r.member_name, r.ssn, r.phone, r.email}
    raw.discard("")
    for c in cases:
        assert not phi.find_phi(c["query"]), c["query"]
        assert not any(v in c["query"] for v in raw), c["query"]
    assert any("[MEMBER_" in c["query"] for c in cases)


def test_metric_math():
    # relevant {a, b}, ranking x a y b z (k=5): recall 2/2, MRR 1/2, precision 2/5
    m = eh.rank_metrics(["x", "a", "y", "b", "z"], {"a", "b"}, 5)
    assert m["recall"] == 1.0 and m["mrr"] == 0.5 and m["precision"] == 0.4
    dcg = 1 / math.log2(3) + 1 / math.log2(5)
    idcg = 1 + 1 / math.log2(3)
    assert m["ndcg"] == pytest.approx(dcg / idcg)
    # perfect ranking, duplicates ignored
    m = eh.rank_metrics(["a", "a", "b"], {"a", "b"}, 2)
    assert m["recall"] == m["mrr"] == m["ndcg"] == 1.0 and m["precision"] == 1.0
    # miss, and recall denominator min(k, |relevant|) like evaluation.py
    assert eh.rank_metrics(["x", "y"], {"a"}, 2) == {"recall": 0.0, "mrr": 0.0, "ndcg": 0.0, "precision": 0.0}
    assert eh.rank_metrics(["a", "b", "c"], set("abcdefgh"), 3)["recall"] == 1.0
    assert eh.rank_metrics([], {"a"}, 5)["recall"] == 0.0
    assert eh.rank_metrics(["a"], set(), 5)["recall"] == 0.0  # empty relevant never divides by zero


def test_run_hard_eval_smoke(corpus):
    r = eh.run_hard_eval(corpus["store"], corpus["vs"], k=5, n_per_kind=20, seed=0)
    for sp in eh.SPLITS:
        assert set(r[sp]) >= {"para_multi", "typo", "abbrev", "mixed", "negative", "overall", "by_sub"}
        for kind in ("para_multi", "typo", "abbrev", "mixed", "overall"):
            assert all(0.0 <= r[sp][kind][m] <= 1.0 for m in eh.METRICS)
        assert r[sp]["negative"]["no_hit_rate"] >= 0.9  # the service not-found guard drops claim hits
    only = eh.run_hard_eval(corpus["store"], corpus["vs"], k=5, n_per_kind=20, seed=0, split="heldout")
    assert "tune" not in only and "heldout" in only


def test_typo_helpers_are_well_formed():
    import random
    rng = random.Random(0)
    assert eh.typo_word("Medical", rng) != "Medical" and eh.typo_word("cat", rng) == "cat"
    assert eh.typo_word("CLM0000123", rng) == "CLM0000123"  # non-alpha untouched
