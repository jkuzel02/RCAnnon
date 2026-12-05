"""OpenAI-compatible chat completions adapter for RCAnnon workflows."""

from dataclasses import dataclass
import json
import logging
import math
import time
from typing import Any

import httpx
from openai import AsyncOpenAI, OpenAIError

from rcannon.config import Settings


logger = logging.getLogger(__name__)


def _duration_ms(started: float) -> float:
    return max(0.0, round((time.perf_counter() - started) * 1000.0, 1))


class WorkflowError(Exception):
    """Base error for workflow configuration and execution failures."""


class WorkflowConfigurationError(WorkflowError):
    """Raised when required provider settings are missing or invalid."""


class WorkflowExecutionError(WorkflowError):
    """Raised when provider execution or response validation fails."""


@dataclass(frozen=True)
class TokenUsage:
    """Token usage reported by the model provider."""

    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


@dataclass(frozen=True)
class CompletionResult:
    """Validated text completion and optional token usage."""

    content: str
    usage: TokenUsage | None = None


class OpenAICompatibleClient:
    """Async Chat Completions adapter with explicit lifecycle."""

    def __init__(
        self,
        settings: Settings,
        *,
        client: Any | None = None,
        http_client: httpx.AsyncClient | None = None,
        timeout: float = 90.0,
    ) -> None:
        if not settings.openai_base_url or not settings.openai_model:
            logger.error(
                "Model client configuration failed "
                "reason=missing_endpoint_or_model"
            )
            raise WorkflowConfigurationError(
                "OPENAI_BASE_URL and OPENAI_MODEL must be configured."
            )
        if client is None and not settings.openai_api_key:
            logger.error(
                "Model client configuration failed reason=missing_api_key"
            )
            raise WorkflowConfigurationError(
                "OPENAI_API_KEY must be configured."
            )
        if not math.isfinite(timeout) or timeout <= 0:
            logger.error(
                "Model client configuration failed reason=invalid_timeout"
            )
            raise WorkflowConfigurationError(
                "Request timeout must be a finite positive number."
            )

        self._model = settings.openai_model
        self._owns_client = client is None
        if client is not None:
            self._client = client
        else:
            self._client = AsyncOpenAI(
                api_key=settings.openai_api_key,
                base_url=settings.openai_base_url,
                timeout=timeout,
                max_retries=0,
                http_client=http_client,
            )

    async def __aenter__(self) -> "OpenAICompatibleClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    async def close(self) -> None:
        """Close the underlying client if owned by this adapter."""
        if self._owns_client and hasattr(self._client, "close"):
            await self._client.close()

    async def complete(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float | None = None,
    ) -> CompletionResult:
        """Request one chat completion and validate its content."""
        options: dict[str, Any] = {}
        if temperature is not None:
            options["temperature"] = temperature

        started = time.perf_counter()
        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                **options,
            )
        except (OpenAIError, json.JSONDecodeError) as exc:
            status_code = getattr(exc, "status_code", None)
            if type(status_code) is int:
                logger.error(
                    "Model completion failed reason=provider_error "
                    "error_type=%s status_code=%d duration_ms=%.1f",
                    type(exc).__name__,
                    status_code,
                    _duration_ms(started),
                )
            else:
                logger.error(
                    "Model completion failed reason=provider_error "
                    "error_type=%s duration_ms=%.1f",
                    type(exc).__name__,
                    _duration_ms(started),
                )
            # Never expose raw provider exceptions, prompts, or secrets.
            raise WorkflowExecutionError(
                f"Model completion request failed ({type(exc).__name__})."
            ) from None
        except Exception as exc:
            logger.error(
                "Model completion failed reason=unexpected_error "
                "error_type=%s duration_ms=%.1f",
                type(exc).__name__,
                _duration_ms(started),
            )
            raise

        choices = getattr(response, "choices", None)
        if not choices:
            logger.warning(
                "Model completion invalid reason=empty_choices "
                "duration_ms=%.1f",
                _duration_ms(started),
            )
            raise WorkflowExecutionError(
                "The model provider returned no completion choices."
            )

        choice = choices[0]
        finish_reason = getattr(choice, "finish_reason", None)
        if finish_reason != "stop":
            logger.warning(
                "Model completion invalid reason=abnormal_finish_reason "
                "duration_ms=%.1f",
                _duration_ms(started),
            )
            raise WorkflowExecutionError(
                "The model completion did not finish normally."
            )

        message = getattr(choice, "message", None)
        content = getattr(message, "content", None)
        if not isinstance(content, str) or not content.strip():
            logger.warning(
                "Model completion invalid reason=empty_content "
                "duration_ms=%.1f",
                _duration_ms(started),
            )
            raise WorkflowExecutionError(
                "The model provider returned empty content."
            )

        usage_obj = getattr(response, "usage", None)
        usage: TokenUsage | None = None
        if usage_obj is not None:
            prompt_tokens = getattr(usage_obj, "prompt_tokens", None)
            completion_tokens = getattr(usage_obj, "completion_tokens", None)
            total_tokens = getattr(usage_obj, "total_tokens", None)
            if (
                isinstance(prompt_tokens, int)
                and isinstance(completion_tokens, int)
                and isinstance(total_tokens, int)
            ):
                usage = TokenUsage(
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=total_tokens,
                )

        return CompletionResult(content=content, usage=usage)
