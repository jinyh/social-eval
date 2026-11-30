from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from src.core.time import utc_now
from src.evaluation.providers.base import BaseProvider
from src.models.evaluation import AICallLog


async def generate_json_with_audit(
    db: Session,
    *,
    task_id: str,
    provider: BaseProvider,
    call_type: str,
    prompt: str,
    dimension_key: str = "__editorial__",
    round_number: int = 1,
    validator: Callable[[dict[str, Any]], Any] | None = None,
) -> Any:
    """通过 provider 抽象调用模型，持久化原始输出与契约校验结果。"""

    started_at = utc_now()
    started = time.monotonic()
    try:
        payload = await provider.generate_json_response(prompt)
    except Exception as exc:
        completed_at = utc_now()
        raw_response = getattr(exc, "raw_response", None)
        db.add(
            AICallLog(
                task_id=task_id,
                model_name=provider.model_name,
                provider_name=provider.__class__.__name__,
                dimension_key=dimension_key,
                prompt_text=prompt,
                response_text=str(raw_response or ""),
                duration_ms=int((time.monotonic() - started) * 1000),
                round_number=round_number,
                call_type=call_type,
                status="failed",
                failure_detail=str(exc),
                started_at=started_at,
                completed_at=completed_at,
            )
        )
        db.commit()
        raise

    metadata = getattr(provider, "_last_response_metadata", None)
    raw_content = metadata.get("raw_content") if isinstance(metadata, dict) else None
    response_text = (
        raw_content
        if isinstance(raw_content, str) and raw_content
        else json.dumps(payload, ensure_ascii=False)
    )
    duration_ms = int((time.monotonic() - started) * 1000)

    result: Any = payload
    if validator is not None:
        try:
            result = validator(payload)
        except ValueError as exc:
            completed_at = utc_now()
            db.add(
                AICallLog(
                    task_id=task_id,
                    model_name=provider.model_name,
                    provider_name=provider.__class__.__name__,
                    dimension_key=dimension_key,
                    prompt_text=prompt,
                    response_text=response_text,
                    duration_ms=duration_ms,
                    round_number=round_number,
                    call_type=call_type,
                    status="failed",
                    failure_detail=f"contract_validation_error: {exc}",
                    started_at=started_at,
                    completed_at=completed_at,
                )
            )
            db.commit()
            raise

    completed_at = utc_now()
    db.add(
        AICallLog(
            task_id=task_id,
            model_name=provider.model_name,
            provider_name=provider.__class__.__name__,
            dimension_key=dimension_key,
            prompt_text=prompt,
            response_text=response_text,
            duration_ms=duration_ms,
            round_number=round_number,
            call_type=call_type,
            status="success",
            started_at=started_at,
            completed_at=completed_at,
        )
    )
    db.commit()
    return result
