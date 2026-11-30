from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from src.core.time import utc_now
from src.editorial.policy import (
    build_policy_snapshot,
    load_editorial_policy,
    policy_snapshot_digest,
)
from src.models.audit import AuditLog
from src.models.editorial import (
    EditorialOpinion,
    EditorialPolicyVersion,
    EditorialSubmission,
    EditorialUnit,
    Journal,
)
from src.models.evaluation import EvaluationTask, EvaluationWorkUnit
from src.models.paper import Paper
from tests.test_api.conftest import create_user


def _login(client: TestClient, email: str) -> None:
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": "secret123"},
    )
    assert response.status_code == 200


def _seed_completed_recovering_submission(
    db: Session,
    tmp_path: Path,
    *,
    task_status: str = "completed",
    submission_status: str = "recovering",
) -> tuple[EditorialSubmission, EvaluationTask, str]:
    submitter = create_user(db, email="author-resume@example.com", role="submitter")
    journal = Journal(code="resume-law", name="恢复测试法学刊")
    db.add(journal)
    db.flush()

    unit = EditorialUnit(
        journal_id=journal.id,
        code="default",
        name="恢复测试编辑部",
        policy_key="jiaoda-law-v1",
        policy_version="1.1",
        rollout_state="active",
    )
    db.add(unit)
    db.flush()

    base = load_editorial_policy("jiaoda-law-v1")
    snapshot = build_policy_snapshot(
        policy_key="jiaoda-law-v1",
        version="1.1",
        profile=dict(base.profile),
        model_set_version="six-dimension-v2-candidate",
    )
    snapshot["opinion"] = dict(snapshot["opinion"], synthesis_model="")
    policy_row = EditorialPolicyVersion(
        unit_id=unit.id,
        policy_key="jiaoda-law-v1",
        version="1.1",
        status="active",
        snapshot=snapshot,
        content_sha256=policy_snapshot_digest(snapshot),
    )
    db.add(policy_row)
    db.flush()

    paper_file = tmp_path / "paper.txt"
    paper_file.write_text("测试正文", encoding="utf-8")
    paper = Paper(
        title="恢复测试稿件",
        original_filename="paper.txt",
        file_type="txt",
        file_path=str(paper_file),
        status="completed" if task_status == "completed" else "processing",
    )
    db.add(paper)
    db.flush()

    task = EvaluationTask(
        paper_id=paper.id,
        framework_id="law-v2.56.6-20260522",
        provider_names=json.dumps(snapshot["provider_names"]),
        status=task_status,
        failure_stage="opinion_synthesis",
        failure_detail="mock truncation",
    )
    db.add(task)
    db.flush()

    submission = EditorialSubmission(
        unit_id=unit.id,
        paper_id=paper.id,
        evaluation_task_id=task.id,
        title="恢复测试稿件",
        status=submission_status,
        policy_key="jiaoda-law-v1",
        policy_version="1.1",
        policy_version_id=policy_row.id,
        created_by=submitter.id,
    )
    db.add(submission)
    db.flush()

    db.add(
        EvaluationWorkUnit(
            task_id=task.id,
            unit_key="opinion-synthesis",
            phase="opinion_synthesis",
            status="failed",
            failure_detail="mock truncation",
        )
    )
    db.commit()
    return submission, task, submitter.email


def test_admin_retry_resumes_completed_editorial_submission_without_mutating_task(
    client: TestClient,
    db_session: Session,
    tmp_path: Path,
) -> None:
    admin = create_user(db_session, email="admin-resume@example.com", role="admin")
    submission, task, _ = _seed_completed_recovering_submission(db_session, tmp_path)
    dispatched: list[str] = []

    client.app.state.editorial_pipeline_runner = None
    client.app.state.editorial_dispatcher = lambda sid: dispatched.append(sid)

    _login(client, admin.email)
    first = client.post(f"/api/admin/tasks/{task.id}/retry")
    assert first.status_code == 200
    assert first.json()["task_status"] == "completed"
    assert dispatched == [submission.id]

    db_session.refresh(submission)
    db_session.refresh(task)
    assert submission.status == "queued"
    assert task.status == "completed"
    assert task.failure_stage is None
    wu = (
        db_session.query(EvaluationWorkUnit)
        .filter_by(task_id=task.id, unit_key="opinion-synthesis")
        .one()
    )
    assert wu.status == "pending"

    audit = (
        db_session.query(AuditLog)
        .filter_by(action="retry_task", object_id=task.id)
        .one()
    )
    assert audit.details["resume_mode"] == "editorial_stage_resume"
    assert audit.details["auxiliary_models"]["opinion_synthesis"] == (
        "qwen3.7-max-2026-06-08"
    )
    assert len(audit.details["auxiliary_models_sha256"]) == 64

    # Double-click while queued must return 409 Conflict
    second = client.post(f"/api/admin/tasks/{task.id}/retry")
    assert second.status_code == 409
    assert dispatched == [submission.id]


