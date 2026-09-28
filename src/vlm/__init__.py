from src.constants import VLLM_API_KEY, VLLM_BASE_URL, VLLM_MODEL_CLIENT_NAME
from src.vlm.client import VLMClient
from src.vlm.errors import VLMError

def get_client() -> VLMClient:
    return VLMClient(
        api_key=VLLM_API_KEY, 
        base_url=VLLM_BASE_URL, 
        model=VLLM_MODEL_CLIENT_NAME
    )

__all__ = ["VLMClient", "VLMError", "get_client"]
