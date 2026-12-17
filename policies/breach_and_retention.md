# Breach response, logging hygiene and retention

## Breach notification
An impermissible use or disclosure of unsecured PHI is presumed to be a breach unless a documented risk assessment shows a low probability of compromise. Covered entities notify affected individuals without unreasonable delay and no later than sixty days after discovery. Breaches affecting five hundred or more people also require notice to the federal regulator and, in many cases, the media. Encrypted data that meets the regulator's guidance is treated as secured.

## Logging hygiene
Application logs, error messages and analytics must never contain names, member numbers, Social Security numbers, dates of birth or free-text clinical notes. Log claim identifiers and hashes instead. Treat debug output as a potential breach source.

## Retention and disposal
Keep claim records for the period required by law and contract, with a six year floor for compliance documentation. When the period ends, delete the records from the primary store, the search index and any derived files. Record the purge in the audit log with counts and identifiers only.
