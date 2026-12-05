import asyncio
import json
import logging

import httpx
import pytest

from rcannon.config import Settings
from rcannon.workflows.openai_client import (
    OpenAICompatibleClient,
    WorkflowConfigurationError,
    WorkflowExecutionError,
)


def _settings(api_key: str | None = "test-key-secret") -> Settings:
    return Settings(
        openai_api_key=api_key,
        openai_base_url="https://example.invalid/v1",
        openai_model="test-model",
    )


def test_missing_api_key_raises_configuration_error() -> None:
    with pytest.raises(WorkflowConfigurationError):
        OpenAICompatibleClient(_settings(api_key=None))


def test_complete_success_and_usage_with_mock_transport() -> None:
    captured_headers: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured_headers.update(dict(request.headers))
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-1",
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "ok"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 5,
                    "total_tokens": 15,
                },
            },
        )

    async def run() -> None:
        http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        async with OpenAICompatibleClient(
            _settings(), http_client=http_client
        ) as client:
            result = await client.complete(
                system_prompt="sys",
                user_prompt="usr",
                temperature=0.0,
            )
            assert result.content == "ok"
            assert result.usage is not None
            assert result.usage.total_tokens == 15
        await http_client.aclose()

    asyncio.run(run())
    assert captured_headers.get("authorization") == "Bearer test-key-secret"


@pytest.mark.parametrize(
    "payload",
    [
        {"choices": []},
        {
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "cut"},
                    "finish_reason": "length",
                }
            ]
        },
        {
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "   "},
                    "finish_reason": "stop",
                }
            ]
        },
        {
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": None},
                    "finish_reason": "stop",
                }
            ]
        },
    ],
)
def test_invalid_provider_responses_raise_execution_error(
    payload: dict[str, object],
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    async def run() -> None:
        http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        async with OpenAICompatibleClient(
            _settings(), http_client=http_client
        ) as client:
            with pytest.raises(WorkflowExecutionError):
                await client.complete(system_prompt="sys", user_prompt="usr")
        await http_client.aclose()

    asyncio.run(run())


def test_provider_http_error_does_not_leak_secrets_or_prompts() -> None:
    secret = "sk-super-secret-value-123"
    prompt_secret = "SENSITIVE_PROMPT_TEXT"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500,
            json={"error": {"message": f"bad {secret} {prompt_secret}"}},
        )

    async def run() -> None:
        http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        async with OpenAICompatibleClient(
            _settings(api_key=secret), http_client=http_client
        ) as client:
            with pytest.raises(WorkflowExecutionError) as exc_info:
                await client.complete(
                    system_prompt=prompt_secret,
                    user_prompt="user-data",
                )
            message = str(exc_info.value)
            assert secret not in message
            assert prompt_secret not in message
        await http_client.aclose()

    asyncio.run(run())


@pytest.mark.parametrize(
    "bad_timeout",
    [0.0, -1.0, float("nan"), float("inf"), float("-inf")],
)
def test_non_positive_or_non_finite_timeout_raises_configuration_error(
    bad_timeout: float,
) -> None:
    with pytest.raises(WorkflowConfigurationError):
        OpenAICompatibleClient(_settings(), timeout=bad_timeout)


def test_unexpected_finish_reason_is_not_interpolated_in_error() -> None:
    canary = "sensitive-canary-finish-reason"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "cut"},
                        "finish_reason": canary,
                    }
                ]
            },
        )

    async def run() -> None:
        http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        async with OpenAICompatibleClient(
            _settings(), http_client=http_client
        ) as client:
            with pytest.raises(WorkflowExecutionError) as exc_info:
                await client.complete(system_prompt="sys", user_prompt="usr")
            assert canary not in str(exc_info.value)
        await http_client.aclose()

    asyncio.run(run())


