"""Orchestration entry points. Never raise; every external boundary degrades to a static answer.

Fail-closed guards: unknown role, redaction failure, residual PHI in output, audit-log failure.
"""
from __future__ import annotations

from types import SimpleNamespace

from src import answer, audit, phi, rbac, retriever
from src.errors import AccessDenied, AuditUnavailable, RedactionError, StoreUnavailable
from src.store import ClaimStore
from src.vectorstore import VectorStore


class ClaimsService:
    def __init__(self, store: ClaimStore | None, vs: VectorStore | None, log: audit.AuditLog | None = None):
        self.store, self.vs, self.log = store, vs, log or audit.AuditLog()

    def _audit(self, user, role, action, outcome, resources=None, detail=None) -> bool:
        try:
            self.log.append(user, role, action, outcome, resources, detail)
            return True
        except AuditUnavailable:
            return False

    def authorize(self, user: str, role: str, action: str) -> bool:
        """Role check for actions that live outside the service (e.g. ingestion). Denials are audited."""
        try:
            rbac.require(role, action)
            return True
        except AccessDenied:
            self._audit(user, str(role), action, "denied")
            return False

    def ask(self, user: str, role: str, question: str, filters: dict | None = None, k: int = 5,
            provider: str | None = None) -> SimpleNamespace:
        res = SimpleNamespace(answer="", citations=[], hits=[], ok=False, provider="none", trace=[])
        fp = audit.query_fingerprint(question)
        try:
            rbac.require(role, "search")
        except AccessDenied as e:
            self._audit(user, str(role), "search", "denied", detail=fp)
            res.answer, res.trace = "Access denied.", [f"denied: {e}"]
            return res
        try:
            hits = retriever.retrieve(self.vs, question, role, filters, k)
        except Exception as e:  # noqa: BLE001 - boundary: retrieval
            self._audit(user, role, "search", "error", detail={**fp, "error": type(e).__name__})
            res.answer = "Search is unavailable (index missing or unreadable). Rebuild it on the Ingestion page."
            res.trace = [f"retrieval error: {type(e).__name__}"]
            return res
        dense_note = getattr(self.vs, "dense_note", "") if self.vs is not None else ""
        hits, notice = answer.apply_query_guards(question, hits, filters, role)
        gen = answer.generate(question, hits, provider)
        if notice:
            gen.answer = f"{notice}\n\n{gen.answer}" if hits else notice
        try:  # last-line PHI scan on whatever we are about to show (fail closed)
            phi.assert_clean(gen.answer)
        except RedactionError:
            gen.answer, gen.provider, gen.note = answer.WITHHELD_MSG, "withheld", "output scan failed"
        ids = sorted({h.claim_id for h in hits if h.claim_id})
        if not self._audit(user, role, "search", "ok", ids, {**fp, "k": k, "filters": sorted((filters or {}).keys()),
                                                              "provider": gen.provider}):
            res.answer, res.trace = "Answer withheld: audit log unavailable.", ["audit failure (fail closed)"]
            return res
        res.answer, res.hits, res.citations = gen.answer, hits, ids
        res.provider, res.ok = gen.provider, True
        res.trace = [f"role={role}", f"hits={len(hits)}", f"provider={gen.provider}"] + ([gen.note] if gen.note else []) + ([dense_note] if dense_note else [])
        return res

    def get_claim(self, user: str, role: str, claim_id: str) -> SimpleNamespace:
        res = SimpleNamespace(ok=False, record=None, error="")
        try:
            rbac.require(role, "view_claim")
        except AccessDenied:
            self._audit(user, str(role), "view_claim", "denied", [claim_id])
            res.error = "Access denied."
            return res
        try:
            claim = self.store.get(claim_id) if self.store else None
        except StoreUnavailable:
            self._audit(user, role, "view_claim", "error", [claim_id])
            res.error = "Claim store unavailable."
            return res
        if claim is None:
            self._audit(user, role, "view_claim", "not_found", [claim_id])
            res.error = "Claim not found."
            return res
        # Audit BEFORE disclosure: if the log cannot record the access, nothing is shown.
        if not self._audit(user, role, "view_claim", "ok", [claim_id]):
            res.error = "Withheld: audit log unavailable."
            return res
        res.record, res.ok = rbac.project_claim(claim, role), True
        return res

    def audit_view(self, user: str, role: str, limit: int = 200) -> SimpleNamespace:
        res = SimpleNamespace(ok=False, entries=[], chain_ok=False, bad_index=None, error="")
        try:
            rbac.require(role, "view_audit")
        except AccessDenied:
            self._audit(user, str(role), "view_audit", "denied")
            res.error = "Access denied."
            return res
        try:
            res.entries = self.log.read(limit)
            res.chain_ok, res.bad_index = self.log.verify()
            res.ok = True
            self._audit(user, role, "view_audit", "ok")
        except AuditUnavailable as e:
            res.error = str(e)
        return res


def data_signature(data_dir=None) -> tuple:
    """(mtime_ns, size) of the store and index files. Changes whenever data is rebuilt outside the UI,
    so a cached service keyed on it never goes stale. Never raises."""
    from pathlib import Path
    from src import config
    d = Path(data_dir) if data_dir else config.data_dir()
    sig = []
    for rel in ("claims.db", "index/vectors.npz", "index/meta.jsonl", "index/dense.npz"):
        try:
            st = (d / rel).stat()
            sig.append((rel, st.st_mtime_ns, st.st_size))
        except OSError:
            sig.append((rel, None, None))
    return tuple(sig)


def load_service(data_dir=None) -> tuple[ClaimsService, dict]:
    """Open store + saved index. Never raises: missing pieces yield None and a status dict."""
    from pathlib import Path
    from src import config, ingest
    d = Path(data_dir) if data_dir else config.data_dir()
    status = {"store": False, "index": False, "claims": 0, "chunks": 0, "errors": []}
    store = vs = None
    try:
        if (d / "claims.db").exists():
            store = ClaimStore(d / "claims.db")
            status["store"], status["claims"] = True, store.count()
    except StoreUnavailable as e:
        status["errors"].append(f"store: {e}")
    try:
        if (d / "index" / "vectors.npz").exists():
            vs = VectorStore.load(d / "index")
            status["index"], status["chunks"] = True, len(vs)
            from src import embeddings
            emb = embeddings.get_embedder()  # None unless EMBEDDING_PROVIDER=voyage (no network here)
            if emb is not None:
                vs.load_dense(d / "index", emb)
                status["dense"] = vs.dense is not None
                status["dense_note"] = vs.dense_note
    except Exception as e:  # noqa: BLE001
        status["errors"].append(f"index: {e}")
    return ClaimsService(store, vs, audit.AuditLog()), status
