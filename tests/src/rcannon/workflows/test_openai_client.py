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


def test_e_infra_invalid_model_400_and_valid_model_200(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from rcannon.workflows.openai_client import WorkflowModelSelectionError

    secret = "sk-einfra-secret-canary"
    raw_canary = "raw-provider-detail-canary"

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        if body.get("model") == "gpt-oss-120b":
            return httpx.Response(
                200,
                json={
                    "id": "chatcmpl-ok",
                    "object": "chat.completion",
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": "valid model response",
                            },
                            "finish_reason": "stop",
                        }
                    ],
                },
            )
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": (
                        "Invalid model name passed in model=oss-gpt-120b. "
                        f"Call `/v1/models` ({secret} {raw_canary})."
                    ),
                    "type": "None",
                    "param": "None",
                    "code": "400",
                }
            },
        )

    async def run() -> None:
        http_bad = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        bad_settings = Settings(
            openai_api_key=secret,
            openai_base_url="https://example.invalid/v1",
            openai_model="oss-gpt-120b",
        )
        async with OpenAICompatibleClient(
            bad_settings, http_client=http_bad
        ) as client:
            with pytest.raises(WorkflowModelSelectionError) as exc_info:
                await client.complete(system_prompt="sys", user_prompt="usr")
            assert isinstance(exc_info.value, WorkflowExecutionError)
            msg = str(exc_info.value)
            assert "OPENAI_MODEL" in msg
            for forbidden in (
                secret,
                raw_canary,
                "oss-gpt-120b",
                "/v1/models",
            ):
                assert forbidden not in msg
        await http_bad.aclose()

        http_ok = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        ok_settings = Settings(
            openai_api_key=secret,
            openai_base_url="https://example.invalid/v1",
            openai_model="gpt-oss-120b",
        )
        async with OpenAICompatibleClient(
            ok_settings, http_client=http_ok
        ) as client:
            result = await client.complete(
                system_prompt="sys", user_prompt="usr"
            )
            assert result.content == "valid model response"
        await http_ok.aclose()

    with caplog.at_level(logging.INFO, logger="rcannon"):
        asyncio.run(run())

    records = [r for r in caplog.records if r.name.startswith("rcannon")]
    for record in records:
        assert record.exc_info is None
        assert record.exc_text is None
    joined = "\n".join(r.getMessage() for r in records)
    assert "Model completion failed reason=invalid_model" in joined
    assert "status_code=400" in joined
    for forbidden in (secret, raw_canary, "oss-gpt-120b", "Traceback"):
        assert forbidden not in joined


@pytest.mark.parametrize(
    ("status_code", "payload"),
    [
        (
            404,
            {
                "error": {
                    "message": (
                        "The model `oss-gpt-120b` does not exist or you do "
                        "not have access to it."
                    ),
                    "type": "invalid_request_error",
                    "param": None,
                    "code": "model_not_found",
                }
            },
        ),
        (
            400,
            {
                "error": {
                    "message": "opaque upstream rejection",
                    "code": "invalid_model",
                }
            },
        ),
        (
            400,
            {
                "error": {
                    "message": "opaque upstream rejection",
                    "type": "invalid_request_error",
                    "param": "model",
                }
            },
        ),
        (
            400,
            {
                "error": {
                    "message": "opaque upstream rejection",
                    "type": "model_not_found",
                }
            },
        ),
        (
            404,
            {"error": {"message": "model 'oss-gpt-120b' not found"}},
        ),
        (
            404,
            {"detail": "Model not found"},
        ),
        (
            400,
            {"error": {"message": "Unknown model: oss-gpt-120b"}},
        ),
        (
            400,
            {"detail": "Unsupported model id oss-gpt-120b"},
        ),
    ],
)
def test_recognized_model_selection_errors_raise_typed_error(
    status_code: int,
    payload: dict[str, object],
) -> None:
    from rcannon.workflows.openai_client import WorkflowModelSelectionError

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json=payload)

    async def run() -> None:
        http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        async with OpenAICompatibleClient(
            _settings(), http_client=http_client
        ) as client:
            with pytest.raises(WorkflowModelSelectionError) as exc_info:
                await client.complete(system_prompt="sys", user_prompt="usr")
            assert "oss-gpt-120b" not in str(exc_info.value)
            assert "opaque upstream rejection" not in str(exc_info.value)
        await http_client.aclose()

    asyncio.run(run())


@pytest.mark.parametrize(
    ("status_code", "payload"),
    [
        (
            400,
            {
                "error": {
                    "message": (
                        "This model's maximum context length is 8192 tokens."
                    ),
                    "type": "invalid_request_error",
                    "param": "messages",
                    "code": "context_length_exceeded",
                }
            },
        ),
        (
            400,
            {
                "error": {
                    "message": (
                        "Unsupported parameter 'temperature' for this model."
                    ),
                    "type": "invalid_request_error",
                    "param": "temperature",
                }
            },
        ),
        (
            400,
            {
                "error": {
                    "message": "Invalid model parameter: temperature",
                    "type": "invalid_request_error",
                    "param": "temperature",
                }
            },
        ),
        (
            404,
            {"error": {"message": "404 page not found"}},
        ),
        (
            404,
            {"detail": "Endpoint /v1/chat/completions not found"},
        ),
        (
            401,
            {
                "error": {
                    "message": "Invalid model name passed in model=x",
                    "code": "model_not_found",
                }
            },
        ),
        (
            403,
            {
                "error": {
                    "message": "Model not found",
                    "code": "model_not_found",
                }
            },
        ),
        (
            429,
            {"error": {"message": "Rate limit reached for model"}},
        ),
        (
            500,
            {"error": {"message": "Invalid model name passed in model=x"}},
        ),
    ],
)
def test_unrelated_provider_errors_remain_generic_execution_errors(
    status_code: int,
    payload: dict[str, object],
) -> None:
    from rcannon.workflows.openai_client import WorkflowModelSelectionError

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json=payload)

    async def run() -> None:
        http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        async with OpenAICompatibleClient(
            _settings(), http_client=http_client
        ) as client:
            with pytest.raises(WorkflowExecutionError) as exc_info:
                await client.complete(system_prompt="sys", user_prompt="usr")
            assert not isinstance(exc_info.value, WorkflowModelSelectionError)
        await http_client.aclose()

    asyncio.run(run())
