"""Local persisted vector store: hashed sublinear-TF vectors (scipy sparse) + query-time IDF.

Free, offline, deterministic, no model download. Memory is ~O(nonzeros), so tens of
thousands of chunks fit easily; search is one sparse mat-vec. Only de-identified text
may be added: `add` refuses chunks that still match PHI patterns (fail closed).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Iterable

import numpy as np
import scipy.sparse as sp
from sklearn.feature_extraction.text import HashingVectorizer

from src import config, phi
from src.errors import EmbeddingUnavailable, IndexUnavailable, RedactionError

N_FEATURES = 2 ** 18
_TOKEN = r"[A-Za-z0-9](?:[A-Za-z0-9._\-]*[A-Za-z0-9])?"


def _vectorizer() -> HashingVectorizer:
    return HashingVectorizer(n_features=N_FEATURES, alternate_sign=False, norm=None, lowercase=True,
                             token_pattern=_TOKEN, ngram_range=(1, 2))


def text_fingerprint(texts, model: str) -> str:
    h = hashlib.sha256(model.encode())
    for t in texts:
        h.update(b"\x00" + t.encode("utf-8"))
    return h.hexdigest()


class VectorStore:
    def __init__(self):
        # Optional dense layer (opt-in, EMBEDDING_PROVIDER=voyage). None -> pure lexical.
        self.dense: np.ndarray | None = None      # (n, d) float32, rows aligned with self.meta
        self.dense_model: str = ""
        self.embedder = None                      # set by build_dense()/load_dense(); query-time embedder
        self.dense_note: str = ""                 # static note when the dense path was skipped
        self._vec = _vectorizer()
        self._blocks: list[sp.csr_matrix] = []
        self.meta: list[dict] = []
        self.df = np.zeros(N_FEATURES, dtype=np.int32)
        self._cols: dict[str, np.ndarray] = {}
        self._X: sp.csr_matrix | None = None

    def __len__(self) -> int:
        return len(self.meta)

    # ---- build ----
    def _embed_docs(self, texts: list[str]) -> sp.csr_matrix:
        X = self._vec.transform(texts).tocsr()
        X.data = 1.0 + np.log(X.data)  # sublinear tf
        norms = np.sqrt(np.asarray(X.multiply(X).sum(axis=1)).ravel())
        norms[norms == 0] = 1.0
        return (sp.diags(1.0 / norms) @ X).tocsr()

    def add(self, texts: Iterable[str], metas: Iterable[dict], batch: int = 2000) -> int:
        """Batch-add chunks. Raises RedactionError (adding nothing from that batch) on residual PHI."""
        texts, metas = list(texts), list(metas)
        if len(texts) != len(metas):
            raise ValueError("texts/metas length mismatch")
        for i in range(0, len(texts), batch):
            t, m = texts[i:i + batch], metas[i:i + batch]
            for x in t:
                phi.assert_clean(x)
            X = self._embed_docs(t)
            self.df += np.asarray((X > 0).sum(axis=0)).ravel().astype(np.int32)
            self._blocks.append(X)
            self.meta.extend({**md, "text": tx} for md, tx in zip(m, t))
        self._X, self._cols = None, {}
        return len(texts)

    @property
    def X(self) -> sp.csr_matrix:
        if self._X is None:
            self._X = sp.vstack(self._blocks).tocsr() if self._blocks else sp.csr_matrix((0, N_FEATURES))
            self._blocks = [self._X] if self._blocks else []
        return self._X

    def _col(self, key: str) -> np.ndarray:
        if key not in self._cols:
            col = np.empty(len(self.meta), dtype=object)
            col[:] = [m.get(key) for m in self.meta]
            self._cols[key] = col
        return self._cols[key]

    def mask(self, filters: dict | None) -> np.ndarray:
        mask = np.ones(len(self.meta), dtype=bool)
        for key, val in (filters or {}).items():
            vals = list(val) if isinstance(val, (list, tuple, set)) else [val]
            mask &= np.isin(self._col(key), vals)
        return mask

    # ---- dense layer ----
    def build_dense(self, embedder, batch: int = 2000) -> None:
        """Embed the (already redacted, PHI-scanned) indexed chunk texts. Raises EmbeddingUnavailable /
        RedactionError; on any failure the store is left lexical-only."""
        texts = [m["text"] for m in self.meta]
        parts = [embedder.embed(texts[i:i + batch], "document") for i in range(0, len(texts), batch)]
        vecs = np.vstack(parts).astype(np.float32) if parts else np.zeros((0, 0), np.float32)
        if len(vecs) != len(texts):
            raise EmbeddingUnavailable("embedding count mismatch")
        self.dense, self.dense_model, self.embedder = vecs, embedder.model, embedder

    def load_dense(self, directory: str | Path, embedder) -> None:
        """Attach saved dense vectors if present and fresh. Never raises; sets `dense_note` on skip."""
        self.dense, self.dense_note = None, ""
        f = Path(directory) / "dense.npz"
        try:
            if not f.exists():
                self.dense_note = "Dense index missing; using lexical retrieval. Rebuild with EMBEDDING_PROVIDER=voyage."
                return
            z = np.load(f, allow_pickle=False)
            vecs, model, fp = z["vectors"], str(z["model"]), str(z["fingerprint"])
            if (vecs.shape[0] != len(self.meta) or model != embedder.model
                    or fp != text_fingerprint((m["text"] for m in self.meta), model)):
                self.dense_note = "Dense index is stale (content or model changed); using lexical retrieval. Rebuild the index."
                return
            self.dense, self.dense_model, self.embedder = vecs.astype(np.float32), model, embedder
        except Exception as e:  # noqa: BLE001 - boundary: dense file
            self.dense, self.dense_note = None, f"Dense index unreadable ({type(e).__name__}); using lexical retrieval."

    def query_vector(self, query: str) -> np.ndarray | None:
        """Dense vector for the REDACTED query, or None (lexical fallback). Never raises. The raw query is
        redacted and re-scanned before it can leave the process; any redaction failure fails closed."""
        if self.dense is None or self.embedder is None or not query.strip():
            return None
        self.dense_note = ""
        try:
            safe = phi.assert_clean(phi.redact_text(query))
            v = self.embedder.embed([safe], "query")
            if v.shape != (1, self.dense.shape[1]):
                raise EmbeddingUnavailable("query vector dimension mismatch")
            return v[0]
        except RedactionError:
            self.dense_note = "Query withheld from the embedding provider (redaction); using lexical retrieval."
        except Exception as e:  # noqa: BLE001 - EmbeddingUnavailable and anything unexpected
            self.dense_note = f"Embedding provider unavailable ({type(e).__name__}); using lexical retrieval."
        return None

    # ---- search ----
    def search(self, query: str, k: int = 5, filters: dict | None = None,
               qvec: np.ndarray | None = None) -> list[tuple[float, dict]]:
        n = len(self.meta)
        if n == 0 or not query.strip():
            return []
        q = self._vec.transform([query]).tocsr()
        q.data = 1.0 + np.log(q.data)
        idf = np.log((1 + n) / (1 + self.df)) + 1.0
        q = sp.csr_matrix(q.multiply(idf))
        scores = np.asarray(self.X.dot(q.T).todense()).ravel()
        m = self.mask(filters)
        if qvec is not None and self.dense is not None and m.any():
            scores = self._fuse(scores, qvec, m)
        scores[~m] = -1.0
        k = min(k, n)
        top = np.argpartition(-scores, k - 1)[:k]
        top = top[np.argsort(-scores[top], kind="stable")]
        return [(float(scores[i]), self.meta[i]) for i in top if scores[i] > 0]

    def _fuse(self, lex: np.ndarray, qvec: np.ndarray, m: np.ndarray) -> np.ndarray:
        """fused = lex/max(lex) + w * minmax(cosine), over the role/filter-allowed rows only. Lexical keeps
        weight 1 so exact tokens (claim ids, member tokens, codes) still dominate; dense reorders the rest.
        Rows with no lexical overlap need cosine >= EMBEDDING_MIN_COSINE to be candidates at all."""
        cos = self.dense @ qvec.astype(np.float32)
        lmax = float(lex[m].max())
        lexn = lex / lmax if lmax > 0 else np.zeros_like(lex)
        lo, hi = float(cos[m].min()), float(cos[m].max())
        densen = (cos - lo) / (hi - lo) if hi > lo else np.zeros_like(lex)
        fused = lexn + config.embedding_dense_weight() * densen
        fused[(lex <= 0) & (cos < config.embedding_min_cosine())] = -1.0
        return fused

    def remove_claims(self, claim_ids: set[str]) -> int:
        keep = np.array([m.get("claim_id") not in claim_ids for m in self.meta], dtype=bool)
        removed = int((~keep).sum())
        if removed:
            X = self.X[keep]
            self.meta = [m for m, kp in zip(self.meta, keep) if kp]
            self._blocks, self._X, self._cols = [X], X, {}
            if self.dense is not None:
                self.dense = self.dense[keep]
            self.df = np.asarray((X > 0).sum(axis=0)).ravel().astype(np.int32)
        return removed

    # ---- persistence ----
    def save(self, directory: str | Path) -> None:
        d = Path(directory)
        try:
            d.mkdir(parents=True, exist_ok=True)
            sp.save_npz(d / "vectors.npz", self.X)
            with (d / "meta.jsonl").open("w", encoding="utf-8") as fh:
                for m in self.meta:
                    fh.write(json.dumps(m) + "\n")
            dense = d / "dense.npz"
            if self.dense is not None:
                np.savez(dense, vectors=self.dense, model=np.array(self.dense_model),
                         fingerprint=np.array(text_fingerprint((m["text"] for m in self.meta), self.dense_model)))
            elif dense.exists():
                dense.unlink()  # a lexical rebuild invalidates any old dense file
        except OSError as e:
            raise IndexUnavailable(f"cannot save index: {e}") from e

    @classmethod
    def load(cls, directory: str | Path) -> "VectorStore":
        d = Path(directory)
        try:
            vs = cls()
            X = sp.load_npz(d / "vectors.npz").tocsr()
            meta = [json.loads(l) for l in (d / "meta.jsonl").read_text(encoding="utf-8").splitlines() if l]
            if X.shape[0] != len(meta) or X.shape[1] != N_FEATURES:
                raise ValueError("index shape does not match metadata")
            vs._blocks, vs._X, vs.meta = [X], X, meta
            vs.df = np.asarray((X > 0).sum(axis=0)).ravel().astype(np.int32)
            return vs
        except (OSError, ValueError, KeyError, json.JSONDecodeError) as e:
            raise IndexUnavailable(f"cannot load index from {d}: {e}") from e
