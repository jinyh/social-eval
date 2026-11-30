from __future__ import annotations

import inspect

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from src.api.auth.dependencies import require_roles
from src.api.schemas.admin import AdminTaskActionResponse
from src.core.audit import record_audit_log
from src.core.database import get_db
from src.core.state_machine import ensure_valid_task_transition
from src.core.time import utc_now
from src.editorial.policy import (
    auxiliary_models_digest,
    resolve_editorial_auxiliary_models,
    resolve_submission_policy,
)
from src.models.editorial import EditorialSubmission
from src.models.evaluation import EvaluationTask, EvaluationWorkUnit
from src.models.paper import Paper
from src.models.user import User

router = APIRouter()

_TERMINAL_SUBMISSION_STATUSES = {
    "withdrawn",
    "completed",
    "sent_for_external_review",
}
_DOWNSTREAM_EDITORIAL_PHASES = (
    "position_r1",
    "position_r2",
    "opinion_synthesis",
    "report",
)


async def _dispatch_retry(request: Request, db: Session, task_id: str) -> None:
    submission = (
        db.query(EditorialSubmission)
        .filter(EditorialSubmission.evaluation_task_id == task_id)
        .first()
    )
    if submission is not None:
        runner = getattr(request.app.state, "editorial_pipeline_runner", None)
        if runner is not None:
            result = runner(submission.id, db)
            if inspect.isawaitable(result):
                await result
            return
        dispatcher = getattr(request.app.state, "editorial_dispatcher", None)
        if dispatcher is None:
            raise RuntimeError("No editorial task dispatcher configured")
        dispatcher(submission.id)
        return
    pipeline_runner = getattr(request.app.state, "pipeline_runner", None)
    if pipeline_runner is not None:
        result = pipeline_runner(task_id, db)
        if inspect.isawaitable(result):
            await result
        return
    task_dispatcher = getattr(request.app.state, "task_dispatcher", None)
    if task_dispatcher is None:
        raise RuntimeError("No task dispatcher configured")
    task_dispatcher(task_id)


def _load_task_and_paper(db: Session, task_id: str) -> tuple[EvaluationTask, Paper]:
    task = db.get(EvaluationTask, task_id)
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Task not found"
        )
    paper = db.get(Paper, task.paper_id)
    if paper is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Paper not found"
        )
    return task, paper


def _reset_work_units_for_retry(
    db: Session,
    task_id: str,
    *,
    phases: tuple[str, ...] | None = None,
) -> None:
    query = db.query(EvaluationWorkUnit).filter(
        EvaluationWorkUnit.task_id == task_id,
        EvaluationWorkUnit.status.in_(("running", "failed")),
    )
    if phases is not None:
        query = query.filter(EvaluationWorkUnit.phase.in_(phases))
    for unit in query.all():
        unit.status = "pending"
        unit.failure_detail = None
        db.add(unit)


