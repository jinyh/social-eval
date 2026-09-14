"""DashScope 启动凭据探针测试。"""

from src.core.config import settings
from src.evaluation.providers import credential_probe


class _FakeCompletions:
    def __init__(self, exc=None):
        self._exc = exc

    def create(self, **kwargs):
        if self._exc is not None:
            raise self._exc
        return object()


class _FakeChat:
    def __init__(self, exc=None):
        self.completions = _FakeCompletions(exc)


class _FakeClient:
    def __init__(self, exc=None):
        self.chat = _FakeChat(exc)
        self.closed = False

    def close(self):
        self.closed = True


class _AuthErr(Exception):
    status_code = 401

    def __init__(self):
        super().__init__("Error code: 401 - {'code': 'invalid_api_key'}")


class _NetErr(Exception):
    def __init__(self):
        super().__init__("connection refused")


def _patch(monkeypatch, client):
    monkeypatch.setattr(settings, "dashscope_api_key", "sk-test")
    monkeypatch.setattr(settings, "dashscope_base_url", "https://x/v1")
    monkeypatch.setattr(credential_probe.openai, "OpenAI", lambda **kwargs: client)


def test_probe_true_on_success_and_closes_client(monkeypatch):
    client = _FakeClient()
    _patch(monkeypatch, client)
    assert credential_probe.probe_dashscope_credentials() is True
    assert client.closed is True


def test_probe_false_on_auth_error(monkeypatch):
    _patch(monkeypatch, _FakeClient(_AuthErr()))
    assert credential_probe.probe_dashscope_credentials() is False


def test_probe_true_on_network_error(monkeypatch):
    """非认证错误视为未决，返回 True，不误报凭据失效。"""
    _patch(monkeypatch, _FakeClient(_NetErr()))
    assert credential_probe.probe_dashscope_credentials() is True


def test_probe_skips_without_key(monkeypatch):
    monkeypatch.setattr(settings, "dashscope_api_key", "")
    created = []

    def _fake_openai(**kwargs):
        created.append(1)
        return _FakeClient()

    monkeypatch.setattr(credential_probe.openai, "OpenAI", _fake_openai)
    assert credential_probe.probe_dashscope_credentials() is True
    assert not created  # 未配置 key 时不创建客户端
