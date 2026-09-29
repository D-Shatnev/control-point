"""Stable exception hierarchy for retrieval configuration, index and payload errors."""

from __future__ import annotations


class RagError(Exception):
    """Base error raised at the RAG integration boundary."""


class RagConfigurationError(RagError):
    """RAG settings are missing or inconsistent."""


class RagConnectionError(RagError):
    """Qdrant is unavailable or a required collection does not exist."""


class RagIndexError(RagError):
    """An index build cannot safely create or replace its collections."""


class RagPayloadError(RagError):
    """A retrieved Qdrant payload cannot be converted to the PPR contract."""
