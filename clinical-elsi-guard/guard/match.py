"""Own-words ISO 14971 SFMEA control retrieval via 384-dim embeddings and pgvector."""

from __future__ import annotations

import hashlib
import math
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

EMBEDDING_DIM = 384
DEFAULT_CATALOG_PATH = Path(__file__).resolve().parents[1] / "catalog" / "hazards.yaml"
DEFAULT_MINILM_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    {"a", "an", "and", "e", "for", "g", "in", "into", "of", "on", "or", "the", "to", "with"}
)
_WORD_WEIGHT = 1.0
_TRIGRAM_WEIGHT = 0.35

CONTROL_FIELDS = (
    "hazard_id",
    "failure_mode",
    "hazard",
    "harm",
    "severity",
    "probability",
    "risk_score",
    "control_measure",
    "clause_ref",
)


def load_hazards_catalog(path: Path | None = None) -> list[dict[str, Any]]:
    """Load the own-words SFMEA rows from ``catalog/hazards.yaml``."""
    with Path(path or DEFAULT_CATALOG_PATH).open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    hazards = data.get("hazards", [])
    if not isinstance(hazards, list):
        raise TypeError("catalog 'hazards' must be a list")
    return hazards


def hazard_document(row: dict[str, Any]) -> str:
    """Text embedded for one catalog row."""
    return (
        f"{row['id']} {row['failure_mode']} {row['hazard']} {row['harm']} "
        f"{row['control_measure']}"
    )


def _l2_normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0.0:
        return [0.0] * len(vector)
    return [v / norm for v in vector]


def _hashed_features(text: str) -> list[tuple[str, float]]:
    words = [w for w in _TOKEN_RE.findall(text.lower()) if w not in _STOPWORDS]
    features: list[tuple[str, float]] = [(f"w:{w}", _WORD_WEIGHT) for w in words]
    for word in words:
        padded = f"#{word}#"
        features.extend(
            (f"c:{padded[i : i + 3]}", _TRIGRAM_WEIGHT) for i in range(len(padded) - 2)
        )
    return features


def _deterministic_embedding(text: str) -> list[float]:
    """Zero-network signed feature hashing (BLAKE2b) over words and character 3-grams."""
    vector = [0.0] * EMBEDDING_DIM
    for feature, weight in _hashed_features(text):
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        bucket = int.from_bytes(digest[:4], "big") % EMBEDDING_DIM
        sign = 1.0 if digest[4] & 1 else -1.0
        vector[bucket] += sign * weight
    return _l2_normalize(vector)


@lru_cache(maxsize=2)
def _minilm_model(model_name: str) -> Any:
    from sentence_transformers import SentenceTransformer  # optional extra: [embeddings]

    return SentenceTransformer(model_name)


def embed_text(text: str, backend: str | None = None) -> list[float]:
    """Return an L2-normalised 384-dim embedding (``deterministic`` default, or ``minilm``)."""
    chosen = (backend or os.getenv("EMBEDDING_BACKEND", "deterministic")).strip().lower()
    if chosen == "minilm":
        model = _minilm_model(os.getenv("EMBEDDING_MODEL", DEFAULT_MINILM_MODEL))
        raw = model.encode(text, normalize_embeddings=True)
        vector = [float(v) for v in raw]
        if len(vector) != EMBEDDING_DIM:
            raise ValueError(f"MiniLM returned {len(vector)} dims, expected {EMBEDDING_DIM}")
        return _l2_normalize(vector)
    return _deterministic_embedding(text)


def to_pgvector(vector: list[float]) -> str:
    """Format a vector as a pgvector text literal (cast with ``::vector``)."""
    return f"[{','.join(f'{v:.6f}' for v in vector)}]"


_UPSERT_SQL = """
INSERT INTO hazard_controls (
    hazard_id, failure_mode, hazard, harm, severity, probability,
    control_measure, clause_ref, embedding
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::vector)
ON CONFLICT (hazard_id) DO UPDATE SET
    failure_mode = EXCLUDED.failure_mode,
    hazard = EXCLUDED.hazard,
    harm = EXCLUDED.harm,
    severity = EXCLUDED.severity,
    probability = EXCLUDED.probability,
    control_measure = EXCLUDED.control_measure,
    clause_ref = EXCLUDED.clause_ref,
    embedding = EXCLUDED.embedding
"""


def seed_hazard_controls(conn: Any, catalog_path: Path | None = None) -> int:
    """Embed and upsert every catalog row into ``hazard_controls``; returns rows written."""
    rows = load_hazards_catalog(catalog_path)
    params = [
        (
            row["id"],
            row["failure_mode"],
            row["hazard"],
            row["harm"],
            int(row["severity"]),
            int(row["probability"]),
            row["control_measure"],
            row["clause_ref"],
            to_pgvector(embed_text(hazard_document(row))),
        )
        for row in rows
    ]
    with conn.cursor() as cur:
        cur.executemany(_UPSERT_SQL, params)
    if not conn.autocommit:
        conn.commit()
    return len(params)


_NEAREST_SQL = """
SELECT hazard_id, failure_mode, hazard, harm, severity, probability, risk_score,
       control_measure, clause_ref,
       1 - (embedding <=> %s::vector) AS similarity
FROM hazard_controls
WHERE embedding IS NOT NULL
ORDER BY embedding <=> %s::vector
LIMIT %s
"""


def _row_to_control(row: dict[str, Any], similarity: float) -> dict[str, Any]:
    severity, probability = int(row["severity"]), int(row["probability"])
    return {
        "hazard_id": row["id"],
        "failure_mode": row["failure_mode"],
        "hazard": row["hazard"],
        "harm": row["harm"],
        "severity": severity,
        "probability": probability,
        "risk_score": severity * probability,
        "control_measure": row["control_measure"],
        "clause_ref": row["clause_ref"],
        "similarity": round(similarity, 6),
    }


def _nearest_in_memory(query_vec: list[float], top_k: int) -> list[dict[str, Any]]:
    scored = []
    for row in load_hazards_catalog():
        doc_vec = embed_text(hazard_document(row))
        similarity = sum(a * b for a, b in zip(query_vec, doc_vec, strict=True))
        scored.append(_row_to_control(row, similarity))
    scored.sort(key=lambda c: (-c["similarity"], c["hazard_id"]))
    return scored[:top_k]


def find_nearest_controls(conn: Any, query: str, top_k: int = 3) -> list[dict[str, Any]]:
    """Top-k nearest SFMEA controls (pgvector when ``conn`` is given, in-memory otherwise)."""
    top_k = max(int(top_k), 1)
    query_vec = embed_text(query)
    if conn is None:
        return _nearest_in_memory(query_vec, top_k)
    literal = to_pgvector(query_vec)
    with conn.cursor() as cur:
        cur.execute(_NEAREST_SQL, (literal, literal, top_k))
        rows = cur.fetchall()
    if not rows:  # table not seeded yet: degrade to the version-controlled catalog
        return _nearest_in_memory(query_vec, top_k)
    controls = []
    for row in rows:
        control = dict(zip(CONTROL_FIELDS, row[:-1], strict=True))
        control["similarity"] = round(float(row[-1]), 6)
        controls.append(control)
    return controls


def get_control(hazard_id: str) -> dict[str, Any] | None:
    """Catalog row for an exact hazard ID (similarity fixed at 1.0)."""
    for row in load_hazards_catalog():
        if row["id"] == hazard_id:
            return _row_to_control(row, 1.0)
    return None
