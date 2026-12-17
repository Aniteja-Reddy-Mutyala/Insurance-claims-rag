"""Ingestion page (issues #3, #8): adjuster-only, static denial for other roles, no server paths or key hygiene."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
PAGE = str(ROOT / "pages/3_Ingestion_Status.py")


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AUDIT_LOG_PATH", str(tmp_path / "audit.jsonl"))
    monkeypatch.delenv("PHI_TOKEN_KEY", raising=False)  # default dev key: the message must still stay hidden
    from src.ui_common import cached_service
    cached_service.clear()
    return tmp_path


def _page_as(role):
    at = AppTest.from_file(PAGE, default_timeout=30).run()
    if at.sidebar.selectbox[0].value != role:
        at.sidebar.selectbox[0].set_value(role).run()
    return at


def _texts(at):
    return " ".join([m.value for m in at.markdown] + [c.value for c in at.caption]
                    + [e.value for e in at.error] + [w.value for w in at.warning])


@pytest.mark.parametrize("role", ["analyst", "auditor"])
def test_non_adjuster_denied_on_load_controls_hidden(env, role):
    at = _page_as(role)
    assert not at.exception
    assert any("Access denied" in e.value for e in at.error)
    assert not any("Generate synthetic data" in b.label for b in at.button)
    assert not any("past retention" in b.label for b in at.button)
    assert len(at.number_input) == 0
    assert '"outcome": "denied"' in (env / "audit.jsonl").read_text()  # denial still audited


def test_adjuster_sees_controls(env):
    at = _page_as("adjuster")
    assert not at.exception
    assert not at.error
    assert any("Generate synthetic data" in b.label for b in at.button)


@pytest.mark.parametrize("role", ["adjuster", "analyst", "auditor"])
def test_no_server_path_or_key_hygiene_for_any_role(env, role):
    at = _page_as(role)
    text = _texts(at)
    assert str(env) not in text and "Data dir" not in text
    assert "DEV KEY" not in text and "PHI token key" not in text
