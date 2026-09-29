"""Validated configuration for OpenAI-compatible VLM providers."""

from __future__ import annotations

from dataclasses import dataclass

from control_point.constants import VLLM_API_KEY, VLLM_BASE_URL, VLLM_MODEL_CLIENT_NAME
from control_point.vlm.errors import VLMConfigurationError


@dataclass(frozen=True, slots=True)
class VLMSettings:
    """Connection parameters shared by every VLM integration."""

    api_key: str
    base_url: str
    model: str

    def __post_init__(self) -> None:
        """Require all provider settings before an external call is possible."""
        for name, value in (
            ("VLLM_API_KEY", self.api_key),
            ("VLLM_BASE_URL", self.base_url),
            ("VLLM_MODEL_CLIENT_NAME", self.model),
        ):
            if not isinstance(value, str) or not value.strip():
                raise VLMConfigurationError(f"{name} must be configured")


def get_vlm_settings() -> VLMSettings:
    """Load the single VLM provider configuration exposed by application settings."""
    return VLMSettings(
        api_key=VLLM_API_KEY,
        base_url=VLLM_BASE_URL,
        model=VLLM_MODEL_CLIENT_NAME,
    )
