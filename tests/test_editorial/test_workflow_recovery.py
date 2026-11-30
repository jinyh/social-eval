from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy.orm import Session

import src.editorial.reporting as reporting_module
import src.editorial.workflow as workflow_module
from src.editorial.policy import (
    auxiliary_models_digest,
    build_policy_snapshot,
    load_editorial_policy,
    policy_snapshot_digest,
    resolve_editorial_auxiliary_models,
)
from src.editorial.workflow import run_editorial_pipeline
from src.evaluation.providers.base import BaseProvider
from src.evaluation.schemas import DimensionResult
from src.knowledge.loader import load_framework
from src.knowledge.registry import resolve_framework_path
from src.models.editorial import (
    EditorialDocument,
    EditorialOpinion,
    EditorialPolicyVersion,
    EditorialSubmission,
    EditorialUnit,
    Journal,
    Notification,
    PositionAssessment,
)
from src.models.evaluation import DimensionScore, EvaluationTask, EvaluationWorkUnit
from src.models.paper import Paper
from src.models.reliability import ReliabilityResult
from src.models.user import User


class _RecordingProvider(BaseProvider):
    def __init__(
        self,
        model_name: str,
        *,
        fail_on: str | None = None,
    ) -> None:
        self.model_name = model_name
        self.fail_on = fail_on
        self.calls: list[str] = []

    async def generate_json_response(self, prompt: str) -> dict:
        self.calls.append(prompt)
        if self.fail_on and self.fail_on in prompt:
            raise ValueError(f"forced failure on {self.fail_on}")
        if "适配性" in prompt:
            return {
                "status": "pass",
                "reasons": "单段字符串适配理由",
                "evidence_quotes": ["原文引文一"],
                "requires_editor_confirmation": False,
            }
        if "综合意见" in prompt or "综合器" in prompt:
            return {
                "synthesis": "本文选题具有明确法学意义，论证框架清晰。",
                "consensus_points": ["问题意识明确"],
                "disagreement_points": ["部分评审认为理论深化空间仍存"],
                "priority_issues": ["核验关键法条衔接"],
                "modification_suggestions": ["【必改】补强核心概念界定。"],
            }
        return {"status": "pass", "issues": [], "recommendation": "continue"}

    async def evaluate_dimension(self, prompt: str) -> DimensionResult:
        raise NotImplementedError


