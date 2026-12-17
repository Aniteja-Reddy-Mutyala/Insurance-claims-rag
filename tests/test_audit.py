import json

from src.audit import AuditLog, GENESIS
from src.service import ClaimsService


def _log(tmp_path, n=5):
    log = AuditLog(tmp_path / "a.jsonl")
    for i in range(n):
        log.append(f"u{i}", "auditor", "search", "ok", [f"CLM{i:07d}"], {"k": 5})
    return log


def test_chain_verifies(tmp_path):
    log = _log(tmp_path)
    assert log.verify() == (True, None)
    rows = log.read()
    assert rows[0]["prev"] == GENESIS and rows[1]["prev"] == rows[0]["hash"] and log.head() == rows[-1]["hash"]


def test_empty_log_verifies(tmp_path):
    assert AuditLog(tmp_path / "none.jsonl").verify() == (True, None)


def test_tamper_edit_detected(tmp_path):
    log = _log(tmp_path)
    lines = log.path.read_text().splitlines()
    e = json.loads(lines[2]); e["user"] = "someone-else"
    lines[2] = json.dumps(e, sort_keys=True)
    log.path.write_text("\n".join(lines) + "\n")
    assert log.verify() == (False, 2)


def test_tamper_delete_and_reorder_detected(tmp_path):
    log = _log(tmp_path)
    lines = log.path.read_text().splitlines()
    log.path.write_text("\n".join(lines[:1] + lines[2:]) + "\n")
    assert log.verify()[0] is False
    log2 = _log(tmp_path / "x")
    l2 = log2.path.read_text().splitlines()
    l2[1], l2[2] = l2[2], l2[1]
    log2.path.write_text("\n".join(l2) + "\n")
    assert log2.verify()[0] is False


def test_garbage_line_detected(tmp_path):
    log = _log(tmp_path, 3)
    log.path.write_text(log.path.read_text() + "not json\n")
    assert log.verify() == (False, 3)


def test_phi_in_entry_is_scrubbed(tmp_path):
    log = AuditLog(tmp_path / "a.jsonl")
    e = log.append("u", "adjuster", "search", "ok", ["CLM1"], {"note": "ssn 912-34-5678"})
    assert e["detail"] == {"scrubbed": True} and "912-34" not in log.path.read_text()
    assert log.verify()[0]


def test_audit_failure_fails_closed(corpus, tmp_path):
    blocked = tmp_path / "dir_not_file"
    blocked.mkdir()
    svc = ClaimsService(corpus["store"], corpus["vs"], AuditLog(blocked))
    r = svc.get_claim("u", "adjuster", corpus["claims"][0].claim_id)
    assert not r.ok and r.record is None and "audit" in r.error.lower()
    a = svc.ask("u", "adjuster", "denied claims")
    assert not a.ok and not a.hits and "audit" in a.answer.lower()
