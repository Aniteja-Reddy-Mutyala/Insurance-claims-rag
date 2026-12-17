"""Typed exceptions: one per external boundary (see CLAUDE.md rule 2)."""


class InsuranceRagError(Exception):
    """Base class."""


class RedactionError(InsuranceRagError):
    """PHI redaction failed or output still contains PHI. Callers fail CLOSED."""


class AccessDenied(InsuranceRagError):
    """Role is not allowed to perform the action / see the data."""


class StoreUnavailable(InsuranceRagError):
    """Claim DB or vector index file missing/corrupt/unreadable."""


class IndexUnavailable(InsuranceRagError):
    """Vector index missing or corrupt."""


class EmbeddingUnavailable(InsuranceRagError):
    """Embedding provider (Voyage) failed: no key, timeout, HTTP error or bad response. Callers fall back to lexical."""


class LLMUnavailable(InsuranceRagError):
    """Answer LLM failed or timed out."""


class AuditUnavailable(InsuranceRagError):
    """Audit log cannot be written. PHI-bearing actions fail CLOSED."""


class IngestError(InsuranceRagError):
    """Input file malformed or missing required columns."""


class DatasetUnavailable(InsuranceRagError):
    """Kaggle download not possible (no credentials, no package, network)."""
