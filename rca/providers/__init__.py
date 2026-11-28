"""Shared LLM provider adapters for RCAnnon."""

# Re-export configuration defaults and validated config loader.
from .config import (
    DEFAULT_BASE_URL,
    DEFAULT_DEADLINE_SECONDS,
    DEFAULT_MAX_RETRIES,
    DEFAULT_MODEL,
    DEFAULT_TEMPERATURE,
    DEFAULT_TIMEOUT_SECONDS,
    ProviderConfig,
)

# Re-export the OpenAI-compatible adapter and sync completion factory.
from .openai import OpenAIProvider, make_sync_complete

# Public provider package surface.
__all__ = [
    "DEFAULT_BASE_URL",
    "DEFAULT_DEADLINE_SECONDS",
    "DEFAULT_MAX_RETRIES",
    "DEFAULT_MODEL",
    "DEFAULT_TEMPERATURE",
    "DEFAULT_TIMEOUT_SECONDS",
    "OpenAIProvider",
    "ProviderConfig",
    "make_sync_complete",
]
