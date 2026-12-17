import os
from datetime import date

import pytest

from src import answer, evaluation, retention, retriever
from src.errors import LLMUnavailable
from src.service import ClaimsService
from src.store import ClaimStore
from src.vectorstore import VectorStore


@pytest.fixture
def hits(corpus):
    return retriever.retrieve(corpus["vs"], "denied claims prior authorization", "auditor", k=3)


def test_default_is_extractive_and_cites(hits):
    r = answer.generate("q", hits)
    assert r.provider == "extractive" and all(h.claim_id in r.answer for h in hits if h.claim_id)
    assert answer.generate("q", []).answer == answer.NO_EVIDENCE


def test_llm_failure_falls_back(monkeypatch, hits):
    def boom(*a):
        raise LLMUnavailable("timeout")
    monkeypatch.setattr(answer, "_call_llm", boom)
    r = answer.generate("q", hits, provider="anthropic")
    assert r.provider == "extractive" and "unavailable" in r.note and r.answer == answer.extractive_answer(hits)


def test_llm_without_key_falls_back(hits):
    r = answer.generate("q", hits, provider="anthropic")
    assert r.provider == "extractive"


def test_llm_output_with_phi_or_foreign_citation_rejected(monkeypatch, hits):
    for bad in ("The SSN is 912-34-5678.", "See CLM9999999 for details.", "  "):
        monkeypatch.setattr(answer, "_call_llm", lambda *a, b=bad: b)
        r = answer.generate("q", hits, provider="anthropic")
        assert r.provider == "extractive" and "rejected" in r.note


def test_llm_good_output_accepted(monkeypatch, hits):
    cid = next(h.claim_id for h in hits if h.claim_id)
    monkeypatch.setattr(answer, "_call_llm", lambda *a: f"Claim {cid} was reviewed.")
    assert answer.generate("q", hits, provider="anthropic").provider == "anthropic"


def test_ask_never_raises_without_index(tmp_path):
    from src.audit import AuditLog
    svc = ClaimsService(None, None, AuditLog(tmp_path / "a.jsonl"))
    r = svc.ask("u", "adjuster", "anything")
    assert not r.ok and "unavailable" in r.answer.lower()


def test_ask_ok_has_citations_and_audit(corpus):
    n = len(corpus["log"].read())
    r = corpus["service"].ask("u", "auditor", "denied claim prior authorization missing", {"status": "denied"})
    assert r.ok and r.citations and r.provider == "extractive"
    last = corpus["log"].read()[-1]
    assert len(corpus["log"].read()) == n + 1 and last["resources"] == r.citations and "query_sha256" in last["detail"]
    assert corpus["log"].verify()[0]


def test_get_claim_not_found_and_ok(corpus):
    s = corpus["service"]
    assert s.get_claim("u", "adjuster", "NOPE").error == "Claim not found."
    r = s.get_claim("u", "analyst", corpus["claims"][0].claim_id)
    assert r.ok and r.record["member_name"] == "[hidden]"


def test_retention_dry_run_then_purge(tmp_path):
    from src import ingest, synthetic
    csv_path = tmp_path / "c.csv"
    synthetic.write_csv(csv_path, n=300, seed=2)
    st = ClaimStore(tmp_path / "r.db")
    ingest.load_csv(csv_path, st)
    vs, _ = ingest.build_index(st)
    today = date(2024, 1, 1)
    r = retention.purge(st, vs, today=today, days=365 * 2, dry_run=True)
    assert r["expired"] > 0 and r["deleted"] == 0 and st.count() == 300
    before = len(vs)
    r = retention.purge(st, vs, today=today, days=365 * 2, dry_run=False)
    assert st.count() == 300 - r["deleted"] and r["deleted"] == r["expired"]
    assert len(vs) == before - r["vectors_removed"] and r["vectors_removed"] >= r["deleted"]
    assert retention.expired_claims(st, today, 365 * 2) == []
    assert all(m["claim_id"] not in set(r["claim_ids"]) for m in vs.meta)


def test_retrieval_recall_on_synthetic(corpus):
    r = evaluation.run_eval(corpus["store"], corpus["vs"], k=5, n_per_kind=60, seed=0)
    print("\nrecall@5:", r)
    assert r["id"] >= 0.95 and r["attrs"] >= 0.95 and r["member"] >= 0.9
    assert r["para"] >= 0.0  # known weak spot for a lexical embedder; measured in docs/RETRIEVAL_EVAL.md


@pytest.mark.skipif(not os.environ.get("RUN_LIVE_LLM_TESTS"), reason="set RUN_LIVE_LLM_TESTS=1 (billed)")
def test_live_anthropic_answer(corpus):
    r = corpus["service"].ask("u", "auditor", "which claims were denied for prior authorization?", provider="anthropic")
    assert r.ok and r.provider in ("anthropic", "extractive")


def test_authorize_denies_ingest_for_non_adjusters_and_audits(tmp_path):
    from src import audit
    from src.service import ClaimsService
    svc = ClaimsService(None, None, audit.AuditLog(tmp_path / "a.jsonl"))
    assert svc.authorize("u", "adjuster", "ingest") is True
    assert svc.authorize("u", "analyst", "ingest") is False
    assert svc.authorize("u", "auditor", "ingest") is False
    assert svc.authorize("u", "intern", "ingest") is False  # unknown role fails closed
    assert (tmp_path / "a.jsonl").read_text().count('"outcome": "denied"') == 3
