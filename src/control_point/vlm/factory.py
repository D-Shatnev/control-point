"""Factories for VLM integrations configured by the application environment."""

from __future__ import annotations

from control_point.vlm.client import VLMClient
from control_point.vlm.config import VLMSettings, get_vlm_settings


def get_client(settings: VLMSettings | None = None) -> VLMClient:
    """Create a VLM client from validated settings or the application environment."""
    settings = settings or get_vlm_settings()
    return VLMClient(
        api_key=settings.api_key,
        base_url=settings.base_url,
        model=settings.model,
    )
