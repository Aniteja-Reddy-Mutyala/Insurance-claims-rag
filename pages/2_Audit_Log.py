"""Audit log viewer (auditor role only). Presentation only (see edit-claims-ui)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from src.ui_common import DISCLAIMER, sidebar  # noqa: E402

st.set_page_config(page_title="Audit Log", page_icon="🧾", layout="wide")
st.title("Audit Log")
st.caption(DISCLAIMER)
svc, user, role, status = sidebar()

if not svc.authorize(user, role, "view_audit"):  # audited denial; controls are not rendered for non-auditors
    st.error("Access denied: your role may not view the audit log.")
    st.stop()

limit = st.slider("Most recent entries", 10, 1000, 200)
if st.button("Load audit log", type="primary"):
    res = svc.audit_view(user, role, limit)
    if not res.ok:
        st.error(res.error)
    else:
        if res.chain_ok:
            st.success("Hash chain verified: no tampering detected.")
        else:
            st.error(f"Hash chain BROKEN at entry index {res.bad_index}. Treat as a security incident.")
        if res.entries:
            df = pd.DataFrame(res.entries)
            df["resources"] = df["resources"].map(lambda r: ", ".join(r[:5]) + (" ..." if len(r) > 5 else ""))
            st.dataframe(df[["seq", "ts", "user", "role", "action", "outcome", "resources", "detail"]],
                         use_container_width=True)
        else:
            st.info("Log is empty.")
