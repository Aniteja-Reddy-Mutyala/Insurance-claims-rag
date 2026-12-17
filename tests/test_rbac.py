import pytest

from src import rbac, retriever
from src.errors import AccessDenied


def _claim_with_notes(corpus):
    return next(c for c in corpus["claims"] if c.adjuster_notes)


def test_unknown_role_denied():
    with pytest.raises(AccessDenied):
        rbac.require("hacker", "search")
    with pytest.raises(AccessDenied):
        rbac.allowed_doc_types("")


def test_role_action_matrix():
    rbac.require("auditor", "view_audit")
    for r in ("adjuster", "analyst"):
        with pytest.raises(AccessDenied):
            rbac.require(r, "view_audit")


def test_adjuster_projection(corpus):
    c = _claim_with_notes(corpus)
    rec = rbac.project_claim(c, "adjuster")
    assert rec["member_name"] == c.member_name and rec["ssn"] == "***-**-" + c.ssn[-4:]
    assert rec["email"] == rbac.HIDDEN and rec["address"] == rbac.HIDDEN
    assert c.ssn not in rec["adjuster_notes"] and c.phone not in rec["adjuster_notes"]


def test_auditor_projection_is_tokenized(corpus):
    c = _claim_with_notes(corpus)
    rec = rbac.project_claim(c, "auditor")
    flat = str(rec)
    for v in (c.member_name, c.member_id, c.ssn, c.phone, c.email, c.address, c.dob):
        assert v not in flat
    assert rec["age_band"] and "dob" not in rec


def test_analyst_projection_minimum_necessary(corpus):
    c = _claim_with_notes(corpus)
    rec = rbac.project_claim(c, "analyst")
    assert rec["member_name"] == rbac.HIDDEN and rec["adjuster_notes"] == rbac.HIDDEN
    assert rec["service_date"] == c.service_date[:7]
    assert str(rec).count(c.member_id) == 0


def test_unknown_field_is_hidden(corpus):
    class Odd:
        def to_dict(self):
            return {"brand_new_field": "secret"}
        member_name = member_id = ssn = phone = email = address = dob = ""
    assert rbac.project_claim(Odd(), "adjuster") == {"brand_new_field": rbac.HIDDEN}


def test_analyst_cannot_retrieve_notes(corpus):
    for q in ("adjuster note callback", "note on claim", "appeal received"):
        hits = retriever.retrieve(corpus["vs"], q, "analyst", k=20)
        assert hits and all(h.doc_type != "notes" for h in hits)
    hits = retriever.retrieve(corpus["vs"], "adjuster note callback", "adjuster", k=20)
    assert any(h.doc_type == "notes" for h in hits)


def test_filter_cannot_widen_doc_types(corpus):
    hits = retriever.retrieve(corpus["vs"], "adjuster note", "analyst", {"doc_type": ["notes", "claim"]}, k=20)
    assert all(h.doc_type == "claim" for h in hits)
    assert retriever.retrieve(corpus["vs"], "adjuster note", "analyst", {"doc_type": "notes"}) == []


def test_service_denies_unknown_role_and_audits(corpus):
    n = len(corpus["log"].read())
    r = corpus["service"].ask("mallory", "root", "anything")
    assert not r.ok and r.answer == "Access denied." and not r.hits
    assert corpus["log"].read()[-1]["outcome"] == "denied" and len(corpus["log"].read()) == n + 1
    assert corpus["service"].get_claim("mallory", "root", "CLM0000001").record is None


def test_audit_view_only_for_auditor(corpus):
    s = corpus["service"]
    assert not s.audit_view("a", "analyst").ok
    assert s.audit_view("a", "auditor").ok
