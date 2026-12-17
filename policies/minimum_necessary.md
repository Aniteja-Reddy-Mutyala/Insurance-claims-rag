# Minimum necessary and role-based access in this system

## Principle
Each role receives only the claim fields required for its task. Access rules are enforced in code on the server side, never by prompting a model to stay quiet.

## Roles
Claims adjusters work individual claims. They see the member name, member number and date of birth needed to resolve a claim, only the last four digits of the Social Security number, and redacted notes.

Auditors review process quality and compliance. They see pseudonymous member tokens, age bands instead of birth dates, provider and coding data, redacted notes and the audit log. They never see names or contact details.

Analysts study trends such as denial rates. They see tokens, age bands, month-level service dates, codes and amounts. They do not see names, contact details or free-text notes.

## Retrieval
The search index contains only de-identified text. Documents that a role may not see, such as free-text notes for analysts, are excluded from retrieval before ranking, not removed afterward.

## Every access is logged
Searches and claim views are recorded in an append-only audit log with the user, role, action and claim identifiers. Query text is stored only as a hash.
