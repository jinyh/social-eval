"""运维告警模块测试：节流、收件人解析、best-effort 不抛错。"""

import pytest

from src.core import ops_alert
from src.core.config import settings


@pytest.fixture(autouse=True)
def _reset_throttle():
    ops_alert.reset_alert_throttle()
    yield
    ops_alert.reset_alert_throttle()


def _configure(
    monkeypatch,
    *,
    recipients: str = "ops@example.com",
    email_enabled: bool = True,
    smtp_host: str = "smtp.example.com",
) -> None:
    monkeypatch.setattr(settings, "operations_alert_recipients", recipients)
    monkeypatch.setattr(settings, "email_enabled", email_enabled)
    monkeypatch.setattr(settings, "smtp_host", smtp_host)
    monkeypatch.setattr(settings, "smtp_from", "noreply@example.com")
    monkeypatch.setattr(settings, "smtp_from_name", "SocialEval")


def test_alert_sends_then_throttles_same_key(monkeypatch):
    _configure(monkeypatch)
    sent: list[str] = []

    async def fake_send(message, **kwargs):
        sent.append(message["Subject"])

    monkeypatch.setattr(ops_alert.aiosmtplib, "send", fake_send)

    assert ops_alert.send_operations_alert("subj", "body", throttle_key="k") is True
    assert sent == ["subj"]
    # 同 key 第二次被节流，不再发送
    assert ops_alert.send_operations_alert("subj", "body", throttle_key="k") is False
    assert sent == ["subj"]
    # 不同 key 不受影响
    assert ops_alert.send_operations_alert("subj2", "body", throttle_key="k2") is True
    assert sent == ["subj", "subj2"]


def test_no_recipients_skips_send(monkeypatch):
    _configure(monkeypatch, recipients="")
    called: list[int] = []

    async def fake_send(message, **kwargs):
        called.append(1)

    monkeypatch.setattr(ops_alert.aiosmtplib, "send", fake_send)

    assert ops_alert.send_operations_alert("s", "b") is False
    assert not called


def test_email_disabled_skips_send(monkeypatch):
    _configure(monkeypatch, email_enabled=False)
    called: list[int] = []

    async def fake_send(message, **kwargs):
        called.append(1)

    monkeypatch.setattr(ops_alert.aiosmtplib, "send", fake_send)

    assert ops_alert.send_operations_alert("s", "b") is False
    assert not called


def test_smtp_failure_is_swallowed(monkeypatch):
    _configure(monkeypatch)

    async def boom(message, **kwargs):
        raise RuntimeError("smtp down")

    monkeypatch.setattr(ops_alert.aiosmtplib, "send", boom)

    # 不抛错；返回 True 表示已尝试发送（失败被吞并记日志）
    assert ops_alert.send_operations_alert("s", "b", throttle_key="fail") is True


def test_recipients_parsed_from_comma_list(monkeypatch):
    _configure(monkeypatch, recipients=" a@x.com , b@x.com ,, c@x.com ")
    captured: dict[str, str] = {}

    async def fake_send(message, **kwargs):
        captured["to"] = message["To"]

    monkeypatch.setattr(ops_alert.aiosmtplib, "send", fake_send)

    ops_alert.send_operations_alert("s", "b", throttle_key="parse")
    assert captured["to"] == "a@x.com, b@x.com, c@x.com"
