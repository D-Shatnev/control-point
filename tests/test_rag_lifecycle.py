"""Tests for process-reused RAG resources."""

from __future__ import annotations

from control_point.rag import searcher


def test_get_searcher_reuses_loaded_resources(monkeypatch) -> None:
    """One process creates the Qdrant and embedding stack only once."""
    created: list[object] = []

    class FakeSearcher:
        """Avoid external Qdrant and transformer initialization in this unit test."""

        def __init__(self) -> None:
            created.append(self)

    searcher.get_searcher.cache_clear()
    monkeypatch.setattr(searcher, "Searcher", FakeSearcher)

    assert searcher.get_searcher() is searcher.get_searcher()
    assert len(created) == 1
    searcher.get_searcher.cache_clear()
