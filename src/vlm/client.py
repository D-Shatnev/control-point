import base64
import json
from pathlib import Path
from typing import Any

import requests

from src.vlm.errors import VLMError

class VLMClient:
    """
    Клиент для работы с VLM через ProxyAPI.
    Поддерживает текст и изображения (base64).
    """

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.proxyapi.ru/v1/chat/completions",
        model: str = "google/gemini-2.5-flash-lite",
        timeout: int = 120,
    ):
        self.api_key = api_key
        self.base_url = base_url
        self.model = model
        self.timeout = timeout

    # --- приватные ---

    def _encode_image(self, image_path: str | Path) -> str:
        path = Path(image_path)
        if not path.exists():
            raise VLMError(f"Файл не найден: {path}")
        with open(path, "rb") as f:
            return base64.b64encode(f.read()).decode("utf-8")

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

    # --- публичные ---

    def ask(
        self,
        prompt: str,
        images: list[str | Path] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 8192,
    ) -> str:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "user", "content": self._build_content(prompt, images)}
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        response = requests.post(
            self.base_url,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            json=payload,
            timeout=self.timeout,
        )

        if response.status_code != 200:
            raise VLMError(f"HTTP {response.status_code}: {response.text}")

        data = response.json()
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as e:
            raise VLMError(f"Неожиданный формат ответа: {data}") from e

    def ask_json(
        self,
        prompt: str,
        images: list[str | Path] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 16384,
    ) -> dict | list:
        raw = self.ask(prompt, images, temperature, max_tokens)
        cleaned = self._strip_markdown_fence(raw)
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as e:
            raise VLMError(
                f"Не удалось распарсить JSON: {e}\nСырой ответ:\n{raw}"
            ) from e