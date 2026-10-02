"""Contract tests for the OpenAI-compatible VLM integration."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import requests

from control_point.ppr.extractor.agent import get_agent
from control_point.vlm import VLMClient, VLMSettings, get_client
from control_point.vlm.config import get_vlm_settings
from control_point.vlm.errors import (
    VLMConfigurationError,
    VLMError,
    VLMHTTPError,
    VLMResponseFormatError,
    VLMStructuredOutputError,
    VLMTransportError,
)


@dataclass
class FakeResponse:
    """Minimal configurable response for the injected HTTP transport."""

    status_code: int = 200
    text: str = ""
    payload: object = None
    json_error: Exception | None = None

    def json(self) -> object:
        """Return the configured JSON payload or reproduce decoding failure."""
        if self.json_error is not None:
            raise self.json_error
        return self.payload


def successful_response(content: str) -> FakeResponse:
    """Build a normal OpenAI-compatible chat completion response."""
    return FakeResponse(payload={"choices": [{"message": {"content": content}}]})


def test_ask_sends_existing_openai_compatible_payload() -> None:
    """Default request shape, authorization and one-call behavior stay stable."""
    calls: list[dict[str, Any]] = []

    def post(*args: object, **kwargs: object) -> FakeResponse:
        calls.append({"args": args, "kwargs": kwargs})
        return successful_response("answer")

    client = VLMClient("token", "http://provider/v1/chat/completions", "model", http_post=post)

    assert client.ask("prompt") == "answer"
    assert calls == [
        {
            "args": ("http://provider/v1/chat/completions",),
            "kwargs": {
                "headers": {"Content-Type": "application/json", "Authorization": "Bearer token"},
                "json": {
                    "model": "model",
                    "messages": [{"role": "user", "content": [{"type": "text", "text": "prompt"}]}],
                    "temperature": 0.2,
                    "max_tokens": 8192,
                },
                "timeout": 120,
            },
        }
    ]


def test_ask_encodes_images_as_data_urls(tmp_path: Path) -> None:
    """Image content keeps the current inline base64 OpenAI-compatible format."""
    image = tmp_path / "site.png"
    image.write_bytes(b"image-bytes")
    captured: dict[str, object] = {}

    def post(*_args: object, **kwargs: object) -> FakeResponse:
        captured.update(kwargs)
        return successful_response("answer")

    VLMClient("token", "http://provider", "model", http_post=post).ask("prompt", [image])

    content = captured["json"]["messages"][0]["content"]
    assert content[1] == {
        "type": "image_url",
        "image_url": {"url": f"data:image/png;base64,{base64.b64encode(b'image-bytes').decode()}"},
    }


def test_ask_rejects_missing_image() -> None:
    """Missing local images remain a VLM boundary error before network access."""
    client = VLMClient("token", "http://provider", "model", http_post=lambda *_args, **_kwargs: pytest.fail())

    with pytest.raises(VLMError, match="Image file does not exist"):
        client.ask("prompt", ["missing-image.jpg"])


def test_ask_normalizes_request_exception() -> None:
    """Transport failures are exposed through the stable VLM exception hierarchy."""
    timeout = requests.Timeout("slow provider")
    client = VLMClient(
        "token",
        "http://provider",
        "model",
        http_post=lambda *_args, **_kwargs: (_ for _ in ()).throw(timeout),
    )

    with pytest.raises(VLMTransportError, match="slow provider") as error_info:
        client.ask("prompt")

    assert error_info.value.__cause__ is timeout


def test_ask_retains_complete_non_success_response_body() -> None:
    """HTTP errors keep status and complete provider body as explicitly agreed."""
    client = VLMClient(
        "token",
        "http://provider",
        "model",
        http_post=lambda *_args, **_kwargs: FakeResponse(status_code=429, text="quota exceeded"),
    )

    with pytest.raises(VLMHTTPError, match="HTTP 429: quota exceeded") as error_info:
        client.ask("prompt")

    assert error_info.value.status_code == 429
    assert error_info.value.response_text == "quota exceeded"


@pytest.mark.parametrize(
    "response",
    [
        FakeResponse(json_error=json.JSONDecodeError("bad", "{", 0)),
        FakeResponse(payload={}),
        FakeResponse(payload={"choices": []}),
        FakeResponse(payload={"choices": [{"message": {}}]}),
        FakeResponse(payload={"choices": [{"message": {"content": {}}}]}),
    ],
)
def test_ask_normalizes_malformed_provider_responses(response: FakeResponse) -> None:
    """Invalid HTTP JSON and invalid completion shapes have one stable error type."""
    client = VLMClient("token", "http://provider", "model", http_post=lambda *_args, **_kwargs: response)

    with pytest.raises(VLMResponseFormatError):
        client.ask("prompt")


def test_ask_json_preserves_markdown_fence_support() -> None:
    """Structured output still accepts the fence commonly emitted by local models."""
    client = VLMClient(
        "token",
        "http://provider",
        "model",
        http_post=lambda *_args, **_kwargs: successful_response("```json\n{\"value\": 1}\n```"),
    )

    assert client.ask_json("prompt") == {"value": 1}


def test_ask_json_normalizes_invalid_model_json() -> None:
    """Invalid JSON emitted by the model becomes a structured-output VLM error."""
    client = VLMClient(
        "token",
        "http://provider",
        "model",
        http_post=lambda *_args, **_kwargs: successful_response("not json"),
    )

    with pytest.raises(VLMStructuredOutputError, match="Raw response"):
        client.ask_json("prompt")


@pytest.mark.parametrize("field", ["api_key", "base_url", "model"])
def test_settings_reject_missing_required_value(field: str) -> None:
    """Every provider setting is required before factories construct integrations."""
    values = {"api_key": "token", "base_url": "http://provider", "model": "model"}
    values[field] = ""

    with pytest.raises(VLMConfigurationError, match="must be configured"):
        VLMSettings(**values)


def test_get_client_uses_explicit_validated_settings() -> None:
    """Factory creates the existing client from injectable immutable settings."""
    client = get_client(VLMSettings("token", "http://provider", "model"))

    assert (client.api_key, client.base_url, client.model) == ("token", "http://provider", "model")


def test_settings_factory_validates_environment_values(monkeypatch: pytest.MonkeyPatch) -> None:
    """Environment configuration failure is reported before a provider request."""
    monkeypatch.delenv("VLLM_API_KEY", raising=False)

    with pytest.raises(VLMConfigurationError, match="VLLM_API_KEY"):
        get_vlm_settings()


def test_ppr_agent_factory_accepts_explicit_vlm_settings() -> None:
    """The PPR agent keeps its behavior while no longer reads a source-embedded key."""
    agent = get_agent(VLMSettings("token", "http://provider/v1", "model"))

    assert agent is not None


@pytest.mark.parametrize(
    "configured_url",
    [
        "http://provider/v1",
        "http://provider/v1/",
        "http://provider/v1/chat/completions",
        "http://provider/v1/chat/completions/",
    ],
)
def test_ppr_agent_accepts_base_and_chat_completions_urls(configured_url: str) -> None:
    """PDF extraction must not append /chat/completions twice to a full endpoint."""
    agent = get_agent(VLMSettings("token", configured_url, "model"))

    assert str(agent.model._provider.client.base_url) == "http://provider/v1/"
