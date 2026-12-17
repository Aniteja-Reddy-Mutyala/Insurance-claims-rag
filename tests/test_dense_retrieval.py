"""Opt-in dense (Voyage) retrieval: all offline with fake embedders / a fake urlopen. No network, no cost."""
import hashlib
import io
import json
import os
import urllib.error

import numpy as np
import pytest

from src import embeddings, ingest, phi, retriever
from src.errors import EmbeddingUnavailable, RedactionError
from src.vectorstore import VectorStore


class FakeEmbedder:
    """Deterministic char-trigram hashing into 128 dims (NOT the answer key); records every input."""
    model = "fake-1"

    def __init__(self, fail=False):
        self.seen: list[str] = []
        self.fail = fail

    def embed(self, texts, input_type="document"):
        if self.fail:
            raise EmbeddingUnavailable("boom")
        self.seen.extend(texts)
        out = np.zeros((len(texts), 128), dtype=np.float32)
        for i, t in enumerate(texts):
            t = t.lower()
            for j in range(len(t) - 2):
                out[i, int(hashlib.md5(t[j:j + 3].encode()).hexdigest(), 16) % 128] += 1.0
        n = np.linalg.norm(out, axis=1, keepdims=True)
        n[n == 0] = 1
        return out / n


@pytest.fixture()
def dense_vs(corpus):
    """Private copy of the corpus index with fake dense vectors attached."""
    vs = VectorStore()
    vs.add([m["text"] for m in corpus["vs"].meta], [{k: v for k, v in m.items() if k != "text"} for m in corpus["vs"].meta])
    emb = FakeEmbedder()
    vs.build_dense(emb)
    emb.seen.clear()
    return vs, emb


def test_default_provider_is_lexical(monkeypatch):
    monkeypatch.delenv("EMBEDDING_PROVIDER", raising=False)
    assert embeddings.get_embedder() is None
    monkeypatch.setenv("EMBEDDING_PROVIDER", "voyage")
    assert isinstance(embeddings.get_embedder(), embeddings.VoyageEmbedder)


def test_fusion_keeps_exact_lookups_and_filters(corpus, dense_vs):
    vs, _ = dense_vs
    c = corpus["claims"][3]
    hits = retriever.retrieve(vs, f"details of claim {c.claim_id}", "auditor", {"doc_type": "claim"}, k=3)
    assert hits[0].claim_id == c.claim_id
    # role filtering is applied before ranking on the dense path too
    for h in retriever.retrieve(vs, "denied prior authorization notes", "analyst", k=8):
        assert h.doc_type in ("claim", "policy")
    assert all(h.doc_type != "notes" for h in retriever.retrieve(vs, "adjuster note", "analyst", k=8))


def test_dense_reorders_lexically_tied_candidates(corpus, dense_vs):
    vs, emb = dense_vs
    q = "claims denied for no advance approval"
    lex = [h.text for h in retriever.retrieve(_lex_only(vs), q, "auditor", k=5)]
    fused = [h.text for h in retriever.retrieve(vs, q, "auditor", k=5)]
    assert fused and emb.seen and lex != fused  # dense signal actually changes the ranking


def _lex_only(vs):
    c = VectorStore()
    c.add([m["text"] for m in vs.meta], [{k: v for k, v in m.items() if k != "text"} for m in vs.meta])
    return c


def test_embedder_failure_falls_back_to_lexical(corpus, dense_vs):
    vs, _ = dense_vs
    vs.embedder = FakeEmbedder(fail=True)
    q = "denied claims diagnosis E11.9"
    got = [(h.claim_id, h.text) for h in retriever.retrieve(vs, q, "auditor", k=5)]
    ref = [(h.claim_id, h.text) for h in retriever.retrieve(_lex_only(vs), q, "auditor", k=5)]
    assert got == ref and "unavailable" in vs.dense_note


def test_no_dense_vectors_means_pure_lexical(corpus):
    vs = _lex_only(corpus["vs"])
    assert vs.query_vector("anything") is None


def test_stale_and_missing_dense_file_fall_back(corpus, dense_vs, tmp_path):
    vs, emb = dense_vs
    vs.save(tmp_path)
    fresh = VectorStore.load(tmp_path)
    fresh.load_dense(tmp_path, emb)
    assert fresh.dense is not None and fresh.dense.shape == vs.dense.shape
    fresh.meta[0]["text"] += " edited"   # same row count, different content
    fresh.load_dense(tmp_path, emb)
    assert fresh.dense is None and "stale" in fresh.dense_note
    other = FakeEmbedder()
    other.model = "other"
    fresh.meta[0]["text"] = fresh.meta[0]["text"].removesuffix(" edited")
    fresh.load_dense(tmp_path, other)
    assert fresh.dense is None and "stale" in fresh.dense_note
    (tmp_path / "dense.npz").unlink()
    fresh.load_dense(tmp_path, emb)
    assert fresh.dense is None and "missing" in fresh.dense_note


def test_lexical_save_removes_old_dense_file(corpus, dense_vs, tmp_path):
    vs, _ = dense_vs
    vs.save(tmp_path)
    assert (tmp_path / "dense.npz").exists()
    vs.dense = None
    vs.save(tmp_path)
    assert not (tmp_path / "dense.npz").exists()


def test_remove_claims_keeps_dense_aligned(corpus, dense_vs):
    vs, _ = dense_vs
    victim = corpus["claims"][0].claim_id
    vs.remove_claims({victim})
    assert vs.dense.shape[0] == len(vs)


