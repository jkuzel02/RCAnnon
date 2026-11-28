"""Typed provider response models and safe error hierarchy."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

# Synchronous completion seam used by workflows and deterministic tests.
CompleteFn = Callable[[str, Mapping[str, Any]], str]


@dataclass(frozen=True)
class ProviderResponse:
    """Structured result from a single Chat Completions call."""

    # Model output text and resolved model identifier.
    text: str
    model: str
    # Correlation IDs and retry/latency telemetry for auditability.
    request_id: str | None
    attempt_id: str
    attempts: int
    duration_seconds: float
    # Nullable token counts; None means unreported rather than zero.
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    # Provider stop reason (e.g., "stop") when available.
    finish_status: str | None


# Base error for all failures raised after an API call is attempted.
class ProviderError(RuntimeError):
    """Base error for provider failures with credential-safe messages."""


# Non-retryable authentication or permission failure (HTTP 401/403).
class ProviderAuthError(ProviderError):
    """Raised on HTTP 401/403 authentication or authorization failures."""


# Retryable throttling failure (HTTP 429).
class ProviderRateLimitError(ProviderError):
    """Raised on HTTP 429 throttling failures."""


# Inherit TimeoutError so callers catch standard or provider timeouts.
class ProviderTimeoutError(ProviderError, TimeoutError):
    """Raised when a provider request exceeds its timeout or overall deadline."""


# Inherit ValueError for malformed, empty, or truncated completions.
class ProviderResponseError(ProviderError, ValueError):
    """Raised when the provider returns malformed, empty, or truncated output."""


# Raised pre-call; inherits ValueError rather than ProviderError.
class PromptNotAllowedError(ValueError):
    """Raised when a caller requests a prompt path outside the fixed allowlist."""
