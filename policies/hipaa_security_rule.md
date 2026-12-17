# HIPAA Security Rule (plain-language summary)

This is a technical summary written for this project, not legal advice and not the regulation text (45 CFR Part 164, Subpart C). It covers electronic PHI (ePHI).

## Administrative safeguards
Run and document a risk analysis, assign a security officer, train the workforce, limit access by role, apply sanctions for misuse, and keep a contingency plan with backups and recovery procedures.

## Physical safeguards
Control who can reach facilities, workstations and devices that hold ePHI, and define how media is reused or destroyed.

## Technical safeguards
Access control: unique user identification, automatic logoff and, where reasonable, encryption of ePHI at rest. Audit controls: record and examine activity in systems that contain ePHI. Integrity: protect ePHI from improper alteration or destruction. Authentication: verify that the person seeking access is who they claim to be. Transmission security: protect ePHI sent over networks, typically with TLS.

## Audit logs
Audit records should show who accessed which records, when and what they did. Logs must not themselves leak PHI, and should be protected against tampering. Hash chaining entries makes silent edits detectable.

## Retention
Required policies, procedures and related documentation must be kept for six years from creation or from the date last in effect. State law or contracts may require longer retention of claim records.
