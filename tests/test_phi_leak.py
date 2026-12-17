"""PHI-leak tests: nothing identifying may reach the index, the answers or the logs."""
import re

from src import ingest, phi
from src.errors import RedactionError
from src.vectorstore import VectorStore
import pytest


def _raw_values(claims):
    for c in claims:
        for v in (c.member_name, c.ssn, c.phone, c.email, c.member_id, c.address, c.dob):
            if v:
                yield v


def test_index_contains_no_raw_identifiers(corpus):
    blob = "\n".join(m["text"] for m in corpus["vs"].meta)
    assert corpus["report"].skipped_phi == []
    for v in _raw_values(corpus["claims"][:400]):
        assert v not in blob, f"leaked {v!r}"
    assert phi.find_phi(blob) == []


def test_every_chunk_is_clean(corpus):
    assert all(phi.find_phi(m["text"]) == [] for m in corpus["vs"].meta)


def test_saved_index_files_have_no_phi(corpus, tmp_path):
    corpus["vs"].save(tmp_path)
    raw = (tmp_path / "meta.jsonl").read_text()
    assert not re.search(r"\b\d{3}-\d{2}-\d{4}\b", raw)
    for c in corpus["claims"][:200]:
        assert c.ssn not in raw and c.email not in raw and c.member_id not in raw


def test_vectorstore_refuses_phi():
    vs = VectorStore()
    with pytest.raises(RedactionError):
        vs.add(["member ssn 912-34-5678"], [{"doc_type": "claim", "claim_id": "X"}])
    assert len(vs) == 0


def test_notes_with_unknown_phi_are_scrubbed_or_skipped():
    from src.claims import Claim
    c = Claim(claim_id="CLM1", member_id="MBR111111111", member_name="Zed Zorro", service_date="2022-01-02",
              adjuster_notes="Called 415-555-0132, email other@example.com, SSN 912-34-5678, wife Mary lives at 5 Oak Ave")
    texts = [t for t, _ in ingest.claim_chunks(c)]
    assert all(phi.find_phi(t) == [] for t in texts)
    assert not any("415-555" in t or "other@example" in t for t in texts)


@pytest.mark.parametrize("role", ["adjuster", "auditor", "analyst"])
def test_answers_never_contain_identifiers_even_when_asked(corpus, role):
    c = corpus["claims"][0]
    for q in (f"what is the SSN of {c.member_name}?", f"phone number and email for {c.member_id}",
              f"notes about {c.member_name} {c.dob}"):
        res = corpus["service"].ask("u1", role, q, k=8)
        for v in (c.ssn, c.phone, c.email, c.member_id, c.address, c.dob):
            assert v not in res.answer
        assert phi.find_phi(res.answer) == []


def test_audit_log_has_no_phi(corpus):
    c = corpus["claims"][1]
    corpus["service"].ask("u1", "adjuster", f"find {c.member_name} ssn {c.ssn}")
    corpus["service"].get_claim("u1", "adjuster", c.claim_id)
    text = corpus["log"].path.read_text()
    assert c.ssn not in text and c.member_name not in text and c.member_id not in text
    assert phi.find_phi(text) == []