def test_programmer_runtime_error_propagates_from_injected_client() -> None:
    class BrokenCompletions:
        async def create(self, **kwargs: object) -> object:
            raise RuntimeError("unexpected programmer bug")

    class BrokenChat:
        completions = BrokenCompletions()

    class BrokenClient:
        chat = BrokenChat()

    async def run() -> None:
        client = OpenAICompatibleClient(_settings(), client=BrokenClient())
        with pytest.raises(RuntimeError, match="unexpected programmer bug"):
            await client.complete(system_prompt="sys", user_prompt="usr")

    asyncio.run(run())


def test_openai_client_logs_sanitized_failures(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret = "sk-client-log-canary"
    prompt_secret = "prompt-client-log-canary"
    finish_canary = "finish-reason-log-canary"

    def err_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500,
            json={"error": {"message": f"bad {secret} {prompt_secret}"}},
        )

    def finish_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "cut"},
                        "finish_reason": finish_canary,
                    }
                ]
            },
        )

    async def run() -> None:
        http_err = httpx.AsyncClient(
            transport=httpx.MockTransport(err_handler)
        )
        async with OpenAICompatibleClient(
            _settings(api_key=secret), http_client=http_err
        ) as client:
            with pytest.raises(WorkflowExecutionError):
                await client.complete(
                    system_prompt=prompt_secret, user_prompt="usr"
                )
        await http_err.aclose()

        http_fin = httpx.AsyncClient(
            transport=httpx.MockTransport(finish_handler)
        )
        async with OpenAICompatibleClient(
            _settings(api_key=secret), http_client=http_fin
        ) as client:
            with pytest.raises(WorkflowExecutionError):
                await client.complete(
                    system_prompt=prompt_secret, user_prompt="usr"
                )
        await http_fin.aclose()

    with caplog.at_level(logging.INFO, logger="rcannon"):
        asyncio.run(run())

    rcannon_records = [
        r for r in caplog.records if r.name.startswith("rcannon")
    ]
    for record in rcannon_records:
        assert record.exc_info is None
        assert record.exc_text is None
    joined = "\n".join(r.getMessage() for r in rcannon_records)

    assert "Model completion failed reason=provider_error" in joined
    assert "Model completion invalid reason=abnormal_finish_reason" in joined
    assert "duration_ms=" in joined
    for forbidden in (secret, prompt_secret, finish_canary, "Traceback"):
        assert forbidden not in joined


def test_openai_client_logs_config_http_status_and_unexpected_errors(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret = "sk-status-log-canary"
    boom_canary = "boom-runtime-canary"

    def err_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            json={"error": {"message": f"rate limited {secret}"}},
        )

    class _BrokenCompletions:
        async def create(self, **kwargs: object) -> object:
            raise RuntimeError(boom_canary)

    class _BrokenChat:
        completions = _BrokenCompletions()

    class _BrokenClient:
        chat = _BrokenChat()

    async def run() -> None:
        http_err = httpx.AsyncClient(
            transport=httpx.MockTransport(err_handler)
        )
        async with OpenAICompatibleClient(
            _settings(api_key=secret), http_client=http_err
        ) as client:
            with pytest.raises(WorkflowExecutionError):
                await client.complete(system_prompt="sys", user_prompt="usr")
        await http_err.aclose()

        broken = OpenAICompatibleClient(_settings(), client=_BrokenClient())
        with pytest.raises(RuntimeError):
            await broken.complete(system_prompt="sys", user_prompt="usr")

    with caplog.at_level(logging.INFO, logger="rcannon"):
        with pytest.raises(WorkflowConfigurationError):
            OpenAICompatibleClient(_settings(api_key=None))
        asyncio.run(run())

    records = [r for r in caplog.records if r.name.startswith("rcannon")]
    for record in records:
        assert record.exc_info is None
        assert record.exc_text is None
    joined = "\n".join(r.getMessage() for r in records)

    assert "Model client configuration failed reason=missing_api_key" in joined
    assert "status_code=429" in joined
    assert (
        "Model completion failed reason=unexpected_error "
        "error_type=RuntimeError"
    ) in joined
    for forbidden in (secret, boom_canary, "Traceback"):
        assert forbidden not in joined
