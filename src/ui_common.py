"""Shared Streamlit helpers (sidebar identity/role, cached service). Presentation only."""
import os

import streamlit as st

from src import config, rbac
from src.service import ClaimsService, load_service

DISCLAIMER = ("Technical aid, not a HIPAA compliance certification. Use only synthetic or de-identified data "
              "unless a BAA and your organization's controls are in place.")

try:  # bridge Streamlit secrets -> env (no-op locally)
    if "ANTHROPIC_API_KEY" in st.secrets:
        os.environ.setdefault("ANTHROPIC_API_KEY", st.secrets["ANTHROPIC_API_KEY"])
except Exception:  # noqa: BLE001 - no secrets file locally
    pass


@st.cache_resource(show_spinner="Loading claim store and index...")
def cached_service() -> tuple[ClaimsService, dict]:
    return load_service()


def esc(text: str) -> str:
    """Streamlit markdown treats $...$ as math; amounts are everywhere."""
    return text.replace("$", "\\$")


def sidebar() -> tuple[ClaimsService, str, str, dict]:
    """Role selector is a stand-in for real SSO/IdP auth (documented limitation)."""
    st.sidebar.warning("Demo identity: pick a role. Production needs SSO + server-side role claims.")
    user = st.sidebar.text_input("User ID", value="demo-user", max_chars=40)
    role = st.sidebar.selectbox("Role", rbac.ROLES, help="Controls which fields and documents you may see.")
    svc, status = cached_service()
    st.sidebar.caption(f"Claims: {status['claims']:,} | chunks: {status['chunks']:,}")
    st.sidebar.caption(DISCLAIMER)
    return svc, user.strip() or "anonymous", role, status


def require_data(status: dict) -> bool:
    if status["store"] and status["index"]:
        return True
    st.info("No data yet. Open the **Ingestion Status** page and click *Generate synthetic data and build index* "
            "(or run `python scripts/generate_synthetic.py && python scripts/build_index.py`).")
    for e in status["errors"]:
        st.error(e)
    return False
