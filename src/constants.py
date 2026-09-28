import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(override=True)

VLM_BASE_URL = os.getenv("VLM_BASE_URL")
VLM_API_KEY = os.getenv("VLM_API_KEY")

TABLES_DETECTION_MODEL_PATH = os.getenv("TABLES_DETECTION_MODEL_PATH")

QDRANT_HOST=os.getenv("QDRANT_HOST", "localhost")
QDRANT_PORT=int(os.getenv("QDRANT_PORT", "6333"))
EMBED_MODEL=os.getenv("EMBED_MODEL", "sergeyzh/rubert-tiny-sts-v2")
RERANK_MODEL=os.getenv("RERANK_MODEL", "sshalimov04/ru-reranker-edge-150m")
JOBS_COLLECTION = "job_leaves"
JOB_HEADERS_COLLECTION = "job_headers"


JOBS_CATALOG_PATH = Path("./useful_files/jobs_catalog.csv")