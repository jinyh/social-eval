from __future__ import annotations

import asyncio
import json

from sqlalchemy.orm import Session

from src.core.config import settings
from src.core.exceptions import (
    ProviderAuthError,
    ProviderCallError,
    ProviderTimeoutError,
)
from src.editorial.ai_calls import generate_json_with_audit
from src.editorial.policy import EditorialPolicy
from src.editorial.presentation import localize_synthesis_payload
from src.evaluation.providers.base import BaseProvider
from src.models.editorial import EditorialOpinion


_REQUIRED_SYNTHESIS_FIELDS = {
    "synthesis",
    "consensus_points",
    "disagreement_points",
    "priority_issues",
    "modification_suggestions",
}


def _validate_synthesis(payload: dict) -> None:
    missing = sorted(_REQUIRED_SYNTHESIS_FIELDS - set(payload))
    if missing:
        raise ValueError(f"综合摘要缺少字段：{'、'.join(missing)}")
    if not isinstance(payload["synthesis"], str) or not payload["synthesis"].strip():
        raise ValueError("综合摘要字段 synthesis 必须为非空字符串")
    for key in _REQUIRED_SYNTHESIS_FIELDS - {"synthesis"}:
        if not isinstance(payload[key], list):
            raise ValueError(f"综合摘要字段 {key} 必须为列表")


def _validate_and_localize_synthesis(payload: dict) -> dict:
    """校验综合意见输出契约并执行中文标签本地化。"""

    _validate_synthesis(payload)
    return localize_synthesis_payload(payload)


async def generate_editorial_opinions(
    db: Session,
    *,
    submission_id: str,
    task_id: str,
    providers: list[BaseProvider],
    policy: EditorialPolicy,
    anonymized_text: str,
    evaluation_context: dict,
) -> list[EditorialOpinion]:
    """基于既有评审结果生成一份综合摘要，不重复调用全文独立意见。"""

    del anonymized_text  # 综合阶段只使用已持久化的评分、证据和分歧摘要。
    existing = (
        db.query(EditorialOpinion)
        .filter(
            EditorialOpinion.submission_id == submission_id,
            EditorialOpinion.opinion_type == "ai_synthesis",
        )
        .order_by(EditorialOpinion.version.desc())
        .first()
    )
    if existing is not None:
        return [existing]
    if not providers:
        raise ValueError("生成综合摘要至少需要配置一个评审提供方")

    context = json.dumps(evaluation_context, ensure_ascii=False)
    base_prompt = policy.opinion["synthesis_prompt_template"]
    provider = providers[0]
    timeout = getattr(provider, "timeout", settings.provider_timeout)
    last_error: Exception | None = None
    last_truncated = False
    payload: dict | None = None

    for attempt in range(2):
        if attempt == 0:
            retry_notice = ""
        elif last_truncated:
            retry_notice = (
                "\n\n上一次输出因篇幅过长被截断（finish_reason=length），未能闭合完整 JSON。"
                "本次请精简表述：synthesis 不超过 600 字，"
                "consensus_points、disagreement_points、priority_issues、"
                "modification_suggestions 四个数组各不超过 5 条且每条不超过 120 字，"
                "严禁重复展开，必须输出完整合法的 5 字段 JSON。"
            )
        else:
            retry_notice = (
                f"\n\n上一次输出不符合契约（原因：{last_error}）。"
                "不得省略或改写字段名，必须严格输出包含 synthesis（非空字符串）以及 "
                "consensus_points、disagreement_points、priority_issues、"
                "modification_suggestions（均为字符串数组）的完整 JSON。"
            )
        try:
            payload = await asyncio.wait_for(
                generate_json_with_audit(
                    db,
                    task_id=task_id,
                    provider=provider,
                    call_type="editorial_opinion_synthesis",
                    prompt=base_prompt
                    + retry_notice
                    + "\n\n评审意见、分歧与其他辅助材料：\n"
                    + context,
                    dimension_key="__opinion_synthesis__",
                    validator=_validate_and_localize_synthesis,
                ),
                timeout=timeout,
            )
            break
        except ProviderAuthError:
            raise
        except asyncio.TimeoutError as exc:
            raise ProviderTimeoutError(provider.model_name, timeout) from exc
        except ProviderCallError as exc:
            if getattr(exc, "finish_reason", None) == "length" and attempt == 0:
                last_error = exc
                last_truncated = True
                continue
            raise
        except ValueError as exc:
            last_error = exc
            last_truncated = False
            if attempt == 1:
                raise ValueError(f"综合摘要连续两次不符合契约：{exc}") from exc

    assert payload is not None
    synthesis = EditorialOpinion(
        submission_id=submission_id,
        opinion_type="ai_synthesis",
        version=1,
        sequence=1,
        content=payload,
        model_name=provider.model_name,
        provider_name=provider.__class__.__name__,
        is_locked=True,
    )
    db.add(synthesis)
    db.commit()
    db.refresh(synthesis)
    return [synthesis]
