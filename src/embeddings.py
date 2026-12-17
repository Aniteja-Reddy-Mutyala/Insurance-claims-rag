"""Optional dense embedding provider (Voyage AI REST). Opt-in via EMBEDDING_PROVIDER=voyage.

Boundary rules: every failure (no key, timeout, HTTP error, malformed response) becomes one typed
`EmbeddingUnavailable`; callers fall back to the lexical index. Only ALREADY-REDACTED text may be passed
in: `embed` re-scans every input with `phi.assert_clean` and raises RedactionError (nothing is sent)
if anything still looks like PHI. The API key is read from the environment and never logged or put
in an error message. Uses urllib only: no new dependency.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Protocol

import numpy as np

from src import config, phi
from src.errors import EmbeddingUnavailable

MAX_BATCH = 128  # Voyage accepts up to 128 inputs per request; adjust here if the API limit changes


class Embedder(Protocol):
    model: str

    def embed(self, texts: list[str], input_type: str = "document") -> np.ndarray:
        """(n, d) float32, L2-normalised rows. Raises EmbeddingUnavailable."""


def _normalise(a: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(a, axis=1, keepdims=True)
    n[n == 0] = 1.0
    return (a / n).astype(np.float32)


class VoyageEmbedder:
    """POST {url} {"input": [...], "model": m, "input_type": "document"|"query"} with a Bearer key.
    Response: {"data": [{"embedding": [...], "index": i}, ...]}."""

    def __init__(self, model: str | None = None, url: str | None = None, timeout: float | None = None,
                 batch: int = MAX_BATCH, retry_sleep: float = 0.5):
        self.model = model or config.voyage_model()
        self.url = url or config.voyage_url()
        self.timeout = timeout or config.embedding_timeout()
        self.batch = max(1, min(batch, MAX_BATCH))
        self.retry_sleep = retry_sleep

    def _post(self, texts: list[str], input_type: str) -> list[list[float]]:
        key = os.environ.get("VOYAGE_API_KEY", "")
        if not key:
            raise EmbeddingUnavailable("VOYAGE_API_KEY is not set")
        body = json.dumps({"input": texts, "model": self.model, "input_type": input_type}).encode()
        req = urllib.request.Request(self.url, data=body, method="POST", headers={
            "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        last: Exception | None = None
        for attempt in range(2):  # one retry
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                rows = sorted(payload["data"], key=lambda r: r["index"])
                vecs = [r["embedding"] for r in rows]
                if len(vecs) != len(texts):
                    raise ValueError("embedding count mismatch")
                return vecs
            except urllib.error.HTTPError as e:
                last = EmbeddingUnavailable(f"voyage HTTP {e.code}")
                if e.code not in (429, 500, 502, 503, 504):
                    break  # 4xx (bad key/request) will not improve on retry
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                last = EmbeddingUnavailable(f"voyage request failed: {type(e).__name__}")
            except (ValueError, KeyError, TypeError) as e:  # bad JSON / shape
                last = EmbeddingUnavailable(f"voyage bad response: {type(e).__name__}")
                break
            if attempt == 0:
                time.sleep(self.retry_sleep)
        raise last or EmbeddingUnavailable("voyage failed")

    def embed(self, texts: list[str], input_type: str = "document") -> np.ndarray:
        for t in texts:
            phi.assert_clean(t)  # fail closed BEFORE anything leaves the process
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch):
            out.extend(self._post(texts[i:i + self.batch], input_type))
        try:
            return _normalise(np.asarray(out, dtype=np.float32))
        except (ValueError, TypeError) as e:
            raise EmbeddingUnavailable(f"voyage bad response: {type(e).__name__}") from e


def get_embedder() -> Embedder | None:
    """Embedder for the configured provider, or None for the default lexical path."""
    return VoyageEmbedder() if config.embedding_provider() == "voyage" else None
