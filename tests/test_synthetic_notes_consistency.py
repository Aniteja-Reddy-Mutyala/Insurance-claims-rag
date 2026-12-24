"""Issue #13: adjuster notes must agree with the structured status/denial_reason and read grammatically,
without changing any structured column (eval ground truth derives from them)."""
import hashlib
import json
import re

from src import synthetic

# sha256 of every column except adjuster_notes for generate_rows(5000, 42), computed BEFORE the #13 fix.
STRUCTURED_HASH_5000_SEED42 = "697ad31d05c2cbc7bcab7df20a09e70bee3e3158be6b1533dbfe6bbafa0e9a98"

# note keywords that identify which denial reason a denied note talks about
REASON_KEYWORD = {
    "Prior authorization missing": "prior authorization",
    "Service not covered under plan": r"not covered|non-covered|excluded|exclusion",
    "Duplicate claim submitted": "duplicate|already submitted",
    "Out-of-network provider": "out-of-network|outside the plan network",
    "Timely filing limit exceeded": "filing|late",
    "Medical necessity not established": "medical necessity|clinical justification",
    "Coordination of benefits required": "coordination of benefits|primary coverage|other insurer",
    "Incorrect diagnosis/procedure pairing": "diagnosis|procedure|coding|code pairing",
}
DENIAL_WORDS = re.compile(r"denied|denial", re.I)


def _rows(n=2000, seed=42):
    return synthetic.generate_rows(n, seed)


def test_denied_wording_only_on_denied_claims():
    for r in _rows():
        if r["adjuster_notes"] and r["status"] != "denied":
            assert not DENIAL_WORDS.search(r["adjuster_notes"]), (r["claim_id"], r["adjuster_notes"])
            assert "duplicate" not in r["adjuster_notes"].lower(), r["adjuster_notes"]
            assert "Appeal" not in r["adjuster_notes"], r["adjuster_notes"]


def test_denied_notes_match_denial_reason():
    seen = 0
    for r in _rows():
        if r["status"] == "denied" and r["adjuster_notes"]:
            seen += 1
            assert re.search(REASON_KEYWORD[r["denial_reason"]], r["adjuster_notes"], re.I), \
                (r["denial_reason"], r["adjuster_notes"])
            # never mentions a *different* reason's distinctive topic
            if r["denial_reason"] != "Duplicate claim submitted":
                assert "duplicate" not in r["adjuster_notes"].lower()
    assert seen > 100


def test_no_article_bugs_in_any_note():
    bad = re.compile(r"\b(the a|the an|a a|an a|a an|the the)\b", re.I)
    for r in _rows():
        assert not bad.search(r["adjuster_notes"]), r["adjuster_notes"]


def test_note_sentences_start_capitalised():
    for r in _rows():
        for sent in re.split(r"(?<=\.) ", r["adjuster_notes"]):
            assert not sent[:1].islower(), r["adjuster_notes"]


def test_structured_columns_unchanged():
    rows = synthetic.generate_rows(5000, 42)
    cols = [c for c in synthetic.CSV_COLUMNS if c != "adjuster_notes"]
    h = hashlib.sha256(json.dumps([[r[c] for c in cols] for r in rows]).encode()).hexdigest()
    assert h == STRUCTURED_HASH_5000_SEED42


def test_deterministic_and_phi_cues_kept():
    a, b = _rows(500, 9), _rows(500, 9)
    assert a == b
    rows = _rows()
    noted = [r for r in rows if r["adjuster_notes"]]
    assert 0.5 < len(noted) / len(rows) < 0.7
    assert any(r["phone"] in r["adjuster_notes"] for r in noted)
    assert any(r["email"] in r["adjuster_notes"] for r in noted)
    assert any(r["ssn"] in r["adjuster_notes"] for r in noted)
