"""Environment-driven settings. Nothing here reads secrets from files in the repo."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    return Path(os.environ.get("DATA_DIR", ROOT / "data"))


def audit_path() -> Path:
    return Path(os.environ.get("AUDIT_LOG_PATH", ROOT / "logs" / "audit.jsonl"))


def policies_dir() -> Path:
    return ROOT / "policies"


def retention_days() -> int:
    try:
        v = int(os.environ.get("CLAIM_RETENTION_DAYS", "2190"))
        return v if v > 0 else 2190
    except ValueError:
        return 2190


def token_key() -> bytes:
    # Dev default is deliberately obvious: set PHI_TOKEN_KEY for any real use.
    return os.environ.get("PHI_TOKEN_KEY", "dev-only-insecure-key").encode()


def token_key_is_default() -> bool:
    return "PHI_TOKEN_KEY" not in os.environ


def answer_provider() -> str:
    p = os.environ.get("ANSWER_PROVIDER", "").lower()
    if p:
        return p
    return "extractive"


def llm_timeout() -> float:
    try:
        v = float(os.environ.get("LLM_REQUEST_TIMEOUT", "60"))
        return v if v > 0 else 60.0
    except ValueError:
        return 60.0


# ---- optional dense embeddings (opt-in; default is the free local TF-IDF path) ----
def embedding_provider() -> str:
    return os.environ.get("EMBEDDING_PROVIDER", "").strip().lower() or "tfidf"


def voyage_model() -> str:
    return os.environ.get("VOYAGE_MODEL", "").strip() or "voyage-3.5-lite"


def voyage_url() -> str:
    return os.environ.get("VOYAGE_API_URL", "").strip() or "https://api.voyageai.com/v1/embeddings"


def embedding_timeout() -> float:
    try:
        v = float(os.environ.get("EMBEDDING_REQUEST_TIMEOUT", "30"))
        return v if v > 0 else 30.0
    except ValueError:
        return 30.0


def embedding_dense_weight() -> float:
    """Weight of the (min-max normalised) dense score added to the max-normalised lexical score."""
    try:
        v = float(os.environ.get("EMBEDDING_DENSE_WEIGHT", "0.5"))
        return v if v >= 0 else 0.5
    except ValueError:
        return 0.5


def embedding_min_cosine() -> float:
    """A chunk with zero lexical overlap is only a candidate if its cosine reaches this floor
    (keeps off-topic queries returning no evidence). UNCALIBRATED default: tune on real queries."""
    try:
        return float(os.environ.get("EMBEDDING_MIN_COSINE", "0.5"))
    except ValueError:
        return 0.5
