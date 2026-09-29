"""Retrieval of construction-norm jobs from a Qdrant index."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Sequence
from functools import lru_cache
from typing import Any, Protocol

import pymorphy3
from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import ResponseHandlingException
from qdrant_client.models import FieldCondition, Filter, MatchAny
from sentence_transformers import CrossEncoder, SentenceTransformer

from control_point.ppr.models import Allocation, Job, ResourceKind, Task, Units
from control_point.rag.config import RagSettings, get_rag_settings
from control_point.rag.errors import RagConnectionError, RagPayloadError

LOGGER = logging.getLogger(__name__)


class SearchHit(Protocol):
    """Minimal Qdrant search result consumed by the ranking algorithm."""

    id: int | str
    score: float
    payload: dict[str, Any]


class QueryResult(Protocol):
    """Minimal result shape returned by Qdrant query_points."""

    points: Sequence[SearchHit]


class QdrantGateway(Protocol):
    """Qdrant operations required by the runtime searcher."""

    def collection_exists(self, collection_name: str) -> bool:
        """Return whether a named collection exists."""

    def query_points(self, **kwargs: object) -> QueryResult:
        """Query vector points from an existing collection."""


class EmbeddingModel(Protocol):
    """Embedding contract used by retrieval without binding tests to a model package."""

    def encode(self, text: str, *, normalize_embeddings: bool) -> Any:
        """Return an embedding compatible with Qdrant query vectors."""


class Reranker(Protocol):
    """Cross-encoder contract used only for low-confidence vector results."""

    def predict(self, pairs: list[tuple[str, str]]) -> Sequence[float]:
        """Return one relevance score for each query-candidate pair."""


class Morphology(Protocol):
    """Minimal morphology contract used by the token guard."""

    def parse(self, word: str) -> Sequence[Any]:
        """Return parse candidates whose first value exposes normal_form."""


class Searcher:
    """Find the best normative job using the preserved hybrid ranking algorithm."""

    # Dependency injection is intentionally explicit to keep ranking tests offline.
    # pylint: disable=too-many-arguments,too-many-positional-arguments
    def __init__(
        self,
        settings: RagSettings | None = None,
        client: QdrantGateway | None = None,
        embedder: EmbeddingModel | None = None,
        morphology: Morphology | None = None,
        reranker_factory: Callable[[], Reranker] | None = None,
        debug: bool = False,
    ) -> None:
        """Create search dependencies lazily-injectable for deterministic tests."""
        self.settings = settings or get_rag_settings()
        self.client = client or QdrantClient(
            host=self.settings.qdrant_host,
            port=self.settings.qdrant_port,
            timeout=self.settings.qdrant_timeout,
        )
        self._check_connection()
        self.embedder = embedder or SentenceTransformer(self.settings.embedding_model)
        self.morphology = morphology or pymorphy3.MorphAnalyzer()
        self._reranker_factory = reranker_factory or self._build_reranker
        self._reranker: Reranker | None = None
        self.debug = debug

    def _check_connection(self) -> None:
        """Ensure both collections required by header-aware search exist."""
        try:
            missing = [
                collection
                for collection in (self.settings.jobs_collection, self.settings.headers_collection)
                if not self.client.collection_exists(collection)
            ]
        except ResponseHandlingException as error:
            raise RagConnectionError(
                f"Qdrant is unavailable at {self.settings.qdrant_host}:{self.settings.qdrant_port}"
            ) from error
        if missing:
            raise RagConnectionError(f"Required Qdrant collections are missing: {', '.join(missing)}")

    def _build_reranker(self) -> CrossEncoder:
        """Build the existing CPU reranker only when low-confidence search needs it."""
        return CrossEncoder(self.settings.rerank_model, max_length=512, device="cpu")

    def _get_reranker(self) -> Reranker:
        """Memoize the lazy reranker without loading it for high-confidence queries."""
        if self._reranker is None:
            self._reranker = self._reranker_factory()
        return self._reranker

    @staticmethod
    def _normalize(text: str) -> str:
        """Normalize catalog labels exactly as the current index builder does."""
        text = re.sub(r"\[[^\]]+\]", "", text)
        return re.sub(r"\s+", " ", text.lower()).strip()

    def _lemma(self, word: str) -> str:
        """Return the first normal form used by the existing token guard."""
        return self.morphology.parse(word)[0].normal_form

    def _tokens(self, text: str) -> set[str]:
        """Extract normalized Russian or Latin tokens meeting the configured length."""
        words = re.findall(r"[\u0430-\u044f\u0451a-z]+", text.lower())
        return {self._lemma(word) for word in words if len(word) >= self.settings.min_word_length}

    def _has_common_tokens(self, query: str, candidate: str) -> bool:
        """Apply the existing lexical guard after non-high-confidence retrieval."""
        return bool(self._tokens(query) & self._tokens(candidate))

    @staticmethod
    def _payload_to_job(payload: dict[str, Any]) -> Job:
        """Convert a validated indexed payload into the existing PPR job contract."""
        try:
            tasks = [
                Task(
                    name=task_payload["name"],
                    unit=Units.get_unit_by_label(task_payload.get("unit", "?")),
                    volume=task_payload.get("volume"),
                    measure_multiplier=task_payload.get("measure_multiplier"),
                    sequence_order=task_payload.get("sequence_order"),
                    allocations=[
                        Allocation(
                            resource_name=allocation_payload["resource_name"],
                            resource_kind=ResourceKind(allocation_payload["resource_kind"]),
                            quantity=allocation_payload.get("quantity"),
                            standard=allocation_payload.get("standard"),
                            unit=Units.get_unit_by_label(allocation_payload.get("unit", "?")),
                        )
                        for allocation_payload in task_payload.get("allocations", [])
                    ],
                )
                for task_payload in payload.get("tasks", [])
            ]
            return Job(
                name=payload["name"],
                matched_catalog_code=payload.get("code"),
                tasks=tasks,
            )
        except (KeyError, TypeError, ValueError) as error:
            raise RagPayloadError("Indexed job payload does not match the PPR contract") from error

    def _embed(self, text: str) -> list[float]:
        """Embed one normalized query using the unchanged normalized-vector setting."""
        return self.embedder.encode(self._normalize(text), normalize_embeddings=True).tolist()

    def _find_header_ids(self, header_name: str) -> list[int | str]:
        """Retrieve semantically matching headers from the configured headers collection."""
        hits = self.client.query_points(
            collection_name=self.settings.headers_collection,
            query=self._embed(header_name),
            limit=self.settings.top_k_headers,
        ).points
        self._debug("headers", header_name, hits)
        return [hit.id for hit in hits]

    def find_job(self, catalog_path: list[tuple[str, str]]) -> Job | None:
        """Return the best normative job with the unchanged retrieval and ranking rules."""
        if not catalog_path:
            return None

        leaf_name = catalog_path[-1][1]
        header_name = catalog_path[-2][1] if len(catalog_path) >= 2 else None
        vector = self._embed(leaf_name)

        filtered_ids: set[int | str] = set()
        if header_name:
            header_ids = self._find_header_ids(header_name)
            filtered_hits = self.client.query_points(
                collection_name=self.settings.jobs_collection,
                query=vector,
                query_filter=Filter(
                    must=[FieldCondition(key="ancestor_ids", match=MatchAny(any=header_ids))]
                ),
                limit=self.settings.top_k_leaves,
            ).points
            filtered_ids = {hit.id for hit in filtered_hits}

        all_hits = self.client.query_points(
            collection_name=self.settings.jobs_collection,
            query=vector,
            limit=self.settings.top_k_leaves,
        ).points
        if not all_hits:
            return None

        top_vector_score = all_hits[0].score
        if top_vector_score < self.settings.rerank_threshold:
            rerank_scores = self._get_reranker().predict(
                [(leaf_name, hit.payload.get("name", "")) for hit in all_hits]
            )
            scored = [
                (hit.score * float(rerank_score), hit, rerank_score)
                for hit, rerank_score in zip(all_hits, rerank_scores, strict=False)
            ]
        else:
            scored = [(hit.score, hit, None) for hit in all_hits]

        scored = [
            (
                score + (self.settings.filter_bonus if hit.id in filtered_ids else 0.0),
                hit,
                rerank_score,
            )
            for score, hit, rerank_score in scored
        ]
        scored.sort(key=lambda item: item[0], reverse=True)
        self._debug("candidates", leaf_name, scored)

        for _, hit, _ in scored:
            if hit.score < self.settings.min_leaf_score:
                return None
            candidate_name = hit.payload.get("name", "")
            if hit.score >= self.settings.high_confidence_score or self._has_common_tokens(leaf_name, candidate_name):
                return self._payload_to_job(hit.payload)
        return None

    def _debug(self, event: str, query: str, values: Sequence[Any]) -> None:
        """Emit opt-in ranking diagnostics without changing search behavior."""
        if self.debug:
            LOGGER.debug("RAG %s for %r: %s", event, query, values)


@lru_cache(maxsize=1)
def get_searcher() -> Searcher:
    """Return the process-wide RAG client and loaded embedding resources."""
    return Searcher()
