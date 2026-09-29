import json
import re
from pathlib import Path

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    VectorParams,
    PointStruct,
    PayloadSchemaType,
)
from sentence_transformers import SentenceTransformer
from control_point.constants import EMBED_MODEL, QDRANT_HOST, QDRANT_PORT, JOBS_COLLECTION, JOB_HEADERS_COLLECTION


QDRANT_TIMEOUT = 60
BATCH_SIZE = 64

model = SentenceTransformer(EMBED_MODEL)
EMBED_DIM = model.get_embedding_dimension()

client = QdrantClient(
    host=QDRANT_HOST,
    port=QDRANT_PORT,
    timeout=QDRANT_TIMEOUT,
)


def normalize(text: str) -> str:
    text = re.sub(r"\[[^\]]+\]", "", text)
    text = text.lower()
    text = re.sub(r"\s+", " ", text).strip()
    return text


def load_json(path: str) -> list[dict]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def split_path(name: str) -> list[str]:
    name = re.sub(r"^\[[^\]]+\]\s*", "", name)
    return [p.strip() for p in name.split(" / ") if p.strip()]


def setup_collections():
    # листья
    if client.collection_exists(JOBS_COLLECTION):
        client.delete_collection(JOBS_COLLECTION)
    client.create_collection(
        collection_name=JOBS_COLLECTION,
        vectors_config=VectorParams(size=EMBED_DIM, distance=Distance.COSINE),
    )
    client.create_payload_index(JOBS_COLLECTION, "name", PayloadSchemaType.KEYWORD)

    # заголовки
    if client.collection_exists(JOB_HEADERS_COLLECTION):
        client.delete_collection(JOB_HEADERS_COLLECTION)
    client.create_collection(
        collection_name=JOB_HEADERS_COLLECTION,
        vectors_config=VectorParams(size=EMBED_DIM, distance=Distance.COSINE),
    )
    client.create_payload_index(JOB_HEADERS_COLLECTION, "name", PayloadSchemaType.KEYWORD)

    print("Коллекции и payload-индексы созданы.")


def ingest(jobs: list[dict]):
    # --- id-мапы ---
    leaf_id_map: dict[str, int] = {}
    header_id_map: dict[str, int] = {}

    leaf_points: list[PointStruct] = []
    header_points: list[PointStruct] = []
    seen_headers: set[int] = set()

    def get_leaf_id(name: str) -> int:
        key = normalize(name)
        if key not in leaf_id_map:
            leaf_id_map[key] = len(leaf_id_map) + 1
        return leaf_id_map[key]

    def get_header_id(name: str) -> int:
        key = normalize(name)
        if key not in header_id_map:
            header_id_map[key] = len(header_id_map) + 1
        return header_id_map[key]

    print(f"Всего jobs: {len(jobs)}")
    for i, job in enumerate(jobs, 1):
        if i % 500 == 0 or i == len(jobs):
            print(f"  обработка {i}/{len(jobs)}...")

        path = split_path(job["name"])
        if not path:
            continue

        # --- заголовки (все уровни, кроме последнего) ---
        for level, h_name in enumerate(path[:-1]):
            h_id = get_header_id(h_name)
            if h_id in seen_headers:
                continue
            seen_headers.add(h_id)

            vec = model.encode(normalize(h_name), normalize_embeddings=True).tolist()
            header_points.append(PointStruct(
                id=h_id,
                vector=vec,
                payload={
                    "name": normalize(h_name),
                    "level": level,
                },
            ))

        # --- лист ---
        leaf_name = path[-1]
        leaf_id = get_leaf_id(leaf_name)
        ancestor_ids = [get_header_id(h) for h in path[:-1]]

        vec = model.encode(normalize(leaf_name), normalize_embeddings=True).tolist()
        leaf_points.append(PointStruct(
            id=leaf_id,
            vector=vec,
            payload={
                "name": normalize(leaf_name),
                "code": job.get("matched_catalog_code"),
                "full_name": job.get("name"),
                "ancestor_ids": ancestor_ids,
                "tasks": job.get("tasks", []),
            },
        ))

    print(f"Заголовков: {len(header_points)}, листьев: {len(leaf_points)}")

    def upsert_in_batches(coll: str, points: list[PointStruct]):
        total = len(points)
        for start in range(0, total, BATCH_SIZE):
            end = min(start + BATCH_SIZE, total)
            batch = points[start:end]
            client.upsert(coll, points=batch)
            print(f"  {coll}: {end}/{total}")

    upsert_in_batches(JOB_HEADERS_COLLECTION, header_points)
    upsert_in_batches(JOBS_COLLECTION, leaf_points)
    print("Готово.")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Загрузка работ из JSON в Qdrant")
    parser.add_argument(
        "base_dir",
        nargs="?",
        default="./scripts/knowledge_base/base",
        help="Папка с файлами jobs_*.json (по умолчанию ./storage/base)",
    )
    args = parser.parse_args()

    base_dir = Path(args.base_dir)
    if not base_dir.is_dir():
        print(f"Папка не найдена: {base_dir}")
        raise SystemExit(1)

    all_jobs: list[dict] = []

    for json_file in sorted(base_dir.glob("jobs_*.json")):
        jobs = load_json(str(json_file))
        print(f"{json_file.name}: {len(jobs)} jobs")
        all_jobs.extend(jobs)

    print(f"Всего загружено: {len(all_jobs)} jobs")

    setup_collections()
    ingest(all_jobs)