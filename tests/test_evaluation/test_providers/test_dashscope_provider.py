from types import SimpleNamespace

import pytest

from src.core.exceptions import (
    ProviderAuthError,
    ProviderCallError,
    ProviderResponseValidationError,
)
from src.evaluation.providers import dashscope_provider
from src.evaluation.providers.dashscope_provider import DashScopeProvider


class _AuthError(Exception):
    """模拟 openai.AuthenticationError：带 status_code=401 与 invalid_api_key 文本。"""

    status_code = 401

    def __init__(self):
        super().__init__(
            "Error code: 401 - {'error': {'message': 'Incorrect API key provided.', "
            "'type': 'invalid_request_error', 'code': 'invalid_api_key'}}"
        )


class _ServerError(Exception):
    """模拟非认证类供应商错误（500）。"""

    status_code = 500

    def __init__(self):
        super().__init__("Error code: 500 - internal server error")


class _RaisingCompletions:
    def __init__(self, exc):
        self._exc = exc

    async def create(self, **kwargs):
        raise self._exc


def _raising_client(exc):
    return SimpleNamespace(
        chat=SimpleNamespace(completions=_RaisingCompletions(exc)),
    )


@pytest.mark.asyncio
async def test_auth_failure_raises_provider_auth_error(monkeypatch):
    """401/invalid_api_key 必须抛 ProviderAuthError，供任务层触发运维告警。"""
    monkeypatch.setattr(
        dashscope_provider.openai,
        "AsyncOpenAI",
        lambda **kwargs: _raising_client(_AuthError()),
    )
    provider = DashScopeProvider("glm-5.2")

    with pytest.raises(ProviderAuthError):
        await provider.generate_json_response("prompt")


@pytest.mark.asyncio
async def test_non_auth_server_error_stays_provider_call_error(monkeypatch):
    """非认证类错误（500）仍抛通用 ProviderCallError，不误判为凭据失效。"""
    monkeypatch.setattr(
        dashscope_provider.openai,
        "AsyncOpenAI",
        lambda **kwargs: _raising_client(_ServerError()),
    )
    provider = DashScopeProvider("glm-5.2")

    with pytest.raises(ProviderCallError) as exc_info:
        await provider.generate_json_response("prompt")

    assert not isinstance(exc_info.value, ProviderAuthError)


class _FakeCompletions:
    def __init__(self):
        self.last_request = None

    async def create(self, **kwargs):
        self.last_request = kwargs
        message = SimpleNamespace(
            content='{"dimension":"analytical_framework","score":82}'
        )
        return SimpleNamespace(
            choices=[SimpleNamespace(message=message, finish_reason="stop")],
            usage=SimpleNamespace(completion_tokens=32),
        )


def _fake_client():
    completions = _FakeCompletions()
    return SimpleNamespace(
        chat=SimpleNamespace(completions=completions),
    )


@pytest.mark.asyncio
async def test_schema_validation_error_preserves_raw_response(monkeypatch):
    monkeypatch.setattr(
        dashscope_provider.openai,
        "AsyncOpenAI",
        lambda **kwargs: _fake_client(),
    )
    provider = DashScopeProvider("qwen3.7-max-2026-06-08")

    with pytest.raises(ProviderResponseValidationError) as exc_info:
        await provider.evaluate_dimension("prompt")

    error = exc_info.value
    assert error.invalid_fields == ("evidence_quotes",)
    assert '"score": 82' in error.raw_response
    assert "finish_reason=stop" in str(error)
    assert "completion_tokens=32" in str(error)


@pytest.mark.asyncio
async def test_candidate_generation_parameters_are_forwarded(monkeypatch):
    client = _fake_client()
    monkeypatch.setattr(
        dashscope_provider.openai,
        "AsyncOpenAI",
        lambda **kwargs: client,
    )
    provider = DashScopeProvider(
        "qwen3.7-max-2026-06-08",
        extra_body={"enable_thinking": True, "thinking_budget": 4096},
        max_completion_tokens=16384,
    )

    await provider.generate_json_response("prompt")

    request = client.chat.completions.last_request
    assert request["extra_body"]["thinking_budget"] == 4096
    assert request["max_completion_tokens"] == 16384


class _TruncatedFakeCompletions:
    async def create(self, **kwargs):
        message = SimpleNamespace(content='{"dimension": "test"')
        return SimpleNamespace(
            choices=[SimpleNamespace(message=message, finish_reason="length")],
            usage=SimpleNamespace(completion_tokens=16384),
        )


@pytest.mark.asyncio
async def test_truncated_response_carries_finish_reason(monkeypatch):
    client = SimpleNamespace(
        chat=SimpleNamespace(completions=_TruncatedFakeCompletions()),
    )
    monkeypatch.setattr(
        dashscope_provider.openai,
        "AsyncOpenAI",
        lambda **kwargs: client,
    )
    provider = DashScopeProvider("qwen3.7-max-2026-06-08")

    with pytest.raises(ProviderCallError) as exc_info:
        await provider.generate_json_response("prompt")

    assert exc_info.value.finish_reason == "length"
    assert "length" in str(exc_info.value)


class _CommaKeyFakeCompletions:
    async def create(self, **kwargs):
        message = SimpleNamespace(
            content='{"dimension": "problem_originality", "score": 85, '
            '",evidence_quotes": ["证据"], ",summary": "论文以"}'
        )
        return SimpleNamespace(
            choices=[SimpleNamespace(message=message, finish_reason="stop")],
            usage=SimpleNamespace(completion_tokens=128),
        )


@pytest.mark.asyncio
async def test_comma_prefixed_keys_are_normalized(monkeypatch):
    client = SimpleNamespace(
        chat=SimpleNamespace(completions=_CommaKeyFakeCompletions()),
    )
    monkeypatch.setattr(
        dashscope_provider.openai,
        "AsyncOpenAI",
        lambda **kwargs: client,
    )
    provider = DashScopeProvider("qwen3.7-max-2026-06-08")

    result = await provider.evaluate_dimension("prompt")

    assert result.score == 85
    assert result.evidence_quotes == ["证据"]
    assert result.summary == "论文以"
