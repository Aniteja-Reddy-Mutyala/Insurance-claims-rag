---
name: run-ui
description: Use to launch or visually check the Streamlit app.
---

Use `preview_start` with the `claims-ui` entry in `.claude/launch.json` (port 8501). Do not start it with Bash. If it cannot be used: `.venv/bin/python -m streamlit run app_ui.py --server.headless=true`, then stop the process you started.

First run has no data: open Ingestion Status and click "Generate synthetic data and build index" (or `scripts/generate_synthetic.py` + `scripts/build_index.py`). Check each role (adjuster/auditor/analyst) on Search, Claim Detail and Audit Log: analyst must get "Access denied" on the audit log and `[hidden]` names.