def test_admin_retry_reverts_recovering_when_dispatch_fails_and_blocks_withdrawn(
    client: TestClient,
    db_session: Session,
    tmp_path: Path,
) -> None:
    admin = create_user(db_session, email="admin-fail@example.com", role="admin")
    submission, task, _ = _seed_completed_recovering_submission(db_session, tmp_path)

    def broken_dispatcher(_: str) -> None:
        raise RuntimeError("redis unavailable")

    client.app.state.editorial_pipeline_runner = None
    client.app.state.editorial_dispatcher = broken_dispatcher

    _login(client, admin.email)
    response = client.post(f"/api/admin/tasks/{task.id}/retry")
    assert response.status_code == 503
    db_session.refresh(submission)
    assert submission.status == "recovering"

    submission.status = "withdrawn"
    db_session.commit()
    withdrawn_resp = client.post(f"/api/admin/tasks/{task.id}/retry")
    assert withdrawn_resp.status_code == 409


def test_submitter_opinion_blocked_while_recovering_or_withdrawn(
    client: TestClient,
    db_session: Session,
    tmp_path: Path,
) -> None:
    submission, _, submitter_email = _seed_completed_recovering_submission(
        db_session, tmp_path, submission_status="recovering"
    )
    db_session.add(
        EditorialOpinion(
            submission_id=submission.id,
            opinion_type="ai_synthesis",
            version=1,
            sequence=1,
            content={
                "synthesis": "未闭环综合意见不应提前暴露",
                "consensus_points": [],
                "disagreement_points": [],
                "priority_issues": [],
                "modification_suggestions": ["【必改】示例"],
            },
            model_name="qwen3.7-max-2026-06-08",
            provider_name="DashScopeProvider",
            is_locked=True,
        )
    )
    db_session.commit()

    _login(client, submitter_email)
    blocked = client.get(f"/api/submitter/submissions/{submission.id}/opinion")
    assert blocked.status_code == 200
    assert blocked.json()["ready"] is False

    submission.status = "withdrawn"
    db_session.commit()
    blocked_withdrawn = client.get(
        f"/api/submitter/submissions/{submission.id}/opinion"
    )
    assert blocked_withdrawn.status_code == 200
    assert blocked_withdrawn.json()["ready"] is False

    submission.status = "awaiting_editor"
    db_session.commit()
    allowed = client.get(f"/api/submitter/submissions/{submission.id}/opinion")
    assert allowed.status_code == 200
    assert allowed.json()["ready"] is True


def test_health_operations_reports_recovering_and_stalled_submissions(
    client: TestClient,
    db_session: Session,
    tmp_path: Path,
) -> None:
    admin = create_user(db_session, email="admin-ops@example.com", role="admin")
    submission, _, _ = _seed_completed_recovering_submission(
        db_session, tmp_path, submission_status="recovering"
    )
    _login(client, admin.email)
    resp = client.get("/api/health/operations")
    assert resp.status_code == 200
    body = resp.json()
    assert body["recovering_submissions"] == 1
    assert body["stalled_submissions"] == 0

    submission.status = "queued"
    submission.updated_at = utc_now() - timedelta(minutes=60)
    db_session.commit()
    resp2 = client.get("/api/health/operations")
    assert resp2.status_code == 200
    assert resp2.json()["recovering_submissions"] == 0
    assert resp2.json()["stalled_submissions"] == 1
