"""启动期模型供应商凭据探针。

worker 启动时对配置的 DashScope 端点做一次 1-token canary 调用，让失效的
API Key 在启动即暴露（触发运维告警），而不是等到第一篇用户投稿评审失败。

探针只对认证失败（401/invalid_api_key）判定为凭据失效；网络错误、超时、
模型不存在等记 warning 并视为"未决"，避免误报。
"""

from __future__ import annotations

import logging

import openai

from src.core.config import settings
from src.evaluation.providers.utils import is_provider_auth_error

logger = logging.getLogger(__name__)

# 默认探测一个生产在用的模型；端点若不再托管该模型会得到非认证错误，
# 探针按"未决"处理，不会误报凭据失效。
DEFAULT_PROBE_MODEL = "glm-5.2"
_PROBE_TIMEOUT_SECONDS = 30.0


def probe_dashscope_credentials(model: str = DEFAULT_PROBE_MODEL) -> bool:
    """探测 DashScope 凭据有效性。

    返回 True 表示凭据有效或无法判定（未配置/网络问题/模型不存在）；
    返回 False 表示确认认证失败（401/invalid_api_key），调用方应告警。
    """
    if not settings.dashscope_api_key:
        logger.warning("DashScope 凭据探针跳过：未配置 DASHSCOPE_API_KEY")
        return True

    client = openai.OpenAI(
        api_key=settings.dashscope_api_key,
        base_url=settings.dashscope_base_url,
        timeout=_PROBE_TIMEOUT_SECONDS,
    )
    try:
        client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": "ping"}],
            max_tokens=1,
        )
        logger.info("DashScope 凭据探针通过（model=%s）", model)
        return True
    except Exception as exc:
        if is_provider_auth_error(exc):
            logger.critical(
                "DashScope 凭据探针失败：API Key 无效（model=%s）：%s", model, exc
            )
            return False
        logger.warning("DashScope 凭据探针未决（非认证错误，model=%s）：%s", model, exc)
        return True
    finally:
        try:
            client.close()
        except Exception:  # 关闭失败无需影响探针结论
            pass
