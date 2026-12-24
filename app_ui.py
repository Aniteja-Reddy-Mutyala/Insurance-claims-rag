#!/usr/bin/env python3
"""Streamlit UI: search / Q&A over de-identified insurance claims. Run: streamlit run app_ui.py

Presentation only. RBAC, redaction, audit and fallbacks live in src/ (see edit-claims-ui skill).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st  # noqa: E402

from src import rbac  # noqa: E402
from src.ui_common import DISCLAIMER, display_text, require_data, sidebar  # noqa: E402

st.set_page_config(page_title="Insurance Claims RAG", page_icon="🏥", layout="wide")
st.title("Insurance Claims Search")
st.caption(DISCLAIMER)
svc, user, role, status = sidebar()

if require_data(status):
    q = st.text_input("Ask about claims or policy", placeholder="e.g. denied claims for prior authorization missing")
    c1, c2, c3, c4 = st.columns(4)
    f_status = c1.selectbox("Status", ["any", "paid", "denied", "pending"])
    f_payer = c2.text_input("Payer (exact)")
    f_year = c3.text_input("Service year")
    k = c4.slider("Results", 1, 15, 5)
    doc_opts = list(rbac.allowed_doc_types(role))
    f_docs = st.multiselect("Document types", doc_opts, default=doc_opts,
                            help="Limited to what your role may retrieve.")
    clicked = st.button("Search", type="primary")
    if clicked and not q.strip():
        st.warning("Enter a question first.")
    if clicked and q.strip():
        filters = {"status": f_status, "payer": f_payer.strip(), "doc_type": f_docs}
        if f_year.strip().isdigit():
            filters["year"] = int(f_year)
        with st.spinner("Searching..."):
            res = svc.ask(user, role, q, filters, k)
        st.subheader("Answer")
        st.markdown(display_text(res.answer))
        if res.citations:
            st.caption("Cited claims: " + ", ".join(res.citations))
        with st.expander(f"Evidence ({len(res.hits)} passages)"):
            st.caption("Passages are ranked by score, except claims whose ID appears in your question, "
                       "which are listed first.")
            for h in res.hits:
                label = h.claim_id or f"policy: {h.source}"
                st.markdown(f"**{label}** ({h.doc_type}, score {h.score:.2f})  \n{display_text(h.text)}")
        with st.expander("Trace"):
            st.write(res.trace)
