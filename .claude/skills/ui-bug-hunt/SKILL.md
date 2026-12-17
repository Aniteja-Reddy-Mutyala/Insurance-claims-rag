---
name: ui-bug-hunt
description: Use when asked to hunt for bugs in the Streamlit UI.
---

Drive each page as each role via `run-ui`. Look for: PHI in any rendered string (names, SSNs, emails, dates of birth for auditor/analyst); `$` rendered as math; analyst seeing notes; audit page reachable by non-auditors; stale data after rebuild (`cached_service.clear()`); exceptions instead of static messages when the index or store is missing (rename `data/index` temporarily and restore it). Fix in `src/` where the logic lives, add a test, then re-check in the UI.
