from __future__ import annotations

import asyncio

from src.core.database import SessionLocal
from src.core.exceptions import ProviderAuthError
from src.core.ops_alert import send_operations_alert
from src.evaluation.orchestrator import run_evaluation_pipeline
from src.tasks.celery_app import celery_app


@celery_app.task(name="socialeval.run_evaluation_task")
def run_evaluation_task(task_id: str) -> None:
    db = SessionLocal()
    try:
        asyncio.run(run_evaluation_pipeline(task_id, db))
    except ProviderAuthError as exc:
        send_operations_alert(
            "模型供应商凭据失效，评价任务中断",
            f"评价任务 {task_id} 因模型供应商认证失败（401/invalid_api_key）中断：{exc}\n"
            "请检查并更换 DASHSCOPE_API_KEY 及配对的 DASHSCOPE_BASE_URL。",
            throttle_key="provider_auth",
        )
        raise
    finally:
        db.close()


def dispatch_evaluation_task(task_id: str) -> None:
    run_evaluation_task.delay(task_id)