@router.post("/tasks/{task_id}/retry", response_model=AdminTaskActionResponse)
async def retry_task(
    task_id: str,
    request: Request,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> AdminTaskActionResponse:
    """管理员重试失败或中断的评价/编辑投稿任务，支持已完成六维后的阶段断点恢复。"""

    task, paper = _load_task_and_paper(db, task_id)
    submissions = (
        db.query(EditorialSubmission)
        .filter(EditorialSubmission.evaluation_task_id == task.id)
        .all()
    )
    if len(submissions) > 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="任务关联了多条编辑投稿，需人工核查",
        )
    submission = submissions[0] if submissions else None

    if submission is not None and submission.status in _TERMINAL_SUBMISSION_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"投稿当前状态为 {submission.status}，不允许重试",
        )

    audit_details: dict = {"paper_id": paper.id}
    reverted_submission_id: str | None = None
    previous_task_status = task.status
    previous_paper_status = paper.status

    if task.status == "completed" and submission is not None:
        if submission.status != "recovering":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"投稿当前状态为 {submission.status}，不允许按已完成任务恢复",
            )
        claimed = (
            db.query(EditorialSubmission)
            .filter(
                EditorialSubmission.id == submission.id,
                EditorialSubmission.status == "recovering",
            )
            .update(
                {"status": "queued", "updated_at": utc_now()},
                synchronize_session=False,
            )
        )
        if claimed != 1:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="该投稿已在恢复队列中或状态已变更",
            )
        reverted_submission_id = submission.id
        aux_models = resolve_editorial_auxiliary_models(
            resolve_submission_policy(db, submission)
        )
        task.failure_detail = None
        task.failure_stage = None
        _reset_work_units_for_retry(db, task.id, phases=_DOWNSTREAM_EDITORIAL_PHASES)
        db.add(task)
        audit_details.update(
            {
                "submission_id": submission.id,
                "resume_mode": "editorial_stage_resume",
                "auxiliary_models": aux_models,
                "auxiliary_models_sha256": auxiliary_models_digest(aux_models),
            }
        )
        db.commit()
    else:
        ensure_valid_task_transition(task.status, "processing")
        if submission is not None and submission.status == "recovering":
            claimed = (
                db.query(EditorialSubmission)
                .filter(
                    EditorialSubmission.id == submission.id,
                    EditorialSubmission.status == "recovering",
                )
                .update(
                    {"status": "queued", "updated_at": utc_now()},
                    synchronize_session=False,
                )
            )
            if claimed != 1:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="该投稿已在恢复队列中或状态已变更",
                )
            reverted_submission_id = submission.id
            aux_models = resolve_editorial_auxiliary_models(
                resolve_submission_policy(db, submission)
            )
            _reset_work_units_for_retry(db, task.id)
            audit_details.update(
                {
                    "submission_id": submission.id,
                    "resume_mode": "editorial_pipeline_retry",
                    "auxiliary_models": aux_models,
                    "auxiliary_models_sha256": auxiliary_models_digest(aux_models),
                }
            )
        task.status = "processing"
        paper.status = "processing"
        task.failure_detail = None
        task.failure_stage = None
        db.add(task)
        db.add(paper)
        db.commit()

    try:
        await _dispatch_retry(request, db, task.id)
    except Exception as exc:
        db.rollback()
        if reverted_submission_id is not None:
            sub = db.get(EditorialSubmission, reverted_submission_id)
            if sub is not None and sub.status == "queued":
                sub.status = "recovering"
                db.add(sub)
        if previous_task_status != "completed":
            t = db.get(EvaluationTask, task.id)
            p = db.get(Paper, paper.id)
            if t is not None:
                t.status = previous_task_status
                db.add(t)
            if p is not None:
                p.status = previous_paper_status
                db.add(p)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"任务派发失败，已回滚恢复状态：{exc}",
        ) from exc

    db.refresh(task)
    db.refresh(paper)
    record_audit_log(
        db,
        actor_id=current_user.id,
        object_type="evaluation_task",
        object_id=task.id,
        action="retry_task",
        result=task.status,
        details=audit_details,
    )
    return AdminTaskActionResponse(
        task_id=task.id, task_status=task.status, paper_status=paper.status
    )


@router.post("/tasks/{task_id}/close", response_model=AdminTaskActionResponse)
def close_task(
    task_id: str,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> AdminTaskActionResponse:
    task, paper = _load_task_and_paper(db, task_id)
    ensure_valid_task_transition(task.status, "closed")
    task.status = "closed"
    paper.status = "closed"
    db.add(task)
    db.add(paper)
    db.commit()
    record_audit_log(
        db,
        actor_id=current_user.id,
        object_type="evaluation_task",
        object_id=task.id,
        action="close_task",
        result="closed",
        details={"paper_id": paper.id},
    )
    return AdminTaskActionResponse(
        task_id=task.id, task_status=task.status, paper_status=paper.status
    )
