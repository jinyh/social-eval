import logging

from celery import Celery
from celery.signals import worker_ready

from src.core.config import settings

logger = logging.getLogger(__name__)

celery_app = Celery(
    "socialeval",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=[
        "src.tasks.evaluation_task",
        "src.tasks.editorial_task",
        "src.tasks.email_task",
    ],
)

celery_app.conf.task_ignore_result = True


@worker_ready.connect
def _probe_provider_credentials(sender=None, **kwargs) -> None:
    """worker 就绪时探测模型供应商凭据；失效则告警，但绝不阻塞启动。

    让失效的 API Key 在 worker 启动即暴露，而不是等第一篇用户投稿评审失败。
    """
    from src.core.ops_alert import send_operations_alert
    from src.evaluation.providers.credential_probe import probe_dashscope_credentials

    try:
        if not probe_dashscope_credentials():
            send_operations_alert(
                "模型供应商凭据失效（worker 启动探针）",
                "worker 启动时探测 DashScope 端点返回 401/invalid_api_key，"
                "AI 评审（六维/五轴/综合意见/匿名化/precheck）将全部失败。"
                "请立即更换 DASHSCOPE_API_KEY 及配对的 DASHSCOPE_BASE_URL。",
                throttle_key="provider_auth",
            )
    except Exception as exc:  # 探针自身异常不得拖垮 worker 启动
        logger.warning("启动凭据探针异常（已忽略）：%s", exc)
