"""worker_ready 凭据探针信号处理器测试。"""

import importlib

# src/tasks/__init__.py 用 Celery 实例遮蔽了同名子模块，须经 importlib 取模块。
celery_app_module = importlib.import_module("src.tasks.celery_app")


def test_handler_alerts_when_probe_fails(monkeypatch):
    alerts: list[tuple] = []
    monkeypatch.setattr(
        "src.core.ops_alert.send_operations_alert",
        lambda subject, body, **kw: alerts.append((subject, kw.get("throttle_key"))),
    )
    monkeypatch.setattr(
        "src.evaluation.providers.credential_probe.probe_dashscope_credentials",
        lambda *a, **k: False,
    )

    celery_app_module._probe_provider_credentials()

    assert len(alerts) == 1
    assert alerts[0][1] == "provider_auth"


def test_handler_no_alert_when_probe_ok(monkeypatch):
    alerts: list[str] = []
    monkeypatch.setattr(
        "src.core.ops_alert.send_operations_alert",
        lambda subject, body, **kw: alerts.append(subject),
    )
    monkeypatch.setattr(
        "src.evaluation.providers.credential_probe.probe_dashscope_credentials",
        lambda *a, **k: True,
    )

    celery_app_module._probe_provider_credentials()

    assert not alerts


def test_handler_swallows_probe_exception(monkeypatch):
    """探针自身异常不得传播，避免拖垮 worker 启动。"""

    def boom(*args, **kwargs):
        raise RuntimeError("probe exploded")

    monkeypatch.setattr(
        "src.evaluation.providers.credential_probe.probe_dashscope_credentials", boom
    )

    # 不应抛错
    celery_app_module._probe_provider_credentials()
