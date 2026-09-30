"""Contract tests for the construction-norm retrieval algorithm."""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import pytest

from control_point.rag import RagConnectionError, RagPayloadError, RagSettings, Searcher
from control_point.rag.errors import RagIndexError
from control_point.rag.indexing import RagIndexBuilder


@dataclass(frozen=True, slots=True)
class FakeHit:
    """Minimal immutable Qdrant result used by retrieval tests."""

    id: int | str
    score: float
    payload: dict[str, Any]


@dataclass(frozen=True, slots=True)
class FakeQueryResult:
    """Minimal Qdrant query response."""

    points: list[FakeHit]


class FakeQdrant:
    """Scripted Qdrant gateway that records the preserved query sequence."""

    def __init__(self, query_results: list[list[FakeHit]], existing: set[str] | None = None) -> None:
        self.query_results = list(query_results)
        self.existing = existing or {"jobs", "headers"}
        self.calls: list[dict[str, object]] = []

    def collection_exists(self, collection_name: str) -> bool:
        """Return configured collection availability."""
        return collection_name in self.existing

    def query_points(self, **kwargs: object) -> FakeQueryResult:
        """Return the next scripted result and retain its request for assertions."""
        self.calls.append(kwargs)
        return FakeQueryResult(self.query_results.pop(0))


class FakeEmbeddingModel:
    """Embedding implementation independent from sentence-transformers weights."""

    def encode(self, _text: str, *, normalize_embeddings: bool) -> SimpleNamespace:
        """Return a stable vector while asserting the existing normalization option."""
        assert normalize_embeddings is True
        return SimpleNamespace(tolist=lambda: [0.1, 0.2])


class FakeMorphology:
    """Morphology implementation whose normal form is the input token itself."""

    def parse(self, word: str) -> list[SimpleNamespace]:
        """Return one parse candidate compatible with the token guard."""
        return [SimpleNamespace(normal_form=word)]


class FakeReranker:
    """Reranker that returns configured scores and records candidate pairs."""

    def __init__(self, scores: list[float]) -> None:
        self.scores = scores
        self.pairs: list[tuple[str, str]] = []

    def predict(self, pairs: list[tuple[str, str]]) -> list[float]:
        """Return the configured scores for the current candidate order."""
        self.pairs = pairs
        return self.scores


class FakeIndexClient:
    """In-memory Qdrant write gateway used to verify index lifecycle and IDs."""

    def __init__(self, existing: set[str] | None = None) -> None:
        self.existing = existing or set()
        self.deleted: list[str] = []
        self.created: list[str] = []
        self.payload_indexes: list[tuple[str, str]] = []
        self.upserts: list[tuple[str, list[object]]] = []

    def collection_exists(self, collection_name: str) -> bool:
        """Return whether the fake collection exists."""
        return collection_name in self.existing

    def delete_collection(self, collection_name: str) -> None:
        """Record explicit destructive replacement."""
        self.deleted.append(collection_name)
        self.existing.remove(collection_name)

    def create_collection(self, *, collection_name: str, vectors_config: object) -> None:
        """Record collection creation after the caller has chosen replacement."""
        assert vectors_config.size == 2
        self.created.append(collection_name)
        self.existing.add(collection_name)

    def create_payload_index(self, collection_name: str, field_name: str, field_schema: object) -> None:
        """Record each required runtime payload index."""
        assert field_schema is not None
        self.payload_indexes.append((collection_name, field_name))

    def upsert(self, collection_name: str, points: list[object]) -> None:
        """Record bounded point batches."""
        self.upserts.append((collection_name, points))


class FakeIndexEmbeddingModel:
    """Index embedding model with a fixed dimension and vector."""

    def get_embedding_dimension(self) -> int:
        """Return the test vector dimension."""
        return 2

    def encode(self, text: str, *, normalize_embeddings: bool) -> SimpleNamespace:
        """Return a deterministic vector while retaining the input for assertions."""
        assert normalize_embeddings is True
        return SimpleNamespace(tolist=lambda: [float(len(text)), 1.0])


