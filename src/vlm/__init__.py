from src.constants import VLM_API_KEY, VLM_BASE_URL
from src.vlm.client import VLMClient
from src.vlm.errors import VLMError

def get_client() -> VLMClient:
    return VLMClient(api_key=VLM_API_KEY, base_url=VLM_BASE_URL)

__all__ = ["VLMClient", "VLMError", "get_client"]
