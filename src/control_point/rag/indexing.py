"""Deterministic construction-norm index construction for Qdrant."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PayloadSchemaType, PointStruct, VectorParams
from sentence_transformers import SentenceTransformer

from control_point.rag.config import RagSettings
from control_point.rag.errors import RagIndexError

INDEX_BATCH_SIZE = 64


class IndexingClient(Protocol):
    """Qdrant operations required by the explicit index builder."""

    def collection_exists(self, collection_name: str) -> bool:
        """Return whether a collection exists."""

    def delete_collection(self, collection_name: str) -> Any:
        """Delete an existing collection."""

    def create_collection(self, *, collection_name: str, vectors_config: VectorParams) -> Any:
        """Create a vector collection."""

    def create_payload_index(self, collection_name: str, field_name: str, field_schema: PayloadSchemaType) -> Any:
        """Create a payload index used by the runtime searcher."""

    def upsert(self, collection_name: str, points: Sequence[PointStruct]) -> Any:
        """Upsert one deterministic batch of points."""


class IndexEmbeddingModel(Protocol):
    """Embedding contract for index construction."""

    def get_embedding_dimension(self) -> int:
        """Return the Qdrant vector dimension."""

    def encode(self, text: str, *, normalize_embeddings: bool) -> Any:
        """Return an embedding compatible with a Qdrant vector."""


@dataclass(frozen=True, slots=True)
class IndexDocuments:
    """Prepared deterministic leaf and header points before Qdrant writes."""

    headers: tuple[PointStruct, ...]
    leaves: tuple[PointStruct, ...]


def normalize_label(text: str) -> str:
    """Normalize labels identically for runtime queries and index identity."""
    text = re.sub(r"\[[^\]]+\]", "", text)
    return re.sub(r"\s+", " ", text.lower()).strip()


def split_job_path(name: str) -> tuple[str, ...]:
    """Return canonical hierarchy components, excluding the source display prefix."""
    name = re.sub(r"^\[[^\]]+\]\s*", "", name)
    return tuple(component.strip() for component in name.split(" / ") if component.strip())


def path_key(path: Iterable[str]) -> str:
    """Create one stable identity key for a normalized hierarchy path."""
    return " / ".join(normalize_label(component) for component in path)


def point_id(kind: str, key: str) -> str:
    """Return a deterministic UUID accepted by Qdrant as a point identifier."""
    return str(uuid5(NAMESPACE_URL, f"control-point:rag:v1:{kind}:{key}"))


class RagIndexBuilder:
    """Build the schema-versioned Qdrant index with deterministic leaf identities."""

    def __init__(
        self,
        settings: RagSettings,
        client: IndexingClient | None = None,
        embedder: IndexEmbeddingModel | None = None,
        batch_size: int = INDEX_BATCH_SIZE,
    ) -> None:
        """Create a builder whose external dependencies can be replaced in tests."""
        if batch_size <= 0:
            raise RagIndexError("Index batch size must be positive")
        self.settings = settings
        self.client = client or QdrantClient(
            host=settings.qdrant_host,
            port=settings.qdrant_port,
            timeout=settings.qdrant_timeout,
        )
        self.embedder = embedder or SentenceTransformer(settings.embedding_model)
        self.batch_size = batch_size

    def prepare_documents(self, jobs: Iterable[dict[str, Any]]) -> IndexDocuments:
        """Prepare leaves by full hierarchy and headers by their normalized labels."""
        header_points: dict[str, PointStruct] = {}
        leaf_points: dict[str, PointStruct] = {}
        for job in jobs:
            full_name = job.get("name")
            if not isinstance(full_name, str):
                raise RagIndexError("Each indexed job must provide a string name")
            hierarchy = split_job_path(full_name)
            if not hierarchy:
                continue

            ancestor_ids: list[str] = []
            for level in range(1, len(hierarchy)):
                prefix = hierarchy[:level]
                header_name = prefix[-1]
                key = normalize_label(header_name)
                header_id = point_id("header", key)
                ancestor_ids.append(header_id)
                header_points.setdefault(
                    key,
                    PointStruct(
                        id=header_id,
                        vector=self._embed(header_name),
                        payload={
                            "schema_version": self.settings.index_schema_version,
                            "name": key,
                            "path_key": key,
                            "level": level - 1,
                        },
                    ),
                )

            leaf_key = path_key(hierarchy)
            new_tasks = job.get("tasks", [])
            existing_leaf = leaf_points.get(leaf_key)
            if existing_leaf is not None:
                # Source catalogues repeat one normative work's path for each of
                # its condition-specific variants (soil group, machine class,
                # etc.). These variants share a path but carry distinct task
                # data, so their tasks are merged into one leaf and later
                # resolved per-stage by stages.collapse_tasks(). Only byte-for-
                # byte identical tasks (true source duplication) are skipped so
                # a repeated row cannot double-count inside the median.
                merged_tasks = list(existing_leaf.payload["tasks"])
                existing_signatures = {
                    json.dumps(task, sort_keys=True, ensure_ascii=False) for task in merged_tasks
                }
                for task in new_tasks:
                    signature = json.dumps(task, sort_keys=True, ensure_ascii=False)
                    if signature in existing_signatures:
                        continue
                    existing_signatures.add(signature)
                    merged_tasks.append(task)
                existing_leaf.payload["tasks"] = merged_tasks
                continue

            leaf_name = hierarchy[-1]
            leaf_points[leaf_key] = PointStruct(
                id=point_id("leaf", leaf_key),
                vector=self._embed(leaf_name),
                payload={
                    "schema_version": self.settings.index_schema_version,
                    "name": normalize_label(leaf_name),
                    "path_key": leaf_key,
                    "code": job.get("matched_catalog_code"),
                    "full_name": full_name,
                    "ancestor_ids": ancestor_ids,
                    "tasks": list(new_tasks),
                },
            )

        return IndexDocuments(headers=tuple(header_points.values()), leaves=tuple(leaf_points.values()))

    def build(self, jobs: Iterable[dict[str, Any]], *, replace: bool = False) -> IndexDocuments:
        """Prepare and write index data, replacing collections only when explicitly allowed."""
        documents = self.prepare_documents(jobs)
        self._create_collections(replace=replace)
        self._upsert_batches(self.settings.headers_collection, documents.headers)
        self._upsert_batches(self.settings.jobs_collection, documents.leaves)
        return documents

    def _create_collections(self, *, replace: bool) -> None:
        """Create empty collections or require explicit permission before replacing them."""
        existing = [
            collection
            for collection in (self.settings.jobs_collection, self.settings.headers_collection)
            if self.client.collection_exists(collection)
        ]
        if existing and not replace:
            raise RagIndexError(
                f"Collections already exist: {', '.join(existing)}. Re-run with replace=True to rebuild them."
            )
        for collection in existing:
            self.client.delete_collection(collection)

        vectors_config = VectorParams(size=self.embedder.get_embedding_dimension(), distance=Distance.COSINE)
        for collection in (self.settings.jobs_collection, self.settings.headers_collection):
            self.client.create_collection(collection_name=collection, vectors_config=vectors_config)
            self.client.create_payload_index(collection, "name", PayloadSchemaType.KEYWORD)
            self.client.create_payload_index(collection, "path_key", PayloadSchemaType.KEYWORD)

    def _embed(self, label: str) -> list[float]:
        """Encode normalized labels with the unchanged normalized-vector setting."""
        return self.embedder.encode(normalize_label(label), normalize_embeddings=True).tolist()

    def _upsert_batches(self, collection: str, points: Sequence[PointStruct]) -> None:
        """Write deterministic points in bounded Qdrant batches."""
        for start in range(0, len(points), self.batch_size):
            self.client.upsert(collection, list(points[start : start + self.batch_size]))
