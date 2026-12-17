"""Claim detail with role-based redaction view. Presentation only (see edit-claims-ui)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st  # noqa: E402

from src.ui_common import DISCLAIMER, require_data, sidebar  # noqa: E402

st.set_page_config(page_title="Claim Detail", page_icon="📄", layout="wide")
st.title("Claim Detail")
st.caption(DISCLAIMER)
svc, user, role, status = sidebar()

if require_data(status):
    cid = st.text_input("Claim ID", placeholder="CLM0000001").strip().upper()
    if st.button("View claim", type="primary"):
        if not cid:
            st.warning("Enter a claim ID.")
            st.stop()
        res = svc.get_claim(user, role, cid)
        if not res.ok:
            st.error(res.error)
        else:
            st.success(f"Showing the minimum-necessary view for role: {role}. This access was audited.")
            st.json(res.record)
            st.caption("Fields shown as [hidden] are not permitted for your role; tokens are stable pseudonyms.")
