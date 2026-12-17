"""Offline tests for scripts/run_hard_voyage.py with a deterministic fake embedder (no network, no .env).
DATA_DIR and the script's DOCS are redirected to tmp_path; the real data/, logs/ and docs/ are untouched."""
import hashlib
import importlib.util
import os
import shutil
from pathlib import Path

import numpy as np
import pytest

from src import embeddings, evaluation_hard as eh, ingest
from src.errors import EmbeddingUnavailable
from src.vectorstore import VectorStore

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "run_hard_voyage.py"
DIM = 32


class FakeEmbedder:
    model = "fake-embed-1"

    def __init__(self, fail_queries=False, fail_after=None):
        self.fail_queries, self.fail_after, self.query_calls = fail_queries, fail_after, 0
        self.fail_only = None  # fail exactly this (1-based) query call
        self.fail_once_text = None  # fail the first embedding of this query text only

    def embed(self, texts, input_type="document"):
        if input_type == "query":
            self.query_calls += 1
            if self.fail_once_text is not None and texts[0].lower() == self.fail_once_text.lower():
                self.fail_once_text = None
                raise EmbeddingUnavailable("fake transient failure")
            if self.query_calls == self.fail_only or self.fail_queries or (self.fail_after is not None and self.query_calls > self.fail_after):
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
def hv(corpus, tmp_path, monkeypatch):
    data = tmp_path / "data"
    (data / "index").mkdir(parents=True)
    shutil.copy(corpus["dir"] / "claims.db", data / "claims.db")
    monkeypatch.setenv("DATA_DIR", str(data))
    corpus["vs"].save(data / "index")
    docs = tmp_path / "docs"
    docs.mkdir()
    spec = importlib.util.spec_from_file_location("run_hard_voyage_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "DOCS", docs)

    def attach(emb, build=True):
        monkeypatch.setattr(embeddings, "get_embedder", lambda: emb)
        if build:
            vs = VectorStore.load(ingest.index_dir())
            vs.build_dense(FakeEmbedder())
            vs.save(ingest.index_dir())

    return mod, docs, attach


def test_no_provider_returns_2(hv, capsys):
    mod, docs, attach = hv
    attach(None, build=False)
    assert mod.main(5, 40) == 2
    assert list(docs.iterdir()) == []
    assert "EMBEDDING_PROVIDER" in capsys.readouterr().out


def test_missing_dense_returns_2_and_never_builds(hv):
    mod, docs, attach = hv
    emb = FakeEmbedder()
    attach(emb, build=False)
    assert mod.main(5, 40) == 2
    assert emb.query_calls == 0 and not (Path(ingest.index_dir()) / "dense.npz").exists()
    assert list(docs.iterdir()) == []


def test_stale_dense_returns_2(hv):
    mod, docs, attach = hv
    attach(FakeEmbedder())
    stale = FakeEmbedder()
    stale.model = "other-model"
    attach(stale, build=False)
    assert mod.main(5, 40) == 2
    assert list(docs.iterdir()) == []


def test_preflight_failure_returns_1(hv, capsys):
    mod, docs, attach = hv
    attach(FakeEmbedder())
    attach(FakeEmbedder(fail_queries=True), build=False)
    assert mod.main(5, 40) == 1
    assert "ABORT pre-flight" in capsys.readouterr().out
    assert list(docs.iterdir()) == []


def test_mid_run_failure_returns_1_and_writes_nothing(hv, capsys):
    mod, docs, attach = hv
    attach(FakeEmbedder())
    attach(FakeEmbedder(fail_after=5), build=False)  # pre-flight + a few queries succeed, then it fails
    assert mod.main(5, 40) == 1
    assert "query embeddings failed" in capsys.readouterr().out
    assert list(docs.iterdir()) == []


def test_success_writes_only_its_doc_and_restores_env(hv, monkeypatch):
    mod, docs, attach = hv
    monkeypatch.delenv("EMBEDDING_DENSE_WEIGHT", raising=False)
    monkeypatch.delenv("EMBEDDING_MIN_COSINE", raising=False)
    before = dict(os.environ)
    attach(FakeEmbedder())
    assert mod.main(5, 40) == 0
    assert dict(os.environ) == before
    assert [p.name for p in docs.iterdir()] == ["RETRIEVAL_EVAL_HARD_VOYAGE.md"]
    text = (docs / "RETRIEVAL_EVAL_HARD_VOYAGE.md").read_text()
    for needle in ("| tune | para_multi |", "| heldout | para_multi |", "No kind below lexical",
                   "Negative kind", "sub-kind counts are small", "Dense path exercised on negative queries"):
        assert needle.lower() in text.lower(), needle
    assert "had a query vector" in text


def test_cache_never_stores_none(hv, corpus, monkeypatch):
    """One transient failure must not be cached: the same query seen again is re-embedded and gets a vector."""
    mod, docs, attach = hv
    attach(FakeEmbedder())
    flaky = FakeEmbedder()
    neg = next(c["query"] for c in eh.build_hard_cases(corpus["store"], 40, 0) if c["kind"] == "negative")
    flaky.fail_once_text = neg  # searched twice (ask + raw retrieve)
    attach(flaky, build=False)
    seen = {}
    orig = VectorStore.search

    def spy(self, query, k=5, filters=None, qvec=None):
        if self.dense is not None:  # fused run only (the lexical baseline runs with dense off)
            seen.setdefault(query, []).append(qvec is not None)
        return orig(self, query, k=k, filters=filters, qvec=qvec)

    monkeypatch.setattr(VectorStore, "search", spy)
    assert mod.main(5, 40) == 1  # a failure was counted -> nothing written
    assert list(docs.iterdir()) == []
    # the failed query (negative queries are searched twice: ask + retrieve) was retried, not cached as None
    retried = [q for q, v in seen.items() if False in v and True in v[v.index(False):]]
    assert sum(False in v for v in seen.values()) == 1
    assert retried


def test_baseline_equals_lexical_hard_suite(hv, corpus, monkeypatch):
    mod, docs, attach = hv
    attach(FakeEmbedder())
    captured = {}
    orig = eh.run_hard_eval

    def spy(*a, **kw):
        r = orig(*a, **kw)
        captured.setdefault("runs", []).append((kw["vs"] if "vs" in kw else a[1], r))
        return r

    monkeypatch.setattr(eh, "run_hard_eval", spy)
    assert mod.main(5, 40) == 0
    lex_run = captured["runs"][0][1]
    direct = eh.run_hard_eval(corpus["store"], corpus["vs"], k=5, n_per_kind=40, seed=0)
    for sp in eh.SPLITS:
        assert lex_run[sp] == direct[sp]
    # and the fused run differs somewhere (dense actually reached fusion)
    assert captured["runs"][1][1]["tune"] != lex_run["tune"] or captured["runs"][1][1]["heldout"] != lex_run["heldout"]
