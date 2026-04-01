import asyncio
import logging
import time
from typing import Self

import httpx

from assistant.prompt import ChatMessage

logger = logging.getLogger(__name__)


class OllamaError(Exception):
    pass


class OllamaConnectionError(OllamaError):
    pass


class OllamaTimeoutError(OllamaError):
    pass


class ModelNotFoundError(OllamaError):
    pass


class LLMService:
    def __init__(
        self,
        ollama_base_url: str,
        model: str,
        temperature: float,
        num_ctx: int,
        max_concurrent: int = 1,
    ) -> None:
        self._ollama_base_url = ollama_base_url
        self._model = model
        self._temperature = temperature
        self._num_ctx = num_ctx
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=5.0, read=120.0, write=10.0, pool=5.0),
        )

    async def generate(self, messages: list[ChatMessage]) -> str:
        async with self._semaphore:
            url = f"{self._ollama_base_url}/api/chat"
            payload = {
                "model": self._model,
                "messages": messages,
                "stream": False,
                "options": {
                    "temperature": self._temperature,
                    "num_ctx": self._num_ctx,
                },
            }

            start = time.monotonic()

            try:
                response = await self._http_client.post(url, json=payload)
            except httpx.ConnectError:
                raise OllamaConnectionError(
                    f"Ollama не доступна по {self._ollama_base_url}"
                )
            except httpx.TimeoutException:
                raise OllamaTimeoutError("Таймаут генерации (модель загружается?)")

            if response.status_code == 404:
                raise ModelNotFoundError(
                    f"Модель {self._model} не найдена. Выполните: ollama pull {self._model}"
                )
            if response.status_code >= 500:
                raise OllamaError(
                    f"Ошибка Ollama при генерации (HTTP {response.status_code})"
                )
            response.raise_for_status()

            data = response.json()

            try:
                content = data["message"]["content"]
            except (KeyError, TypeError):
                raise OllamaError("Неожиданный формат ответа Ollama")

            elapsed = time.monotonic() - start
            logger.info(
                "LLM генерация: %.1fс, %d символов ответа", elapsed, len(content)
            )

            return content

    async def close(self) -> None:
        await self._http_client.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.close()