def settings() -> RagSettings:
    """Create small deterministic settings preserving production ranking defaults."""
    return RagSettings(
        qdrant_host="qdrant",
        qdrant_port=6333,
        jobs_collection="jobs",
        headers_collection="headers",
        embedding_model="embedding",
        rerank_model="reranker",
    )


def job_payload(name: str = "монтаж конструкций") -> dict[str, Any]:
    """Create a valid minimum indexed payload for one job."""
    return {"name": name, "code": "10.1", "tasks": []}


def create_searcher(client: FakeQdrant, reranker: FakeReranker | None = None) -> Searcher:
    """Build a searcher with all external dependencies replaced by deterministic fakes."""
    return Searcher(
        settings=settings(),
        client=client,
        embedder=FakeEmbeddingModel(),
        morphology=FakeMorphology(),
        reranker_factory=lambda: reranker or pytest.fail("reranker must not be constructed"),
    )


def test_find_job_uses_header_filter_then_unfiltered_high_confidence_search() -> None:
    """High vector confidence preserves query order and avoids lazy reranker loading."""
    client = FakeQdrant(
        [
            [FakeHit("header-foundation", 0.9, {"name": "фундаменты"})],
            [FakeHit("job-foundation", 0.97, job_payload())],
            [FakeHit("job-foundation", 0.97, job_payload())],
        ]
    )
    searcher = create_searcher(client)

    result = searcher.find_job([("10", "Фундаменты"), ("10.1", "Монтаж конструкций")])

    assert result is not None
    assert result.name == "монтаж конструкций"
    assert [call["collection_name"] for call in client.calls] == ["headers", "jobs", "jobs"]
    assert client.calls[1]["query_filter"] is not None
    assert client.calls[2].get("query_filter") is None


def test_find_job_applies_existing_rerank_and_header_bonus() -> None:
    """Low-confidence candidates keep rerank multiplication and filtered-ID bonus semantics."""
    reranker = FakeReranker([0.9, 0.95])
    filtered = FakeHit("filtered", 0.90, job_payload("монтаж каркаса"))
    unfiltered = FakeHit("other", 0.91, job_payload("монтаж каркаса"))
    client = FakeQdrant(
        [
            [FakeHit("header", 0.9, {"name": "фундаменты"})],
            [filtered],
            [filtered, unfiltered],
        ]
    )
    searcher = create_searcher(client, reranker)

    result = searcher.find_job([("10", "Фундаменты"), ("10.1", "Монтаж каркаса")])

    assert result is not None
    assert result.name == "монтаж каркаса"
    assert reranker.pairs == [("Монтаж каркаса", "монтаж каркаса"), ("Монтаж каркаса", "монтаж каркаса")]


def test_find_job_skips_low_confidence_candidate_without_common_tokens() -> None:
    """The token guard keeps scanning sorted candidates below high-confidence score."""
    first = FakeHit("wrong", 0.94, job_payload("бетонирование стен"))
    second = FakeHit("right", 0.93, job_payload("монтаж каркаса"))
    client = FakeQdrant([[first, second]])
    searcher = create_searcher(client, FakeReranker([1.0, 1.0]))

    result = searcher.find_job([("10", "Монтаж каркаса")])

    assert result is not None
    assert result.name == "монтаж каркаса"


def test_find_job_rejects_payload_that_cannot_be_converted_to_job() -> None:
    """Malformed index data does not leak KeyError or Pydantic errors to consumers."""
    client = FakeQdrant([[FakeHit("bad", 0.99, {"tasks": []})]])
    searcher = create_searcher(client)

    with pytest.raises(RagPayloadError):
        searcher.find_job([("10", "Монтаж каркаса")])


def test_searcher_requires_both_runtime_collections() -> None:
    """Header-aware search fails early if headers collection was not indexed."""
    client = FakeQdrant([], existing={"jobs"})

    with pytest.raises(RagConnectionError, match="headers"):
        create_searcher(client)


