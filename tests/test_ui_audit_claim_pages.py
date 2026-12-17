"""AppTest: audit page hides controls from non-auditors (#6); empty claim ID shows a message (#7)."""
import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AUDIT_LOG_PATH", str(tmp_path / "audit.jsonl"))
    from src.ui_common import cached_service
    cached_service.clear()
    return tmp_path / "data"


def _audit_page(role):
    at = AppTest.from_file(str(ROOT / "pages/2_Audit_Log.py"), default_timeout=30).run()
    if role != at.sidebar.selectbox[0].value:
        at.sidebar.selectbox[0].set_value(role).run()
    return at


@pytest.mark.parametrize("role", ["adjuster", "analyst"])
def test_non_auditor_sees_denial_on_load_without_controls(env, tmp_path, role):
    at = _audit_page(role)
    assert not at.exception
    assert any("Access denied" in e.value for e in at.error)
    assert len(at.slider) == 0 and len(at.button) == 0
    assert '"outcome": "denied"' in (tmp_path / "audit.jsonl").read_text()


def test_auditor_keeps_controls_and_can_load(env):
    at = _audit_page("auditor")
    assert not at.exception
    assert len(at.slider) == 1 and len(at.button) == 1
    assert not any("Access denied" in e.value for e in at.error)
    at.button[0].click().run()
    assert not at.exception
    assert not any("Access denied" in e.value for e in at.error)


def test_empty_claim_id_shows_message_and_no_audit(env, corpus, tmp_path):
    env.mkdir(parents=True)
    shutil.copy(corpus["dir"] / "claims.db", env / "claims.db")
    corpus["vs"].save(env / "index")
    at = AppTest.from_file(str(ROOT / "pages/1_Claim_Detail.py"), default_timeout=60).run()
    at.button[0].click().run()
    assert not at.exception
    assert any("Enter a claim ID" in w.value for w in at.warning)
    log = tmp_path / "audit.jsonl"
    assert not log.exists() or log.read_text().strip() == ""
