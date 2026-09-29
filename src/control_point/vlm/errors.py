"""Stable exception hierarchy for VLM configuration and external responses."""

from __future__ import annotations


class VLMError(Exception):
    """Base error raised by the VLM integration boundary."""


class VLMConfigurationError(VLMError):
    """Required local VLM configuration is absent or invalid."""


class VLMTransportError(VLMError):
    """The HTTP request could not reach the configured VLM provider."""


class VLMHTTPError(VLMError):
    """The VLM provider returned a non-success HTTP status."""

    def __init__(self, status_code: int, response_text: str) -> None:
        super().__init__(f"HTTP {status_code}: {response_text}")
        self.status_code = status_code
        self.response_text = response_text


class VLMResponseFormatError(VLMError):
    """The provider response is not valid OpenAI-compatible chat output."""


class VLMStructuredOutputError(VLMError):
    """The model response cannot be decoded as the requested JSON output."""
