"""AppTest for issue #14 UI nits: audit denial reason, heading-free passage rendering, evidence-order caption."""
import re
import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
HEADING = re.compile(r"(?m)^\s*#{1,6}\s")


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AUDIT_LOG_PATH", str(tmp_path / "audit.jsonl"))
    from src.ui_common import cached_service
    cached_service.clear()
    return tmp_path / "data"


@pytest.mark.parametrize("role", ["adjuster", "analyst"])
def test_audit_denial_says_why(env, role):
    at = AppTest.from_file(str(ROOT / "pages/2_Audit_Log.py"), default_timeout=30).run()
    at.sidebar.selectbox[0].set_value(role).run()
    assert not at.exception
    assert any("Access denied: your role may not view the audit log" in e.value for e in at.error)


def _search(env, corpus, role, query):
    env.mkdir(parents=True)
    shutil.copy(corpus["dir"] / "claims.db", env / "claims.db")
    corpus["vs"].save(env / "index")
    at = AppTest.from_file(str(ROOT / "app_ui.py"), default_timeout=60).run()
    at.sidebar.selectbox[0].set_value(role).run()
    at.text_input[0].set_value(query).run()
    at.button[0].click().run()
    assert not at.exception
    return at


def test_policy_passage_has_no_heading_markup(env, corpus):
    at = _search(env, corpus, "auditor", "breach notification response policy")
    md = [m.value for m in at.markdown]
    assert any("policy:" in m for m in md), "expected a policy passage in the evidence"
    assert not any(HEADING.search(m) for m in md if "policy:" in m)


def test_display_text_strips_headings_and_keeps_dollars_safe():
    from src.ui_common import display_text
    out = display_text("# Breach response\n## Sub\nPaid $1,200 and $30 <b>x</b>")
    assert not HEADING.search(out)
    assert "\\$1,200" in out and "\\$30" in out
    assert "Breach response" in out and "<b>x</b>" in out
    assert display_text("[policy: x] # Breach") == "[policy: x] Breach"
    assert display_text("claim #12 stays") == "claim #12 stays"


def test_evidence_order_caption_present_when_results(env, corpus):
    at = _search(env, corpus, "auditor", "breach notification response policy")
    assert any("listed first" in c.value for c in at.caption)
