"""Streamlit AppTest smoke: every page renders without exceptions (empty and populated data)."""
import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
PAGES = ["app_ui.py", "pages/1_Claim_Detail.py", "pages/2_Audit_Log.py", "pages/3_Ingestion_Status.py"]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AUDIT_LOG_PATH", str(tmp_path / "audit.jsonl"))
    from src.ui_common import cached_service
    cached_service.clear()
    return tmp_path / "data"


@pytest.mark.parametrize("page", PAGES)
def test_pages_render_with_no_data(env, page):
    at = AppTest.from_file(str(ROOT / page), default_timeout=30).run()
    assert not at.exception


def test_search_flow_with_data(env, corpus):
    env.mkdir(parents=True)
    shutil.copy(corpus["dir"] / "claims.db", env / "claims.db")
    corpus["vs"].save(env / "index")
    at = AppTest.from_file(str(ROOT / "app_ui.py"), default_timeout=60).run()
    assert not at.exception
    at.text_input[0].set_value("denied claims prior authorization").run()
    at.button[0].click().run()
    assert not at.exception
    assert any("Top matching passages" in m.value for m in at.markdown)
    # analyst cannot see the audit log page content
    at2 = AppTest.from_file(str(ROOT / "pages/2_Audit_Log.py"), default_timeout=30).run()
    at2.sidebar.selectbox[0].set_value("analyst").run()
    at2.button[0].click().run()
    assert any("Access denied" in e.value for e in at2.error)
