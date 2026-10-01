"""OpenAI-compatible HTTP client for the project's visual language model."""

import base64
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

import requests

from control_point.vlm.errors import (
    VLMError,
    VLMHTTPError,
    VLMResponseFormatError,
    VLMStructuredOutputError,
    VLMTransportError,
)


class HTTPResponse(Protocol):
    """Minimal HTTP response contract used by the VLM client."""

    status_code: int
    text: str

    def json(self) -> object:
        """Decode the HTTP body as JSON."""


HTTPPost = Callable[..., HTTPResponse]

class VLMClient:
    """OpenAI-compatible VLM client supporting text and base64 images."""

    # pylint: disable=too-many-arguments,too-many-positional-arguments
    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        timeout: int = 120,
        http_post: HTTPPost = requests.post,
    ) -> None:
        """Initialize a client while preserving existing public constructor parameters."""
        self.api_key = api_key
        self.base_url = base_url
        self.model = model
        self.timeout = timeout
        self._http_post = http_post

    def _encode_image(self, image_path: str | Path) -> str:
        path = Path(image_path)
        if not path.exists():
            raise VLMError(f"Image file does not exist: {path}")
        return base64.b64encode(path.read_bytes()).decode("utf-8")

    def _guess_mime(self, image_path: str | Path) -> str:
        suffix = Path(image_path).suffix.lower()
        return {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".webp": "image/webp",
        }.get(suffix, "image/jpeg")

    def _build_content(
        self,
        prompt: str,
        images: list[str | Path] | None = None,
    ) -> list[dict[str, Any]]:
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        if images:
            for img in images:
                b64 = self._encode_image(img)
                mime = self._guess_mime(img)
                content.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime};base64,{b64}"},
                })
        return content

    @staticmethod
    def _strip_markdown_fence(raw: str) -> str:
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()
        return cleaned

    def ask(
        self,
        prompt: str,
        images: list[str | Path] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 8192,
    ) -> str:
        """Send one multimodal chat request and return its text content."""
        payload = {
            "model": self.model,
            "messages": [
                {"role": "user", "content": self._build_content(prompt, images)}
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        endpoint = (
            self.base_url
            if self.base_url.rstrip("/").endswith("/chat/completions")
            else f"{self.base_url.rstrip('/')}/chat/completions"
        )

        try:
            response = self._http_post(
                endpoint,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self.api_key}",
                },
                json=payload,
                timeout=self.timeout,
            )
        except requests.RequestException as error:
            raise VLMTransportError(f"VLM request failed: {error}") from error

        if response.status_code != 200:
            raise VLMHTTPError(response.status_code, response.text)

        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise TypeError("choices[0].message.content must be a string")
            return content
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise VLMResponseFormatError("Unexpected VLM response format") from error

    def ask_json(
        self,
        prompt: str,
        images: list[str | Path] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 16384,
    ) -> dict | list:
        """Send one request and decode its text response as a JSON object or array."""
        raw = self.ask(prompt, images, temperature, max_tokens)
        cleaned = self._strip_markdown_fence(raw)
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as error:
            raise VLMStructuredOutputError(
                f"Unable to decode VLM JSON: {error}\nRaw response:\n{raw}"
            ) from error
