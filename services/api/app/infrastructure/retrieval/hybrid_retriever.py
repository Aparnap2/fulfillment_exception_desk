"""Hybrid lexical (PostgreSQL FTS) + semantic vector retrieval with Reciprocal Rank Fusion (RRF)."""

import hashlib
import math
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.infrastructure.database.models import RetrievedDocument

EMBEDDING_DIM = 64
TOKEN_RE = re.compile(r"[a-z0-9_-]+")


def compute_local_embedding(content: str) -> list[float]:
    """Deterministic 64-dim normalized semantic/lexical hash embedding (zero external API dependency)."""
    vec = [0.0] * EMBEDDING_DIM
    for tok in TOKEN_RE.findall(content.lower()):
        idx = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16) % EMBEDDING_DIM
        vec[idx] += 1.0
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0.0:
        return vec
    return [round(x / norm, 6) for x in vec]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=True))


@dataclass(frozen=True)
class RetrievedChunk:
    document_id: UUID
    source_type: str
    source_record_id: str
    provenance: str
    content: str
    observed_at: datetime
    retrieval_method: str
    score: float


class LexicalRetriever(ABC):
    """Interface for lexical search (interim PostgreSQL FTS; replaceable by ParadeDB pg_search BM25)."""

    @abstractmethod
    def search(
        self, db: Session, *, tenant_id: UUID, case_id: UUID | None, query: str, limit: int = 10
    ) -> list[RetrievedChunk]: ...


class VectorRetriever(ABC):
    """Interface for semantic vector search."""

    @abstractmethod
    def search(
        self, db: Session, *, tenant_id: UUID, case_id: UUID | None, query: str, limit: int = 10
    ) -> list[RetrievedChunk]: ...


class PostgresFTSLexicalRetriever(LexicalRetriever):
    """Interim PostgreSQL full-text search (ts_rank_cd) — not BM25; replaceable by ParadeDB pg_search."""

    def search(
        self, db: Session, *, tenant_id: UUID, case_id: UUID | None, query: str, limit: int = 10
    ) -> list[RetrievedChunk]:
        if not query.strip():
            return []
        case_clause = "AND case_id = CAST(:cid AS uuid)" if case_id is not None else ""
        sql = f"""
            SELECT id, source_type, source_record_id, provenance, content, observed_at,
                   ts_rank_cd(to_tsvector('english', content), plainto_tsquery('english', :q)) AS score
            FROM retrieved_documents
            WHERE tenant_id = CAST(:tid AS uuid)
              {case_clause}
              AND to_tsvector('english', content) @@ plainto_tsquery('english', :q)
            ORDER BY score DESC
            LIMIT :lim
        """
        params: dict[str, object] = {"tid": str(tenant_id), "q": query, "lim": limit}
        if case_id is not None:
            params["cid"] = str(case_id)
        rows = db.execute(text(sql), params).fetchall()
        return [
            RetrievedChunk(
                document_id=row.id,
                source_type=row.source_type,
                source_record_id=row.source_record_id,
                provenance=row.provenance,
                content=row.content,
                observed_at=row.observed_at,
                retrieval_method="postgres_fts",
                score=float(row.score),
            )
            for row in rows
        ]


class CosineVectorRetriever(VectorRetriever):
    """Tenant-scoped vector retriever over stored document embeddings."""

    def search(
        self, db: Session, *, tenant_id: UUID, case_id: UUID | None, query: str, limit: int = 10
    ) -> list[RetrievedChunk]:
        q_vec = compute_local_embedding(query)
        stmt = select(RetrievedDocument).where(RetrievedDocument.tenant_id == tenant_id)
        if case_id is not None:
            stmt = stmt.where(RetrievedDocument.case_id == case_id)
        docs = db.scalars(stmt.limit(200)).all()
        scored: list[RetrievedChunk] = []
        for doc in docs:
            sim = cosine_similarity(q_vec, doc.embedding_json)
            if sim > 0.0:
                scored.append(
                    RetrievedChunk(
                        document_id=doc.id,
                        source_type=doc.source_type,
                        source_record_id=doc.source_record_id,
                        provenance=doc.provenance,
                        content=doc.content,
                        observed_at=doc.observed_at,
                        retrieval_method="vector_cosine",
                        score=sim,
                    )
                )
        scored.sort(key=lambda c: c.score, reverse=True)
        return scored[:limit]


class HybridRetriever:
    """Combines lexical and vector retrievers via Reciprocal Rank Fusion (k=60)."""

    def __init__(
        self,
        lexical: LexicalRetriever | None = None,
        vector: VectorRetriever | None = None,
        rrf_k: int = 60,
    ) -> None:
        self.lexical = lexical or PostgresFTSLexicalRetriever()
        self.vector = vector or CosineVectorRetriever()
        self.rrf_k = rrf_k

    def search(
        self,
        db: Session,
        *,
        tenant_id: UUID,
        case_id: UUID | None,
        query: str,
        top_k: int = 5,
    ) -> list[RetrievedChunk]:
        lex_hits = self.lexical.search(
            db, tenant_id=tenant_id, case_id=case_id, query=query, limit=top_k * 2
        )
        vec_hits = self.vector.search(
            db, tenant_id=tenant_id, case_id=case_id, query=query, limit=top_k * 2
        )

        rrf_scores: dict[UUID, float] = {}
        chunks_by_id: dict[UUID, RetrievedChunk] = {}

        for rank, chunk in enumerate(lex_hits, start=1):
            rrf_scores[chunk.document_id] = rrf_scores.get(chunk.document_id, 0.0) + (
                1.0 / (self.rrf_k + rank)
            )
            chunks_by_id[chunk.document_id] = chunk

        for rank, chunk in enumerate(vec_hits, start=1):
            rrf_scores[chunk.document_id] = rrf_scores.get(chunk.document_id, 0.0) + (
                1.0 / (self.rrf_k + rank)
            )
            chunks_by_id.setdefault(chunk.document_id, chunk)

        ranked_ids = sorted(rrf_scores.keys(), key=lambda did: rrf_scores[did], reverse=True)
        results: list[RetrievedChunk] = []
        seen_records: set[str] = set()
        for did in ranked_ids:
            ch = chunks_by_id[did]
            if ch.source_record_id in seen_records:
                continue
            seen_records.add(ch.source_record_id)
            results.append(
                RetrievedChunk(
                    document_id=ch.document_id,
                    source_type=ch.source_type,
                    source_record_id=ch.source_record_id,
                    provenance=ch.provenance,
                    content=ch.content,
                    observed_at=ch.observed_at,
                    retrieval_method="hybrid_rrf",
                    score=round(rrf_scores[did], 6),
                )
            )
            if len(results) >= top_k:
                break
        return results


hybrid_retriever = HybridRetriever()


def index_document(
    db: Session,
    *,
    tenant_id: UUID,
    case_id: UUID | None,
    source_type: str,
    source_record_id: str,
    provenance: str,
    content: str,
    observed_at: datetime,
) -> RetrievedDocument:
    """Index an unstructured evidence/complaint document for hybrid retrieval."""
    doc = RetrievedDocument(
        tenant_id=tenant_id,
        case_id=case_id,
        source_type=source_type,
        source_record_id=source_record_id,
        provenance=provenance,
        content=content,
        embedding_json=compute_local_embedding(content),
        observed_at=observed_at,
    )
    db.add(doc)
    db.flush()
    return doc