def _seed_editorial_fixture(
    db: Session,
    tmp_path: Path,
    *,
    synthesis_model: str = "",
    task_status: str = "completed",
    complete_six_dim: bool = True,
    with_position: bool = True,
) -> tuple[EditorialSubmission, EvaluationTask, Paper]:
    editor = User(
        email="editor-wf@example.com",
        hashed_password="x",
        role="editor",
        is_active=True,
    )
    db.add(editor)
    db.flush()

    journal = Journal(code="wf-law", name="测试法学刊")
    db.add(journal)
    db.flush()

    unit = EditorialUnit(
        journal_id=journal.id,
        code="default",
        name="测试法学编辑部",
        policy_key="jiaoda-law-v1",
        policy_version="1.1",
        rollout_state="shadow",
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
    snapshot["opinion"] = dict(snapshot["opinion"], synthesis_model=synthesis_model)
    policy_row = EditorialPolicyVersion(
        unit_id=unit.id,
        policy_key="jiaoda-law-v1",
        version="1.1",
        status="trial",
        snapshot=snapshot,
        content_sha256=policy_snapshot_digest(snapshot),
    )
    db.add(policy_row)
    db.flush()

    anon_path = tmp_path / "anon.txt"
    anon_path.write_text("摘要：测试法学论文。\n\n正文内容。" * 50, encoding="utf-8")
    view_path = tmp_path / "view.json"
    view_path.write_text("[]", encoding="utf-8")

    paper = Paper(
        title="测试论文",
        original_filename="paper.txt",
        file_type="txt",
        file_path=str(anon_path),
        precheck_status="pass",
        precheck_result={
            "status": "pass",
            "issues": [],
            "recommendation": "continue",
        },
        aggregate_result={"final_score": 82.5, "base_score": 80.0, "bonus_score": 2.5}
        if complete_six_dim
        else None,
    )
    db.add(paper)
    db.flush()

    provider_names = list(snapshot["provider_names"])
    framework_path = str(resolve_framework_path())
    task = EvaluationTask(
        paper_id=paper.id,
        framework_id="law-v2.56.6-20260522",
        framework_path=framework_path,
        provider_names=json.dumps(provider_names),
        status=task_status,
        cross_review_enabled=True,
        final_round=2,
        model_set_version="six-dimension-v2-candidate",
        review_protocol_version="six_dimension_peer_review",
    )
    db.add(task)
    db.flush()

    submission = EditorialSubmission(
        unit_id=unit.id,
        paper_id=paper.id,
        evaluation_task_id=task.id,
        title="测试论文",
        status="recovering",
        responsible_editor_id=editor.id,
        anonymization_status="confirmed",
        anonymization_result={"ai_anonymization": {"attempted": True}},
        formal_check_status="pass",
        formal_check_result={"status": "pass", "issues": []},
        fit_status="pass",
        fit_result={"status": "pass", "reasons": ["适配"], "evidence_quotes": ["引文"]},
        policy_key="jiaoda-law-v1",
        policy_version="1.1",
        policy_version_id=policy_row.id,
        created_by=editor.id,
    )
    db.add(submission)
    db.flush()

    db.add_all(
        [
            EditorialDocument(
                submission_id=submission.id,
                kind="anonymized",
                version=1,
                file_path=str(anon_path),
                sha256="a" * 64,
            ),
            EditorialDocument(
                submission_id=submission.id,
                kind="anonymized_view",
                version=1,
                file_path=str(view_path),
                sha256="b" * 64,
            ),
        ]
    )

    framework = load_framework(framework_path)
    if complete_six_dim:
        for dim in framework.dimensions:
            for model in provider_names:
                db.add(
                    DimensionScore(
                        task_id=task.id,
                        dimension_key=dim.key,
                        model_name=model,
                        round_number=2,
                        score=82.0,
                        structured_payload={"band": "excellent"},
                    )
                )
            db.add(
                ReliabilityResult(
                    task_id=task.id,
                    dimension_key=dim.key,
                    round_number=2,
                    mean_score=82.0,
                    std_score=2.0,
                    is_high_confidence=True,
                    model_scores={m: 82.0 for m in provider_names},
                )
            )
    if with_position:
        db.add(
            PositionAssessment(
                submission_id=submission.id,
                version=1,
                status="completed",
                result_data={
                    "framework_version": "0.3",
                    "models": ["deepseek-v4-pro", "qwen3.7-max-2026-06-08"],
                    "round2_policy": {"mode": "skip"},
                    "final": {"total_score": 6, "review_required": False},
                },
            )
        )
    db.commit()
    return submission, task, paper


def test_resolve_editorial_auxiliary_models_decouples_from_providers_zero() -> None:
    policy = load_editorial_policy("jiaoda-law-v1")
    explicit = resolve_editorial_auxiliary_models(policy)
    assert explicit["precheck"] == "qwen3.7-max-2026-06-08"
    assert explicit["journal_fit"] == "qwen3.7-max-2026-06-08"
    assert explicit["opinion_synthesis"] == "qwen3.7-max-2026-06-08"
    assert len(auxiliary_models_digest(explicit)) == 64

    empty_synth_policy = load_editorial_policy("jiaoda-law-v1")
    empty_synth_policy = type(empty_synth_policy)(
        **{
            **empty_synth_policy.__dict__,
            "opinion": {**empty_synth_policy.opinion, "synthesis_model": ""},
        }
    )
    fallback = resolve_editorial_auxiliary_models(empty_synth_policy)
    assert fallback["opinion_synthesis"] == "qwen3.7-max-2026-06-08"


@pytest.mark.asyncio
async def test_opinion_synthesis_uses_default_qwen_not_glm_and_skips_completed_six_dim(
    db_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(reporting_module, "REPORT_ROOT", tmp_path / "reports")
    submission, task, _ = _seed_editorial_fixture(
        db_session, tmp_path, synthesis_model=""
    )
    created: dict[str, _RecordingProvider] = {}

    def fake_factory(names: list[str]) -> list[BaseProvider]:
        result: list[BaseProvider] = []
        for name in names:
            inst = created.setdefault(name, _RecordingProvider(name))
            result.append(inst)
        return result

    with patch.object(workflow_module, "run_evaluation_pipeline") as mock_six_dim:
        res = await run_editorial_pipeline(
            submission.id, db_session, provider_factory=fake_factory
        )

    mock_six_dim.assert_not_called()
    assert res["status"] == "awaiting_editor"
    opinion = (
        db_session.query(EditorialOpinion)
        .filter_by(submission_id=submission.id, opinion_type="ai_synthesis")
        .one()
    )
    # Must use explicit default qwen3.7-max-2026-06-08, NOT providers[0] (glm-5.2)
    assert opinion.model_name == "qwen3.7-max-2026-06-08"
    assert created["glm-5.2"].calls == []
    db_session.refresh(submission)
    assert submission.current_report_version == 1


@pytest.mark.asyncio
async def test_completed_task_missing_r2_slots_raises_and_marks_recovering(
    db_session: Session,
    tmp_path: Path,
) -> None:
    submission, task, _ = _seed_editorial_fixture(
        db_session, tmp_path, complete_six_dim=False
    )
    alerts: list[tuple[str, str]] = []

    with (
        patch.object(
            workflow_module,
            "send_operations_alert",
            side_effect=lambda subj, body, **kw: alerts.append((subj, body)),
        ),
        pytest.raises(RuntimeError, match="缺少完整终轮评分"),
    ):
        await run_editorial_pipeline(
            submission.id,
            db_session,
            provider_factory=lambda names: [_RecordingProvider(n) for n in names],
        )

    db_session.refresh(task)
    db_session.refresh(submission)
    assert task.status == "completed"
    assert task.failure_stage == "six_dimension"
    assert submission.status == "recovering"
    assert len(alerts) == 1


@pytest.mark.asyncio
async def test_stage_failure_marks_work_unit_failed_and_preserves_completed_task(
    db_session: Session,
    tmp_path: Path,
) -> None:
    submission, task, _ = _seed_editorial_fixture(
        db_session, tmp_path, synthesis_model=""
    )
    alerts: list[str] = []

    def failing_factory(names: list[str]) -> list[BaseProvider]:
        return [_RecordingProvider(n, fail_on="综合") for n in names]

    with (
        patch.object(
            workflow_module,
            "send_operations_alert",
            side_effect=lambda subj, body, **kw: alerts.append(subj),
        ),
        pytest.raises(ValueError, match="综合摘要连续两次不符合契约"),
    ):
        await run_editorial_pipeline(
            submission.id, db_session, provider_factory=failing_factory
        )

    db_session.refresh(task)
    db_session.refresh(submission)
    wu = (
        db_session.query(EvaluationWorkUnit)
        .filter_by(task_id=task.id, unit_key="opinion-synthesis")
        .one()
    )
    assert task.status == "completed"
    assert task.failure_stage == "opinion_synthesis"
    assert wu.status == "failed"
    assert wu.failure_detail is not None
    assert submission.status == "recovering"
    assert len(alerts) == 1


@pytest.mark.asyncio
async def test_report_failure_does_not_mark_ready_or_send_ready_notification(
    db_session: Session,
    tmp_path: Path,
) -> None:
    submission, task, _ = _seed_editorial_fixture(
        db_session, tmp_path, synthesis_model=""
    )

    with (
        patch.object(
            workflow_module,
            "generate_editorial_report",
            side_effect=OSError("disk full"),
        ),
        patch.object(workflow_module, "send_operations_alert"),
        pytest.raises(OSError, match="disk full"),
    ):
        await run_editorial_pipeline(
            submission.id,
            db_session,
            provider_factory=lambda names: [_RecordingProvider(n) for n in names],
        )

    db_session.refresh(submission)
    assert submission.status == "recovering"
    assert submission.recommendation_state == "withheld"
    ready_notifs = (
        db_session.query(Notification)
        .filter_by(object_id=submission.id, event_type="editorial_review_ready")
        .all()
    )
    assert ready_notifs == []
    wu = (
        db_session.query(EvaluationWorkUnit)
        .filter_by(task_id=task.id, unit_key="report")
        .one()
    )
    assert wu.status == "failed"
