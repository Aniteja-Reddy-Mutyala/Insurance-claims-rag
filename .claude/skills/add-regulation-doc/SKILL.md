---
name: add-regulation-doc
description: Use when adding or editing a regulation / policy text under policies/ that gets indexed as `policy` documents.
---

- Write plain-language summaries in your own words; do not paste regulation text. Say it is not legal advice. Cite the CFR part in the first paragraph.
- Markdown with `#`/`##` headings; each heading block is chunked to ~700 chars by `ingest.policy_chunks`. Policy text must pass `phi.find_phi` (chunks that do not are dropped silently in `build_index`, so check `rep.policy_chunks`).
- Rebuild the index (`scripts/build_index.py`) and add a retrieval assertion in `tests/test_retrieval_and_scale.py`.
- Policy chunks are visible to all roles; do not put anything role-restricted in `policies/`.
