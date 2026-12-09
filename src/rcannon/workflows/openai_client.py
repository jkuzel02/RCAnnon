"""OpenAI-compatible chat completions adapter for RCAnnon workflows."""

from dataclasses import dataclass
import json
import logging
import math
import re
import time
from typing import Any

import httpx
from openai import AsyncOpenAI, OpenAIError

from rcannon.config import Settings
from rcannon.observability import safe_model, stage
from rcannon.observability import usage as record_token_usage


logger = logging.getLogger(__name__)
_MODEL_ERROR_STATUS_CODES = frozenset({400, 404})
_MODEL_ERROR_CODES = frozenset(
    {
        "model_not_found",
        "invalid_model",
        "unknown_model",
        "unsupported_model",
        "model_not_available",
    }
)
_MODEL_ERROR_MESSAGE_PATTERNS = (
    re.compile(
        r"\binvalid model(?:\s+(?:name|id)\b"
        r"|\s+[`'\"][^`'\"\n]+[`'\"]|(?=$|[:.,;!?]))",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bunknown model(?:\s+(?:name|id)\b"
        r"|\s+[`'\"][^`'\"\n]+[`'\"]|(?=$|[:.,;!?]))",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bunsupported model(?:\s+(?:name|id)\b"
        r"|\s+[`'\"][^`'\"\n]+[`'\"]|(?=$|[:.,;!?]))",
        re.IGNORECASE,
    ),
    re.compile(r"\bmodel\s+not\s+found\b", re.IGNORECASE),
    re.compile(
        r"\b(?:the\s+)?model\s+[`'\"]?[^\s`'\"]+[`'\"]?\s+"
        r"(?:does\s+not\s+exist|was\s+not\s+found|is\s+not\s+found|"
        r"not\s+found|is\s+not\s+available|is\s+not\s+supported)\b",
        re.IGNORECASE,
    ),
)


def _duration_ms(started: float) -> float:
    return max(0.0, round((time.perf_counter() - started) * 1000.0, 1))


def _normalize_metadata_token(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    if not normalized or normalized == "none":
        return None
    return normalized


def _extract_provider_error_signals(
    exc: Exception,
) -> tuple[set[str], set[str], list[str]]:
    """Extract normalized error metadata and bounded raw messages."""
    codes: set[str] = set()
    params: set[str] = set()
    messages: list[str] = []

    for attr in ("code", "type"):
        token = _normalize_metadata_token(getattr(exc, attr, None))
        if token is not None:
            codes.add(token)
    param = _normalize_metadata_token(getattr(exc, "param", None))
    if param is not None:
        params.add(param)

    raw_message = getattr(exc, "message", None)
    if isinstance(raw_message, str) and raw_message:
        messages.append(raw_message[:512])

    body = getattr(exc, "body", None)
    if isinstance(body, str) and body:
        messages.append(body[:512])
    elif isinstance(body, dict):
        dicts: list[dict[str, Any]] = [body]
        nested = body.get("error")
        if isinstance(nested, dict):
            dicts.append(nested)
        for item in dicts:
            for key in ("code", "type"):
                token = _normalize_metadata_token(item.get(key))
                if token is not None:
                    codes.add(token)
            item_param = _normalize_metadata_token(item.get("param"))
            if item_param is not None:
                params.add(item_param)
            for key in ("message", "detail"):
                text = item.get(key)
                if isinstance(text, str) and text:
                    messages.append(text[:512])

    return codes, params, messages


def _is_model_selection_error(exc: Exception) -> bool:
    """Return True when a 400/404 provider error confirms rejection."""
    status_code = getattr(exc, "status_code", None)
    if type(status_code) is not int or (
        status_code not in _MODEL_ERROR_STATUS_CODES
    ):
        return False

    codes, params, messages = _extract_provider_error_signals(exc)
    if codes & _MODEL_ERROR_CODES or "model" in params:
        return True
    if params:
        return False
    return any(
        pattern.search(message) is not None
        for message in messages
        for pattern in _MODEL_ERROR_MESSAGE_PATTERNS
    )


class WorkflowError(Exception):
    """Base error for workflow configuration and execution failures."""


class WorkflowConfigurationError(WorkflowError):
    """Raised when required provider settings are missing or invalid."""


class WorkflowExecutionError(WorkflowError):
    """Raised when provider execution or response validation fails."""


class WorkflowModelSelectionError(WorkflowExecutionError):
    """Raised when the provider rejects the configured model ID."""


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
        self._telemetry_model = safe_model(
            self._model, settings.openai_api_key, settings.rcannon_api_token,
        )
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
        self, *, system_prompt: str, user_prompt: str,
        temperature: float | None = None,
    ) -> CompletionResult:
        """Request a chat completion and record safe signals."""
        with stage(
            "gen_ai.chat", metric="model", model=self._telemetry_model,
            peer="model-provider",
        ) as span:
            result = await self._complete(
                system_prompt=system_prompt, user_prompt=user_prompt,
                temperature=temperature,
            )
            if result.usage is not None:
                record_token_usage(
                    span, self._telemetry_model, result.usage.prompt_tokens,
                    result.usage.completion_tokens,
                )
            return result

    async def _complete(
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
            if _is_model_selection_error(exc):
                logger.error(
                    "Model completion failed reason=invalid_model "
                    "error_type=%s status_code=%d duration_ms=%.1f",
                    type(exc).__name__,
                    status_code,
                    _duration_ms(started),
                )
                # Never expose raw provider errors, prompts, or secrets.
                raise WorkflowModelSelectionError(
                    "The configured OPENAI_MODEL was rejected by the model "
                    "provider."
                ) from None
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
