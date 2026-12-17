"""Offline tests for scripts/sweep_fusion.py with a deterministic fake embedder (no network, no .env).

The script is loaded via importlib; DATA_DIR and its DOCS output are redirected to tmp_path, so the real
data/, logs/ and docs/ are never touched. The grid is shrunk by overriding module WEIGHTS/COSINES.
"""
import hashlib
import importlib.util
import shutil
from pathlib import Path

import numpy as np
import pytest

from src import embeddings, ingest
from src.errors import EmbeddingUnavailable
from src.vectorstore import VectorStore

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "sweep_fusion.py"
DIM = 32


class FakeEmbedder:
    """Deterministic hashed bag-of-words embedder; same interface as the real one."""
    model = "fake-embed-1"

    def __init__(self, fail_queries: bool = False):
        self.fail_queries = fail_queries
        self.query_calls = 0

    def embed(self, texts, input_type="document"):
        if input_type == "query":
            self.query_calls += 1
            if self.fail_queries:
                raise EmbeddingUnavailable("fake failure")
        out = np.zeros((len(texts), DIM), dtype=np.float32)
        for i, t in enumerate(texts):
            for w in t.lower().split():
                h = int(hashlib.md5(w.encode()).hexdigest(), 16)
                out[i, h % DIM] += 1.0 if (h >> 8) % 2 else -1.0
        n = np.linalg.norm(out, axis=1, keepdims=True)
        n[n == 0] = 1.0
        return (out / n).astype(np.float32)


@pytest.fixture
def sweep(corpus, tmp_path, monkeypatch):
    data = tmp_path / "data"
    (data / "index").mkdir(parents=True)
    shutil.copy(corpus["dir"] / "claims.db", data / "claims.db")
    monkeypatch.setenv("DATA_DIR", str(data))
    for k in ("EMBEDDING_DENSE_WEIGHT", "EMBEDDING_MIN_COSINE"):  # script writes os.environ; restore after
        monkeypatch.setenv(k, "0.5")
    corpus["vs"].save(data / "index")  # lexical only
    docs = tmp_path / "docs"
    docs.mkdir()
    spec = importlib.util.spec_from_file_location("sweep_fusion_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "DOCS", docs)
    monkeypatch.setattr(mod, "WEIGHTS", (0.5, 2.0))
    monkeypatch.setattr(mod, "COSINES", (0.0, 0.5))

    def attach(emb, build=True):
        monkeypatch.setattr(embeddings, "get_embedder", lambda: emb)
        if build:
            vs = VectorStore.load(ingest.index_dir())
            vs.build_dense(FakeEmbedder())
            vs.save(ingest.index_dir())

    return mod, docs, attach


def test_no_provider_returns_2_and_writes_nothing(sweep, capsys):
    mod, docs, attach = sweep
    attach(None, build=False)
    assert mod.main(5) == 2
    assert list(docs.iterdir()) == []
    assert "EMBEDDING_PROVIDER" in capsys.readouterr().out


def test_missing_dense_vectors_returns_2(sweep):
    mod, docs, attach = sweep
    attach(FakeEmbedder(), build=False)  # no dense.npz saved
    assert mod.main(5) == 2
    assert list(docs.iterdir()) == []


def test_stale_dense_vectors_returns_2(sweep):
    mod, docs, attach = sweep
    attach(FakeEmbedder())
    stale = FakeEmbedder()
    stale.model = "other-model"  # model changed -> dense index stale
    attach(stale, build=False)
    assert mod.main(5) == 2
    assert list(docs.iterdir()) == []


def test_preflight_abort_when_embedder_fails(sweep, capsys):
    mod, docs, attach = sweep
    attach(FakeEmbedder())
    attach(FakeEmbedder(fail_queries=True), build=False)
    assert mod.main(5) == 1
    assert list(docs.iterdir()) == []
    assert "ABORT pre-flight" in capsys.readouterr().out


def test_baseline_not_poisoned_by_query_cache(sweep, monkeypatch):
    """Regression: failed/None query vectors were cached, so fused runs silently equalled lexical."""
    mod, docs, attach = sweep
    emb = FakeEmbedder()
    attach(emb)
    qvecs = []
    orig = VectorStore.search

    def spy(self, query, k=5, filters=None, qvec=None):
        qvecs.append(qvec)
        return orig(self, query, k=k, filters=filters, qvec=qvec)

    monkeypatch.setattr(VectorStore, "search", spy)
    assert mod.main(5) == 0
    assert emb.query_calls > 0  # real query embeddings were requested
    assert any(q is not None for q in qvecs)  # and actually reached fusion
    text = (docs / "FUSION_SWEEP.md").read_text()
    rows = [ln for ln in text.splitlines() if ln.startswith("| 0.") or ln.startswith("| 2.")]
    assert len(rows) == 4  # 2 weights x 2 cosines, all fused rows reported


def test_writes_docs_table_when_it_works(sweep):
    mod, docs, attach = sweep
    attach(FakeEmbedder())
    assert mod.main(5) == 0
    text = (docs / "FUSION_SWEEP.md").read_text()
    assert "| weight | min cosine |" in text
    assert "lexical baseline seed 0" in text
    assert "Held-out seed 1" in text or "No setting kept every kind" in text
    assert [p.name for p in docs.iterdir()] == ["FUSION_SWEEP.md"]
