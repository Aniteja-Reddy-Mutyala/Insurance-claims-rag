---
name: add-regulation-doc
description: Use when asked to add, update or expand the regulation and policy knowledge base: a text under policies/ that is indexed as `policy` documents. Covers sourcing, writing, PHI-safety, rebuilding the index and documenting it.
---

## Where the text comes from

`policies/*.md` are plain-language summaries written in our own words, indexed as
`policy` documents and visible to every role. Never invent a regulation, a
section number or a deadline. Source each summary from the authoritative text
(for HIPAA, 45 CFR Parts 160 and 164 on the [eCFR](https://www.ecfr.gov), and HHS
guidance) and name the citation in the first paragraph. If there is no
authoritative public source (for example a proprietary framework such as SOC 2,
or a foreign law such as GDPR), tell the user instead of writing it from
memory.

## Writing it

- Your own words; don't paste regulation text. Say it is not legal advice.
- Markdown with `#`/`##` headings. Each heading block is chunked to ~700 chars by
  `ingest.policy_chunks`, so keep blocks self-contained and put the threshold or
  applicability clause first.
- Policy text must pass `phi.find_phi`: chunks that don't are dropped silently in
  `build_index`, so check `rep.policy_chunks` against what you wrote.
- Nothing role-restricted goes in `policies/`; every role can retrieve it.
- Real-data caveats: no example in a policy may contain real personal data.

## After adding or editing: rebuild the index, not optional

`policies/` is not searched directly; the saved index is. A new or edited policy
is invisible to retrieval until you rebuild: not poorly ranked, absent. This
includes edits to existing text, not just additions (the chunk count may not
change, so nothing warns you).

```bash
.venv/bin/python scripts/build_index.py     # free, local
```

## Then

1. Confirm it is retrievable: add a retrieval assertion in
   `tests/test_retrieval_and_scale.py` that a question specific to the new text
   returns that policy chunk.
2. Run the whole suite, then `run-evaluation-suite` if the change could move
   claim recall (more policy chunks compete with claims).
3. Update the README's data and policy section, and "Honest limitations" if the
   text has a caveat worth flagging. Don't leave it undocumented.