def test_index_builder_keeps_same_leaf_names_from_distinct_paths() -> None:
    """Leaves preserve their full name and do not collide across hierarchy branches."""
    builder = RagIndexBuilder(settings(), client=FakeIndexClient(), embedder=FakeIndexEmbeddingModel())

    documents = builder.prepare_documents(
        [
            {"name": "[ГЭСН] Земляные работы / Монтаж конструкций", "tasks": [{"name": "earth"}]},
            {"name": "[ГЭСН] Фундаменты / Монтаж конструкций", "tasks": [{"name": "foundation"}]},
        ]
    )

    assert len(documents.leaves) == 2
    assert len({point.id for point in documents.leaves}) == 2
    assert {point.payload["path_key"] for point in documents.leaves} == {
        "земляные работы / монтаж конструкций",
        "фундаменты / монтаж конструкций",
    }
    assert {point.payload["full_name"] for point in documents.leaves} == {
        "[ГЭСН] Земляные работы / Монтаж конструкций",
        "[ГЭСН] Фундаменты / Монтаж конструкций",
    }
    assert len(documents.headers) == 2
    assert len({point.id for point in documents.headers}) == 2


def test_index_builder_reuses_unique_header_id_in_every_leaf_ancestor_list() -> None:
    """Header identity remains its normalized name, as required by the initial index contract."""
    builder = RagIndexBuilder(settings(), client=FakeIndexClient(), embedder=FakeIndexEmbeddingModel())

    documents = builder.prepare_documents(
        [
            {"name": "[ГЭСН] Земляные работы / Монтаж / Работа 1"},
            {"name": "[ГЭСН] Фундаменты / Монтаж / Работа 2"},
        ]
    )

    headers_by_name = {point.payload["name"]: point.id for point in documents.headers}
    assert len(documents.headers) == 3
    assert headers_by_name["монтаж"] in documents.leaves[0].payload["ancestor_ids"]
    assert headers_by_name["монтаж"] in documents.leaves[1].payload["ancestor_ids"]


def test_index_builder_merges_tasks_for_repeated_leaf_path() -> None:
    """Repeated normative-work paths merge their distinct task variants into one leaf.

    GESN sources repeat the same work path once per condition-specific variant
    (soil group, machine class, etc.). Their tasks must all reach the leaf so
    stages.collapse_tasks() can later pick the per-stage median instead of the
    first XML entry winning by input order.
    """
    builder = RagIndexBuilder(settings(), client=FakeIndexClient(), embedder=FakeIndexEmbeddingModel())

    documents = builder.prepare_documents(
        [
            {"name": "[ГЭСН] Фундаменты / Монтаж конструкций", "tasks": [{"name": "first"}]},
            {"name": "[ГЭСН] Фундаменты / Монтаж конструкций", "tasks": [{"name": "second"}]},
        ]
    )

    assert len(documents.leaves) == 1
    assert documents.leaves[0].payload["tasks"] == [{"name": "first"}, {"name": "second"}]


def test_index_builder_drops_byte_identical_duplicate_task() -> None:
    """A truly identical task from a repeated path does not double-count in the median."""
    builder = RagIndexBuilder(settings(), client=FakeIndexClient(), embedder=FakeIndexEmbeddingModel())

    documents = builder.prepare_documents(
        [
            {"name": "[ГЭСН] Фундаменты / Монтаж конструкций", "tasks": [{"name": "first"}]},
            {"name": "[ГЭСН] Фундаменты / Монтаж конструкций", "tasks": [{"name": "first"}]},
            {"name": "[ГЭСН] Фундаменты / Монтаж конструкций", "tasks": [{"name": "second"}]},
        ]
    )

    assert len(documents.leaves) == 1
    assert documents.leaves[0].payload["tasks"] == [{"name": "first"}, {"name": "second"}]


def test_index_builder_requires_explicit_replace_for_existing_collections() -> None:
    """Index rebuilding cannot destructively delete collections by default."""
    client = FakeIndexClient(existing={"jobs", "headers"})
    builder = RagIndexBuilder(settings(), client=client, embedder=FakeIndexEmbeddingModel())
    jobs = [{"name": "[ГЭСН] Фундаменты / Монтаж конструкций"}]

    with pytest.raises(RagIndexError, match="replace=True"):
        builder.build(jobs)

    documents = builder.build(jobs, replace=True)

    assert len(documents.leaves) == 1
    assert client.deleted == ["jobs", "headers"]
    assert client.created == ["jobs", "headers"]
    assert {field_name for _, field_name in client.payload_indexes} == {"name", "path_key"}
