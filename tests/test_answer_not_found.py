"""Issues #4/#5: missing claim IDs and context-dependent follow-ups (offline, deterministic)."""
from src import answer
from src.retriever import Hit
from src.service import ClaimsService
from src import audit


class _VS:
    def __init__(self, hits): self._h = hits


def _svc(monkeypatch, tmp_path, hits):
    monkeypatch.setattr("src.retriever.retrieve", lambda *a, **k: list(hits))
    return ClaimsService(None, None, audit.AuditLog(tmp_path / "a.jsonl"))


CLAIMS = [Hit(1.0, "CLM0000001", "claim", "denied claim text"), Hit(0.9, "CLM0000002", "claim", "other")]
POLICY = Hit(0.5, "", "policy", "policy text", "hipaa.txt")


def test_missing_claim_id_not_found(monkeypatch, tmp_path):
    r = _svc(monkeypatch, tmp_path, CLAIMS + [POLICY]).ask("u", "adjuster", "show me claim CLM9999999 please")
    assert "CLM9999999 was not found" in r.answer
    assert r.citations == [] and all(not h.claim_id for h in r.hits)
    assert "CLM0000001" not in r.answer and "policy text" in r.answer


def test_missing_id_only_unrelated_gives_static_message(monkeypatch, tmp_path):
    r = _svc(monkeypatch, tmp_path, CLAIMS).ask("u", "adjuster", "claim CLM9999999")
    assert "not found" in r.answer and "CLM0000001" not in r.answer and r.citations == []


def test_existing_claim_id_unchanged(monkeypatch, tmp_path):
    r = _svc(monkeypatch, tmp_path, CLAIMS).ask("u", "adjuster", "details of claim CLM0000001")
    assert "not found" not in r.answer and r.citations == ["CLM0000001", "CLM0000002"]


def test_pronoun_followup_note(monkeypatch, tmp_path):
    r = _svc(monkeypatch, tmp_path, CLAIMS).ask("u", "adjuster", "what abt that one?? pls")
    assert "does not keep conversation context" in r.answer


def test_no_note_with_claim_id_or_plain_query():
    assert answer.apply_query_guards("that one CLM0000001", CLAIMS)[1] == ""
    assert answer.apply_query_guards("denied claims for knee surgery", CLAIMS)[1] == ""
    for q in ("same claim", "this one", "the previous claim", "that one"):
        assert answer.apply_query_guards(q, CLAIMS)[1]
