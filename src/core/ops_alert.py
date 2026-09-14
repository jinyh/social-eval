"""运维告警：关键基础设施失败（如模型供应商凭据失效）时直发运维邮件。

设计要点：
- 独立于面向用户的 EmailDelivery 队列，不产生用户可见记录；
- 只在同步上下文调用（Celery 任务包装层、worker 启动信号），用 ``asyncio.run``
  驱动一次 SMTP 发送，避免在 async provider 内部发信触发 event-loop 问题；
- best-effort：未配置收件人/未启用邮件/发送异常都只记日志，绝不影响主流程；
- 进程内按 ``throttle_key`` 节流，防止死密钥在每个工作单元上刷屏。
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from email.message import EmailMessage

import aiosmtplib

from src.core.config import settings

logger = logging.getLogger(__name__)

_THROTTLE_SECONDS = 900.0  # 同一进程内相同 throttle_key 至少间隔 15 分钟
_last_sent: dict[str, float] = {}
_lock = threading.Lock()


def _recipients() -> list[str]:
    return [
        item.strip()
        for item in settings.operations_alert_recipients.split(",")
        if item.strip()
    ]


async def _send(subject: str, body: str) -> None:
    recipients = _recipients()
    message = EmailMessage()
    message["From"] = f"{settings.smtp_from_name} <{settings.smtp_from}>"
    message["To"] = ", ".join(recipients)
    message["Subject"] = subject
    message.set_content(body)
    await aiosmtplib.send(
        message,
        hostname=settings.smtp_host,
        port=settings.smtp_port,
        username=settings.smtp_user or None,
        password=settings.smtp_password or None,
        use_tls=settings.smtp_ssl,
        start_tls=settings.smtp_starttls,
        timeout=settings.smtp_timeout,
    )


def send_operations_alert(
    subject: str,
    body: str,
    *,
    throttle_key: str | None = None,
) -> bool:
    """尽力发送一封运维告警邮件，返回是否实际尝试了发送。

    无论是否发送成功都会以 CRITICAL 级别记日志，确保即使邮件通道不可用，
    故障也在日志中可见。
    """
    key = throttle_key or subject
    now = time.monotonic()
    with _lock:
        last = _last_sent.get(key)
        if last is not None and (now - last) < _THROTTLE_SECONDS:
            logger.info("运维告警节流跳过：%s", subject)
            return False
        _last_sent[key] = now

    logger.critical("运维告警：%s\n%s", subject, body)

    recipients = _recipients()
    if not recipients:
        logger.warning("运维告警未发送邮件：未配置 OPERATIONS_ALERT_RECIPIENTS")
        return False
    if not settings.email_enabled or not settings.smtp_host:
        logger.warning("运维告警未发送邮件：邮件未启用或未配置 SMTP_HOST")
        return False

    def _runner() -> None:
        try:
            asyncio.run(_send(subject, body))
        except Exception as exc:  # 告警失败不得影响主流程
            logger.error("运维告警发送失败：%s", exc)

    try:
        asyncio.get_running_loop()
        running = True
    except RuntimeError:
        running = False
    if running:
        # 兜底：若在事件循环内被误调用，放到独立线程发送，避免 RuntimeError
        threading.Thread(target=_runner, daemon=True).start()
    else:
        _runner()
    return True


def reset_alert_throttle() -> None:
    """清空节流状态，仅用于测试。"""
    with _lock:
        _last_sent.clear()
