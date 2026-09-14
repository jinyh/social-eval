"""任务包装层在 ProviderAuthError 时触发运维告警并重新抛出。

确保模型凭据失效（401/invalid_api_key）会即时通知运维，而不是静默
落入 recovering 等用户上报。
"""

import pytest

from src.core.exceptions import ProviderAuthError
from src.tasks import editorial_task, evaluation_task


class _FakeDB:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


def _patch_session(monkeypatch, module) -> dict:
    holder: dict = {}

    def _session():
        db = _FakeDB()
        holder["db"] = db
        return db

    monkeypatch.setattr(module, "SessionLocal", _session)
    return holder


def test_editorial_task_alerts_on_provider_auth_error(monkeypatch):
    alerts: list[tuple] = []
    monkeypatch.setattr(
        editorial_task,
        "send_operations_alert",
        lambda subject, body, **kw: alerts.append((subject, kw.get("throttle_key"))),
    )
    holder = _patch_session(monkeypatch, editorial_task)

    async def boom(*args, **kwargs):
        raise ProviderAuthError("glm-5.2", "Error code: 401 invalid_api_key")

    monkeypatch.setattr(editorial_task, "run_editorial_pipeline", boom)

    with pytest.raises(ProviderAuthError):
        editorial_task.run_editorial_submission("sub-123")

    assert len(alerts) == 1
    assert alerts[0][1] == "provider_auth"
    assert holder["db"].closed is True  # finally 仍关闭 DB 会话


def test_evaluation_task_alerts_on_provider_auth_error(monkeypatch):
    alerts: list[tuple] = []
    monkeypatch.setattr(
        evaluation_task,
        "send_operations_alert",
        lambda subject, body, **kw: alerts.append((subject, kw.get("throttle_key"))),
    )
    holder = _patch_session(monkeypatch, evaluation_task)

    async def boom(*args, **kwargs):
        raise ProviderAuthError("glm-5.2", "Error code: 401 invalid_api_key")

    monkeypatch.setattr(evaluation_task, "run_evaluation_pipeline", boom)

    with pytest.raises(ProviderAuthError):
        evaluation_task.run_evaluation_task("task-123")

    assert len(alerts) == 1
    assert alerts[0][1] == "provider_auth"
    assert holder["db"].closed is True
