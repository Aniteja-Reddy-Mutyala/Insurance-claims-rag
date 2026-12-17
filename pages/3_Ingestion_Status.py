"""Data / ingestion status and retention dry-run. Presentation only (see edit-claims-ui)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st  # noqa: E402

from src import audit, config, ingest, rbac, retention, synthetic  # noqa: E402
from src.errors import InsuranceRagError  # noqa: E402
from src.store import ClaimStore  # noqa: E402
from src.ui_common import DISCLAIMER, cached_service, sidebar  # noqa: E402

st.set_page_config(page_title="Ingestion Status", page_icon="🗄️", layout="wide")
st.title("Data and Ingestion Status")
st.caption(DISCLAIMER)
svc, user, role, status = sidebar()

c1, c2, c3 = st.columns(3)
c1.metric("Claims in store", f"{status['claims']:,}")
c2.metric("Indexed chunks", f"{status['chunks']:,}")
c3.metric("Retention (days)", config.retention_days())
for e in status["errors"]:
    st.error(e)
can_ingest = "ingest" in rbac.ACTIONS.get(role, ())
if can_ingest:  # server paths and key hygiene are operator details, not for every role
    st.caption(f"Data dir: `{config.data_dir()}` | PHI token key: "
               f"{'DEFAULT DEV KEY (set PHI_TOKEN_KEY)' if config.token_key_is_default() else 'custom'}")

if svc.store:
    try:
        stats = svc.store.stats()
        st.subheader("Aggregate statistics (non-PHI)")
        st.write(f"Years: {stats['year_range'][0]} to {stats['year_range'][1]}")
        st.bar_chart(stats["by_status"])
        if stats["denial_reasons"]:
            st.bar_chart(stats["denial_reasons"])
    except InsuranceRagError as e:
        st.error(f"Store unavailable: {e}")

st.subheader("Load data")
st.caption("Synthetic data only (fake names/SSNs). For Kaggle datasets use the CLI scripts; see README.")
n = st.number_input("Synthetic claims", 100, 50000, 5000, step=500)
if st.button("Generate synthetic data and build index", type="primary"):
    if not svc.authorize(user, role, "ingest"):
        st.error("Access denied: your role may not load data.")
    else:
        with st.spinner("Generating, ingesting, de-identifying and indexing..."):
            try:
                d = config.data_dir()
                synthetic.write_csv(d / "claims_synthetic.csv", int(n), 42)
                store = ClaimStore()
                loaded = ingest.load_csv(d / "claims_synthetic.csv", store)
                vs, rep = ingest.build_index(store)
                vs.save(ingest.index_dir())
                audit.AuditLog().append(user, role, "ingest", "ok", detail={"claims": loaded, "chunks": rep.chunks})
                cached_service.clear()
                st.success(f"Loaded {loaded:,} claims, {rep.chunks:,} chunks; "
                           f"{len(rep.skipped_phi)} blocked by PHI guard.")
            except Exception as e:  # noqa: BLE001 - UI boundary
                st.error(f"Ingestion failed: {type(e).__name__}: {e}")

st.subheader("Retention (dry run)")
if svc.store and st.button("Show claims past retention"):
    try:
        ids = retention.expired_claims(svc.store)
        st.write(f"{len(ids):,} claims are older than the retention window. Purging is CLI-only: "
                 "`python scripts/purge_expired.py --execute`.")
    except InsuranceRagError as e:
        st.error(str(e))
