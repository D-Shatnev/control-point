"""Immutable configuration for construction-norm retrieval."""

from __future__ import annotations

from dataclasses import dataclass

from control_point.constants import (
    EMBED_MODEL,
    JOB_HEADERS_COLLECTION,
    JOBS_COLLECTION,
    QDRANT_HOST,
    QDRANT_PORT,
    RERANK_MODEL,
)
from control_point.rag.errors import RagConfigurationError


@dataclass(frozen=True, slots=True)
class RagSettings:
    """All connection, model and ranking constants for the current RAG algorithm."""

    qdrant_host: str
    qdrant_port: int
    jobs_collection: str
    headers_collection: str
    embedding_model: str
    rerank_model: str
    qdrant_timeout: int = 60
    top_k_leaves: int = 20
    top_k_headers: int = 10
    min_leaf_score: float = 0.85
    rerank_threshold: float = 0.965
    filter_bonus: float = 0.02
    high_confidence_score: float = 0.95
    min_word_length: int = 4
    index_schema_version: int = 1

    def __post_init__(self) -> None:
        """Reject unusable settings before creating heavy external dependencies."""
        required_strings = {
            "qdrant_host": self.qdrant_host,
            "jobs_collection": self.jobs_collection,
            "headers_collection": self.headers_collection,
            "embedding_model": self.embedding_model,
            "rerank_model": self.rerank_model,
        }
        if any(not isinstance(value, str) or not value.strip() for value in required_strings.values()):
            raise RagConfigurationError("RAG string settings must be non-empty")
        if self.qdrant_port <= 0 or self.qdrant_timeout <= 0:
            raise RagConfigurationError("Qdrant port and timeout must be positive")
        if self.top_k_leaves <= 0 or self.top_k_headers <= 0 or self.min_word_length <= 0:
            raise RagConfigurationError("RAG limits must be positive")


def get_rag_settings() -> RagSettings:
    """Load settings while preserving every pre-refactor default value."""
    return RagSettings(
        qdrant_host=QDRANT_HOST,
        qdrant_port=QDRANT_PORT,
        jobs_collection=JOBS_COLLECTION,
        headers_collection=JOB_HEADERS_COLLECTION,
        embedding_model=EMBED_MODEL,
        rerank_model=RERANK_MODEL,
    )
