"""Shared Streamlit helpers (sidebar identity/role, cached service). Presentation only."""
import os
import re

import streamlit as st

from src import config, rbac
from src.service import ClaimsService, data_signature, load_service

DISCLAIMER = ("Technical aid, not a HIPAA compliance certification. Use only synthetic or de-identified data "
              "unless a BAA and your organization's controls are in place.")

try:  # bridge Streamlit secrets -> env (no-op locally)
    if "ANTHROPIC_API_KEY" in st.secrets:
        os.environ.setdefault("ANTHROPIC_API_KEY", st.secrets["ANTHROPIC_API_KEY"])
except Exception:  # noqa: BLE001 - no secrets file locally
    pass


@st.cache_resource(show_spinner="Loading claim store and index...")
def _cached_service(_signature: tuple) -> tuple[ClaimsService, dict]:
    return load_service()


def cached_service() -> tuple[ClaimsService, dict]:
    """Keyed on the data files' signature: a rebuild from the CLI or another session is picked up."""
    return _cached_service(data_signature())


cached_service.clear = _cached_service.clear  # type: ignore[attr-defined]  # callers use cached_service.clear()


def esc(text: str) -> str:
    """Streamlit markdown treats $...$ as math; amounts are everywhere."""
    return text.replace("$", "\\$")


_HEADING_RE = re.compile(r"(?m)(^|(?<=\] ))[ \t]*#{1,6}[ \t]+")


def display_text(text: str) -> str:
    """Passage text for markdown display: no heading markup (a '# ' would render as a giant H1), $ escaped."""
    return esc(_HEADING_RE.sub(r"\1", text))


def sidebar() -> tuple[ClaimsService, str, str, dict]:
    """Role selector is a stand-in for real SSO/IdP auth (documented limitation)."""
    st.sidebar.warning("Demo identity: pick a role. Production needs SSO + server-side role claims.")
    # Widgets without a stable session key reset when you change page; keep identity in plain session keys.
    ss = st.session_state
    user = st.sidebar.text_input("User ID", value=ss.get("identity_user", "demo-user"), max_chars=40)
    role = st.sidebar.selectbox("Role", rbac.ROLES, index=rbac.ROLES.index(ss.get("identity_role", rbac.ROLES[0])),
                                help="Controls which fields and documents you may see.")
    ss["identity_user"], ss["identity_role"] = user, role
    svc, status = cached_service()
    st.sidebar.caption(f"Claims: {status['claims']:,} | chunks: {status['chunks']:,}")
    st.sidebar.caption(DISCLAIMER)
    return svc, user.strip() or "anonymous", role, status


def require_data(status: dict) -> bool:
    if status["store"] and status["index"]:
        return True
    if status["store"] and not status["index"]:
        st.warning("The claim store is loaded but the search index is missing or unreadable. Rebuild it with "
                   "`python scripts/build_index.py` (or on the **Ingestion Status** page).")
    else:
        st.info("No data yet. Open the **Ingestion Status** page and click *Generate synthetic data and build index* "
                "(or run `python scripts/generate_synthetic.py && python scripts/build_index.py`).")
    for e in status["errors"]:
        st.error(e)
    return False
