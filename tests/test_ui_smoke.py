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
    assert not at2.button  # denied on load: no controls rendered
    assert any("Access denied" in e.value for e in at2.error)


def test_analyst_cannot_ingest_and_denial_is_audited(env, tmp_path):
    at = AppTest.from_file(str(ROOT / "pages/3_Ingestion_Status.py"), default_timeout=30).run()
    at.sidebar.selectbox[0].set_value("analyst").run()
    # The gate denies on page load: no generate button is rendered at all.
    assert not [b for b in at.button if "Generate synthetic data" in b.label]
    assert any("Access denied" in e.value for e in at.error)
    assert not (env / "claims_synthetic.csv").exists()  # nothing was written
    log = (tmp_path / "audit.jsonl").read_text()
    assert '"action": "ingest"' in log and '"outcome": "denied"' in log


def test_role_survives_page_change(env):
    from src import ui_common  # noqa: F401
    at = AppTest.from_file(str(ROOT / "app_ui.py"), default_timeout=30).run()
    at.sidebar.selectbox[0].set_value("auditor").run()
    assert at.session_state["identity_role"] == "auditor"
    at.switch_page("pages/2_Audit_Log.py").run()
    assert at.sidebar.selectbox[0].value == "auditor"


def test_empty_query_shows_message(env, corpus):
    env.mkdir(parents=True)
    shutil.copy(corpus["dir"] / "claims.db", env / "claims.db")
    corpus["vs"].save(env / "index")
    at = AppTest.from_file(str(ROOT / "app_ui.py"), default_timeout=60).run()
    at.button[0].click().run()
    assert not at.exception
    assert any("Enter a question" in w.value for w in at.warning)


def test_store_without_index_says_index_missing(env, corpus):
    env.mkdir(parents=True)
    shutil.copy(corpus["dir"] / "claims.db", env / "claims.db")
    at = AppTest.from_file(str(ROOT / "app_ui.py"), default_timeout=30).run()
    assert not at.exception
    assert any("index is missing" in w.value for w in at.warning)
    assert not any("No data yet" in i.value for i in at.info)


def test_service_cache_follows_rebuilt_files(env, corpus):
    from src.service import data_signature
    env.mkdir(parents=True)
    before = data_signature(env)
    shutil.copy(corpus["dir"] / "claims.db", env / "claims.db")
    corpus["vs"].save(env / "index")
    assert data_signature(env) != before
    assert data_signature(env) == data_signature(env)