# ---- leak tests: no raw PHI may reach the embedder ----
def test_build_sends_only_redacted_indexed_text(corpus, dense_vs):
    vs, _ = dense_vs
    rec = FakeEmbedder()
    vs.build_dense(rec)
    blob = "\n".join(rec.seen)
    assert rec.seen == [m["text"] for m in vs.meta]
    for c in corpus["claims"][:300]:
        for v in (c.member_name, c.ssn, c.phone, c.email, c.member_id, c.address, c.dob):
            assert not v or v not in blob
    assert phi.find_phi(blob) == []


def test_query_is_redacted_before_embedding(dense_vs):
    vs, emb = dense_vs
    retriever.retrieve(vs, "claims for SSN 912-34-5678 phone 415-555-0132 email jane@example.com", "auditor", k=3)
    sent = "\n".join(emb.seen)
    assert emb.seen
    for raw in ("912-34-5678", "415-555-0132", "jane@example.com"):
        assert raw not in sent


def test_redaction_failure_fails_closed(dense_vs, monkeypatch):
    vs, emb = dense_vs

    def boom(*a, **k):
        raise RedactionError("x")
    monkeypatch.setattr(phi, "redact_text", boom)
    assert vs.query_vector("anything at all") is None
    assert emb.seen == [] and "withheld" in vs.dense_note


def test_voyage_embedder_refuses_phi_before_any_request(monkeypatch):
    monkeypatch.setenv("VOYAGE_API_KEY", "k")
    calls = []
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: calls.append(1))
    with pytest.raises(RedactionError):
        embeddings.VoyageEmbedder().embed(["ssn 912-34-5678"])
    assert calls == []


# ---- the HTTP boundary ----
class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _ok(vecs):
    return _Resp(json.dumps({"data": [{"index": i, "embedding": v} for i, v in enumerate(vecs)]}).encode())


def test_voyage_request_shape_batching_and_key_not_in_errors(monkeypatch):
    monkeypatch.setenv("VOYAGE_API_KEY", "sekret-key")
    reqs = []

    def fake(req, timeout):
        reqs.append((req, timeout))
        n = len(json.loads(req.data)["input"])
        return _ok([[3.0, 4.0]] * n)
    monkeypatch.setattr("urllib.request.urlopen", fake)
    e = embeddings.VoyageEmbedder(model="m", url="http://x.test/v1", timeout=7, batch=2)
    out = e.embed(["a", "b", "c"], "query")
    assert len(reqs) == 2 and reqs[0][1] == 7 and out.shape == (3, 2)
    assert np.allclose(np.linalg.norm(out, axis=1), 1.0)
    body = json.loads(reqs[0][0].data)
    assert body == {"input": ["a", "b"], "model": "m", "input_type": "query"}
    assert reqs[0][0].get_header("Authorization") == "Bearer sekret-key"


def test_voyage_missing_key_timeout_http_and_bad_response(monkeypatch):
    e = embeddings.VoyageEmbedder(retry_sleep=0)
    monkeypatch.delenv("VOYAGE_API_KEY", raising=False)
    with pytest.raises(EmbeddingUnavailable):
        e.embed(["a"])
    monkeypatch.setenv("VOYAGE_API_KEY", "sekret-key")

    n = {"c": 0}

    def timeout(req, timeout):
        n["c"] += 1
        raise TimeoutError("slow")
    monkeypatch.setattr("urllib.request.urlopen", timeout)
    with pytest.raises(EmbeddingUnavailable) as ei:
        e.embed(["a"])
    assert n["c"] == 2 and "sekret-key" not in str(ei.value)  # retried exactly once

    def http401(req, timeout):
        raise urllib.error.HTTPError("u", 401, "no", {}, None)
    monkeypatch.setattr("urllib.request.urlopen", http401)
    with pytest.raises(EmbeddingUnavailable):
        e.embed(["a"])

    monkeypatch.setattr("urllib.request.urlopen", lambda r, timeout: _Resp(b"not json"))
    with pytest.raises(EmbeddingUnavailable):
        e.embed(["a"])
    monkeypatch.setattr("urllib.request.urlopen", lambda r, timeout: _ok([]))  # count mismatch
    with pytest.raises(EmbeddingUnavailable):
        e.embed(["a"])


def test_voyage_retry_once_then_succeeds(monkeypatch):
    monkeypatch.setenv("VOYAGE_API_KEY", "k")
    seq = [urllib.error.URLError("net"), None]

    def fake(req, timeout):
        if seq.pop(0):
            raise urllib.error.URLError("net")
        return _ok([[1.0, 0.0]])
    monkeypatch.setattr("urllib.request.urlopen", fake)
    assert embeddings.VoyageEmbedder(retry_sleep=0).embed(["a"]).shape == (1, 2)


def test_service_ask_survives_dead_embedder(corpus, dense_vs):
    from src.service import ClaimsService
    vs, _ = dense_vs
    vs.embedder = FakeEmbedder(fail=True)
    svc = ClaimsService(corpus["store"], vs, corpus["log"])
    r = svc.ask("u", "auditor", "denied claims for missing authorization")
    assert r.ok and any("lexical" in t for t in r.trace)


@pytest.mark.skipif(not os.environ.get("RUN_LIVE_EMBEDDING_TESTS"), reason="set RUN_LIVE_EMBEDDING_TESTS=1 (billed)")
def test_live_voyage_embedding():
    v = embeddings.VoyageEmbedder().embed(["Denial reason: Prior authorization missing."], "document")
    assert v.shape[0] == 1 and v.shape[1] > 0
