---
name: session-handoff
description: Compact the current conversation into a handoff brief and start a fresh session pre-loaded with it. Use whenever the user says "wrap up", "hand off", "let's end here", "I'm done for now", or otherwise signals the session is ending, not only on an explicit /session-handoff.
argument-hint: "What will the next session be used for?"
---

## What this does

1. Review the conversation and compile a handoff brief:
   - **Done:** reference commits, PRs and files by path or identifier. Don't
     restate their content; a fresh session can read the diff.
   - **Pending or deferred, and why.**
   - **State:** goal, decisions made, exact test counts (passed, failed,
     skipped), measured numbers with where they were measured
     (`docs/RETRIEVAL_EVAL.md`), open issues.
   - **Standing decisions or preferences** the user set that aren't written down
     in `CLAUDE.md`, memory or a skill. Check those first; don't duplicate.
   - **A concrete immediate next step**, if there is one.
   - **Suggested skills** the new session should load before continuing.
   - **Redact** anything sensitive before the brief goes anywhere: API keys,
     passwords, tokens, PHI (names, SSNs, member IDs, even synthetic ones from a
     transcript), and the contents of `.env`, `~/.kaggle` and `logs/audit.jsonl`.
   - If the user passed arguments, treat them as what the next session should
     focus on and tailor the brief to that instead of covering everything.

2. **Start a new session pre-loaded with the brief:**
   `mcp__ccd_session__start_session` with `initiation: "user_asked"` (the user
   asked for a handoff), `context: "fresh"`, a short `title`, `prompt` set to the
   brief, and `background` (required with `context: "fresh"`, at least 80
   characters) giving the overall goal and how this handoff fits. Omit
   `use_worktree` unless the request implies otherwise. If the tool isn't
   available, give the brief in chat instead and say so.

3. In the same turn, tell the user the session started and link it
   (`[title](#local_<id>)`, using the id the tool returned).

## Rules

- The brief is not committed and not written into the repo. If a copy is wanted
  outside the new session, write it to the temp directory, never under the
  project.
- Don't include credentials, PHI or file contents from `data/`. Refer to claims
  by ID only.
