"""Hybrid Vector Talent Store combining dense feature embeddings, SQLite persistence, and RRF."""
from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from app.config import settings
from app.core.embeddings import SemanticSimilarityEngine


def compute_dense_embedding(text: str, dim: int = settings.VECTOR_EMBEDDING_DIM) -> List[float]:
    """
    Compute a deterministic, L2-normalized dense embedding vector using signed token + bigram hashing.
    Runs 100% offline with zero external API latency and preserves technical terms (C++, C#, .NET).
    """
    cleaned = SemanticSimilarityEngine.clean_text(text or "")
    if not cleaned:
        return [0.0] * dim

    tokens = SemanticSimilarityEngine._tokenize_ngrams(cleaned)
    vec = [0.0] * dim
    for tok in tokens:
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        weight = 1.35 if " " in tok else 1.0
        vec[idx] += sign * weight

    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [v / norm for v in vec]


def cosine_similarity(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))


@dataclass
class IndexedCandidate:
    candidate_id: str
    name: str
    skills: List[str]
    raw_text: str
    embedding: List[float]
    metadata: Dict[str, str] = field(default_factory=dict)


class HybridTalentVectorStore:
    """Persistent SQLite-backed hybrid vector + lexical index using Reciprocal Rank Fusion (RRF)."""

    def __init__(self, dim: int = settings.VECTOR_EMBEDDING_DIM, db_path: str = "talent_vectors.db"):
        self.dim = dim
        self.db_path = db_path
        self._items: Dict[str, IndexedCandidate] = {}
        self._init_db()
        self._load_from_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        if self.db_path == ":memory:":
            return
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS talent_vectors (
                    candidate_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    skills_json TEXT NOT NULL,
                    raw_text TEXT NOT NULL,
                    embedding_json TEXT NOT NULL,
                    metadata_json TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _load_from_db(self) -> None:
        if self.db_path == ":memory:":
            return
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT candidate_id, name, skills_json, raw_text, embedding_json, metadata_json FROM talent_vectors"
            ).fetchall()
        for cid, name, skills_json, raw_text, emb_json, meta_json in rows:
            emb = json.loads(emb_json)
            if len(emb) != self.dim:
                emb = compute_dense_embedding(raw_text, dim=self.dim)
            self._items[cid] = IndexedCandidate(
                candidate_id=cid,
                name=name,
                skills=json.loads(skills_json),
                raw_text=raw_text,
                embedding=emb,
                metadata=json.loads(meta_json),
            )

    def upsert_candidate(
        self,
        candidate_id: str,
        name: str,
        raw_text: str,
        skills: Optional[List[str]] = None,
        metadata: Optional[Dict[str, str]] = None,
    ) -> None:
        if not candidate_id or not raw_text:
            return
        emb = compute_dense_embedding(raw_text, dim=self.dim)
        item = IndexedCandidate(
            candidate_id=candidate_id,
            name=name or "Anonymous Candidate",
            skills=list(skills or []),
            raw_text=raw_text,
            embedding=emb,
            metadata=dict(metadata or {}),
        )
        self._items[candidate_id] = item
        if self.db_path != ":memory:":
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO talent_vectors (candidate_id, name, skills_json, raw_text, embedding_json, metadata_json)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(candidate_id) DO UPDATE SET
                        name=excluded.name,
                        skills_json=excluded.skills_json,
                        raw_text=excluded.raw_text,
                        embedding_json=excluded.embedding_json,
                        metadata_json=excluded.metadata_json
                    """,
                    (
                        item.candidate_id,
                        item.name,
                        json.dumps(item.skills),
                        item.raw_text,
                        json.dumps(item.embedding),
                        json.dumps(item.metadata),
                    ),
                )
                conn.commit()

    def search_hybrid(
        self,
        query: str,
        required_skills: Optional[List[str]] = None,
        top_k: int = 5,
        rrf_k: int = 60,
    ) -> List[Dict[str, object]]:
        """
        Rank indexed candidates using Reciprocal Rank Fusion (RRF) of:
          1. Dense vector cosine similarity
          2. Lexical / exact technical skill coverage
        """
        if not self._items:
            return []

        q_emb = compute_dense_embedding(query or "", dim=self.dim)
        req_skills = [s.strip() for s in (required_skills or []) if s.strip()]
        if not req_skills and query:
            req_skills = [w for w in re.findall(r"[A-Za-z0-9+#./-]+", query) if len(w) > 1][:8]

        dense_scores: Dict[str, float] = {}
        lexical_scores: Dict[str, float] = {}

        for cid, item in self._items.items():
            dense_scores[cid] = max(0.0, cosine_similarity(q_emb, item.embedding))
            matched, _ = SemanticSimilarityEngine.extract_keywords_coverage(item.raw_text, req_skills)
            lex_ratio = (len(matched) / len(req_skills)) if req_skills else 0.0
            ngram_sim = SemanticSimilarityEngine.calculate_similarity(item.raw_text, query or "") / 100.0
            lexical_scores[cid] = 0.6 * lex_ratio + 0.4 * ngram_sim

        dense_rank = {
            cid: rank + 1
            for rank, (cid, _) in enumerate(sorted(dense_scores.items(), key=lambda x: x[1], reverse=True))
        }
        lexical_rank = {
            cid: rank + 1
            for rank, (cid, _) in enumerate(sorted(lexical_scores.items(), key=lambda x: x[1], reverse=True))
        }

        fused: List[Dict[str, object]] = []
        for cid, item in self._items.items():
            rrf_score = (1.0 / (rrf_k + dense_rank[cid])) + (1.0 / (rrf_k + lexical_rank[cid]))
            fused.append(
                {
                    "candidate_id": cid,
                    "name": item.name,
                    "skills": item.skills,
                    "rrf_score": round(rrf_score, 6),
                    "dense_similarity": round(dense_scores[cid] * 100.0, 2),
                    "lexical_score": round(lexical_scores[cid] * 100.0, 2),
                    "snippet": item.raw_text[:220].replace("\n", " "),
                }
            )

        fused.sort(key=lambda x: x["rrf_score"], reverse=True)
        return fused[: max(1, top_k)]

    def count(self) -> int:
        return len(self._items)


# Shared persistent talent pool vector index
talent_vector_store = HybridTalentVectorStore()
