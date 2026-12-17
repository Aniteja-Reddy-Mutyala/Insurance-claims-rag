import time

from src import retriever
from src.vectorstore import VectorStore
import pytest
from src.errors import IndexUnavailable


def test_filters_apply(corpus):
    hits = retriever.retrieve(corpus["vs"], "claim", "auditor", {"status": "denied", "doc_type": "claim"}, k=10)
    assert hits and all("Status: denied" in h.text for h in hits)
    assert retriever.retrieve(corpus["vs"], "claim", "auditor", {"evil_key": "x"}, k=3)  # unknown key ignored


def test_claim_id_in_query_ranks_first(corpus):
    cid = corpus["claims"][42].claim_id
    hits = retriever.retrieve(corpus["vs"], f"what happened with {cid}?", "adjuster", k=5)
    assert hits[0].claim_id == cid


def test_policy_retrieval_has_citation_source(corpus):
    hits = retriever.retrieve(corpus["vs"], "how long must HIPAA documentation be retained", "analyst", k=3)
    assert hits and all(h.doc_type == "policy" for h in hits[:1]) and hits[0].source


def test_save_load_roundtrip(corpus, tmp_path):
    corpus["vs"].save(tmp_path)
    vs2 = VectorStore.load(tmp_path)
    q = "denied claims prior authorization missing"
    assert [m["text"] for _, m in corpus["vs"].search(q, 5)] == [m["text"] for _, m in vs2.search(q, 5)]


def test_missing_or_corrupt_index_typed(tmp_path):
    with pytest.raises(IndexUnavailable):
        VectorStore.load(tmp_path / "nope")
    (tmp_path / "vectors.npz").write_bytes(b"junk")
    (tmp_path / "meta.jsonl").write_text("{}\n")
    with pytest.raises(IndexUnavailable):
        VectorStore.load(tmp_path)


def test_remove_claims(corpus):
    vs = VectorStore()
    vs.add(["Claim CLM1 denied", "Claim CLM2 paid"], [{"claim_id": "CLM1", "doc_type": "claim"}, {"claim_id": "CLM2", "doc_type": "claim"}])
    assert vs.remove_claims({"CLM1"}) == 1 and len(vs) == 1
    assert [m["claim_id"] for _, m in vs.search("Claim paid", 5)] == ["CLM2"]


@pytest.mark.parametrize("n_claims", [12000])
def test_scale_tens_of_thousands_of_chunks(tmp_path, n_claims):
    from src import ingest, synthetic
    from src.store import ClaimStore
    csv_path = tmp_path / "big.csv"
    synthetic.write_csv(csv_path, n=n_claims, seed=1)
    store = ClaimStore(tmp_path / "big.db")
    ingest.load_csv(csv_path, store)
    t = time.time()
    vs, rep = ingest.build_index(store)
    build_s = time.time() - t
    assert rep.chunks >= 15000 and rep.skipped_phi == []
    t = time.time()
    for _ in range(20):
        hits = retriever.retrieve(vs, "denied claims out-of-network provider", "auditor", {"status": "denied"}, k=5)
    per_query = (time.time() - t) / 20
    assert len(hits) == 5
    assert per_query < 1.0, f"search too slow: {per_query:.3f}s"
    print(f"\nscale: {len(vs)} chunks built in {build_s:.1f}s; {per_query * 1000:.0f} ms/query")
