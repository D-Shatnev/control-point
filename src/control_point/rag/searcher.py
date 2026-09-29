import re
from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import ResponseHandlingException
from qdrant_client.models import Filter, FieldCondition, MatchAny
from sentence_transformers import SentenceTransformer, CrossEncoder
import pymorphy3

from control_point.ppr.models import Job, Task, Allocation, Units, ResourceKind
from control_point.constants import (
    EMBED_MODEL,
    RERANK_MODEL,
    JOBS_COLLECTION,
    QDRANT_HOST,
    QDRANT_PORT,
)

QDRANT_TIMEOUT = 60
TOP_K_LEAVES = 20
TOP_K_HEADERS = 10
MIN_LEAF_SCORE = 0.85
MIN_WORD_LEN = 4
RERANK_THRESHOLD = 0.965
FILTER_BONUS = 0.02
DEBUG = False
HIGH_CONFIDENCE_SCORE = 0.95


class Searcher:
    def __init__(self):
        self.client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT, timeout=QDRANT_TIMEOUT)
        self._check_connection()
        self.embedder = SentenceTransformer(EMBED_MODEL)
        self.morph = pymorphy3.MorphAnalyzer()
        self._reranker = None

    def _check_connection(self):
        try:
            if not self.client.collection_exists(JOBS_COLLECTION):
                raise RuntimeError(f"Коллекция {JOBS_COLLECTION!r} не найдена в Qdrant")
        except ResponseHandlingException as e:
            raise ConnectionError(
                f"Qdrant недоступен по адресу {QDRANT_HOST}:{QDRANT_PORT}"
            ) from e

    def _get_reranker(self) -> CrossEncoder:
        if self._reranker is None:
            self._reranker = CrossEncoder(RERANK_MODEL, max_length=512, device="cpu")
        return self._reranker

    def _normalize(self, text: str) -> str:
        text = re.sub(r"\[[^\]]+\]", "", text)
        text = text.lower()
        text = re.sub(r"\s+", " ", text).strip()
        return text

    def _lemma(self, word: str) -> str:
        return self.morph.parse(word)[0].normal_form

    def _tokens(self, text: str) -> set[str]:
        words = re.findall(r"[а-яёa-z]+", text.lower())
        return {self._lemma(w) for w in words if len(w) >= MIN_WORD_LEN}

    def _has_common_tokens(self, query: str, candidate: str) -> bool:
        return bool(self._tokens(query) & self._tokens(candidate))

    def _payload_to_job(self, payload: dict) -> Job:
        tasks = []
        for t in payload.get("tasks", []):
            allocations = [
                Allocation(
                    resource_name=a["resource_name"],
                    resource_kind=ResourceKind(a["resource_kind"]),
                    quantity=a.get("quantity"),
                    standard=a.get("standard"),
                    unit=Units.get_unit_by_label(a.get("unit", "?")),
                )
                for a in t.get("allocations", [])
            ]
            tasks.append(Task(
                name=t["name"],
                unit=Units.get_unit_by_label(t.get("unit", "?")),
                volume=t.get("volume"),
                measure_multiplier=t.get("measure_multiplier"),
                sequence_order=t.get("sequence_order"),
                allocations=allocations,
            ))
        return Job(
            name=payload["name"],
            matched_catalog_code=payload.get("code"),
            tasks=tasks,
        )

    def _find_header_ids(self, header_name: str) -> list[int]:
        vec = self.embedder.encode(self._normalize(header_name), normalize_embeddings=True).tolist()
        hits = self.client.query_points(
            collection_name="job_headers",
            query=vec,
            limit=TOP_K_HEADERS,
        ).points

        if DEBUG:
            print(f"--- HEADERS <{header_name}> ---")
            for h in hits:
                print(f"  {h.score:.3f}  [{h.id}]  {h.payload.get('name', '')[:80]}")

        return [h.id for h in hits]

    def find_job(self, catalog_path: list[tuple[str, str]]) -> Job | None:
        if not catalog_path:
            return None

        leaf_name = catalog_path[-1][1]
        header_name = catalog_path[-2][1] if len(catalog_path) >= 2 else None

        vec = self.embedder.encode(self._normalize(leaf_name), normalize_embeddings=True).tolist()

        # --- Шаг 1-3: поиск с фильтром ---
        filtered_ids: set[int] = set()
        if header_name:
            header_ids = self._find_header_ids(header_name)
            qfilter = Filter(
                must=[FieldCondition(key="ancestor_ids", match=MatchAny(any=header_ids))]
            )
            filtered_hits = self.client.query_points(
                collection_name=JOBS_COLLECTION,
                query=vec,
                query_filter=qfilter,
                limit=TOP_K_LEAVES,
            ).points
            filtered_ids = {h.id for h in filtered_hits}

        # --- Шаг 4: общий поиск ---
        all_hits = self.client.query_points(
            collection_name=JOBS_COLLECTION,
            query=vec,
            limit=TOP_K_LEAVES,
        ).points

        if not all_hits:
            return None

        top_vec_score = all_hits[0].score

        # --- Шаг 5-6: реранкер ---
        if top_vec_score < RERANK_THRESHOLD:
            reranker = self._get_reranker()
            pairs = [(leaf_name, h.payload.get("name", "")) for h in all_hits]
            rerank_scores = reranker.predict(pairs)

            scored = []
            for hit, rscore in zip(all_hits, rerank_scores):
                final = hit.score * float(rscore)
                scored.append((final, hit, rscore))
        else:
            scored = [(h.score, h, None) for h in all_hits]

        # --- Шаг 7: бонус ---
        scored = [
            (final + (FILTER_BONUS if h.id in filtered_ids else 0.0), h, rscore)
            for final, h, rscore in scored
        ]

        scored.sort(key=lambda x: x[0], reverse=True)

        if DEBUG:
            print(f"=== QUERY: {leaf_name!r} ===")
            print(f"--- CANDIDATES (top_vec={top_vec_score:.3f}, rerank={'on' if top_vec_score < RERANK_THRESHOLD else 'off'}) ---")
            for i, (final, h, rscore) in enumerate(scored, 1):
                in_filter = "+" if h.id in filtered_ids else " "
                rs = f"{rscore:.3f}" if rscore is not None else "  —  "
                marker = " ←" if i == 1 else ""
                print(f"  {in_filter} final={final:.3f}  vec={h.score:.3f}  rerank={rs}  {h.payload.get('name', '')[:90]}{marker}")

        # --- Отбор лучшего ---
        for final, best, _ in scored:
            if best.score < MIN_LEAF_SCORE:
                if DEBUG:
                    print(f"--- ОТКАЗ: лучший лист ниже порога вектора ({best.score:.3f} < {MIN_LEAF_SCORE}) ---")
                return None

            best_name = best.payload.get("name", "")

            # Если векторный скор уверенно высокий — пропускаем проверку общих слов
            if best.score >= HIGH_CONFIDENCE_SCORE:
                if DEBUG:
                    print(f"--- ВЫБРАН (без проверки общих слов, vec={best.score:.3f} ≥ {HIGH_CONFIDENCE_SCORE}): [{best.id}] final={final:.3f}  {best_name} ---")
                return self._payload_to_job(best.payload)

            # Иначе — проверяем общие слова
            if not self._has_common_tokens(leaf_name, best_name):
                if DEBUG:
                    print(f"--- ПРОПУСК: нет общих слов с {best_name!r} (vec={best.score:.3f}) ---")
                continue

            if DEBUG:
                print(f"--- ВЫБРАН: [{best.id}] final={final:.3f}  {best_name} ---")

            return self._payload_to_job(best.payload)

        if DEBUG:
            print(f"--- ОТКАЗ: ни один кандидат не прошёл проверку ---")
        return None