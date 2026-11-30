from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy.orm import Session

from src.core.config import settings
from src.core.email import send_editorial_event_email
from src.core.exceptions import ProviderAuthError
from src.core.ops_alert import send_operations_alert
from src.core.time import utc_now
from src.editorial.ai_anonymization import (
    AIAnonymizationOutcome,
    load_anonymization_config,
    run_ai_anonymization,
)
from src.editorial.anonymization import create_anonymized_artifacts
from src.editorial.decision import band_for_score, build_recommendation
from src.editorial.fit import evaluate_journal_fit
from src.editorial.formal_check import evaluate_formal_completeness
from src.editorial.opinions import generate_editorial_opinions
from src.editorial.policy import (
    EditorialPolicy,
    resolve_editorial_auxiliary_models,
    resolve_submission_policy,
)
from src.editorial.presentation import build_six_dimension_summary
from src.editorial.position import resolve_position_providers, run_position_assessment
from src.editorial.reporting import generate_editorial_report
from src.evaluation.orchestrator import run_evaluation_pipeline
from src.evaluation.precheck import PrecheckResult, run_precheck
from src.evaluation.progress import plan_evaluation_work, set_work_status
from src.evaluation.providers.factory import create_providers
from src.ingestion.preprocessor import process_file
from src.knowledge.loader import load_framework
from src.knowledge.registry import resolve_framework_path
from src.models.editorial import (
    EditorialDocument,
    EditorialOpinion,
    EditorialSubmission,
    EditorialUnit,
    Journal,
    Notification,
    PositionAssessment,
)
from src.models.evaluation import DimensionScore, EvaluationTask
from src.models.paper import Paper
from src.models.reliability import ReliabilityResult
from src.models.user import User


def _final_bands(
    db: Session,
    task: EvaluationTask,
    policy: EditorialPolicy,
) -> tuple[dict[str, str], dict[str, float]]:
    rows = (
        db.query(ReliabilityResult)
        .filter(
            ReliabilityResult.task_id == task.id,
            ReliabilityResult.round_number == task.final_round,
        )
        .all()
    )
    means = {row.dimension_key: row.mean_score for row in rows}
    structured_rows = (
        db.query(DimensionScore)
        .filter(
            DimensionScore.task_id == task.id,
            DimensionScore.round_number == task.final_round,
        )
        .all()
    )
    per_dimension: dict[str, list[str]] = {}
    for row in structured_rows:
        payload = row.structured_payload or {}
        band = payload.get("band") or payload.get("revised_band")
        if band:
            per_dimension.setdefault(row.dimension_key, []).append(str(band))

    bands: dict[str, str] = {}
    for key, mean in means.items():
        model_bands = per_dimension.get(key, [])
        if model_bands and len(set(model_bands)) == 1:
            bands[key] = model_bands[0]
        else:
            bands[key] = band_for_score(mean, policy)
    return bands, means


def _notify_responsible(
    db: Session, submission: EditorialSubmission, event_type: str
) -> None:
    if submission.responsible_editor_id is None:
        return
    db.add(
        Notification(
            user_id=submission.responsible_editor_id,
            event_type=event_type,
            object_type="editorial_submission",
            object_id=submission.id,
            payload={"submission_id": submission.id},
        )
    )
    user = db.get(User, submission.responsible_editor_id)
    if user is not None:
        send_editorial_event_email(
            db=db,
            recipient_email=user.email,
            submission_id=submission.id,
            event_type=event_type,
        )


def _resolve_stage_provider(
    stage: str,
    model_name: str,
    provider_map: dict[str, object],
    factory,
):
    """按显式模型名解析辅助阶段 provider，同模型名优先复用既有实例。"""

    if not model_name:
        raise ValueError(f"编辑阶段 {stage} 未配置有效模型")
    existing = provider_map.get(model_name)
    if existing is not None:
        return existing
    created = factory([model_name])
    if not created:
        raise ValueError(f"无法构造编辑阶段 {stage} 模型：{model_name}")
    provider_map[model_name] = created[0]
    return created[0]


def _has_complete_six_dimension_results(
    db: Session,
    task: EvaluationTask,
    paper: Paper,
    framework,
    provider_names: list[str],
) -> bool:
    """校验已完成六维任务的终轮评分、可靠性与综合汇总是否完整。"""

    expected_dims = {dimension.key for dimension in framework.dimensions}
    expected_models = set(provider_names)
    if not expected_dims or not expected_models or not paper.aggregate_result:
        return False
    final_round = task.final_round or (2 if task.cross_review_enabled else 1)
    score_rows = (
        db.query(DimensionScore.dimension_key, DimensionScore.model_name)
        .filter(
            DimensionScore.task_id == task.id,
            DimensionScore.round_number == final_round,
        )
        .all()
    )
    actual_slots = {(row[0], row[1]) for row in score_rows}
    expected_slots = {
        (dim, model) for dim in expected_dims for model in expected_models
    }
    if not expected_slots.issubset(actual_slots):
        return False
    rel_rows = (
        db.query(ReliabilityResult.dimension_key)
        .filter(
            ReliabilityResult.task_id == task.id,
            ReliabilityResult.round_number == final_round,
        )
        .all()
    )
    actual_rel_dims = {row[0] for row in rel_rows}
    return expected_dims.issubset(actual_rel_dims)


def _record_stage_failure(
    db: Session,
    *,
    task_id: str,
    submission_id: str,
    unit_keys: list[str],
    stage: str,
    exc: Exception,
    mark_task_failed: bool = False,
) -> bool:
    """回滚可能失效的事务，统一落库失败工作单元、任务诊断信息并发送症状告警。

    返回 True 表示稿件已撤稿，调用方应直接返回 withdrawn 而不覆写状态。
    """

    db.rollback()
    submission = db.get(EditorialSubmission, submission_id)
    if submission is not None and submission.status == "withdrawn":
        return True
    task = db.get(EvaluationTask, task_id)
    detail = str(exc)[:1000]
    if task is not None:
        for unit_key in unit_keys:
            set_work_status(
                db,
                task.id,
                unit_key,
                "failed",
                failure_detail=detail,
                commit=False,
            )
        task.failure_stage = stage
        task.failure_detail = detail
        if mark_task_failed and task.status != "completed":
            task.status = "failed"
        db.add(task)
    if submission is not None:
        submission.status = "recovering"
        submission.recommendation_state = "withheld"
        _notify_responsible(db, submission, "editorial_review_failed")
        db.add(submission)
    db.commit()

    if not isinstance(exc, ProviderAuthError):
        send_operations_alert(
            f"编辑预审阶段中断（{stage}）",
            f"投稿 {submission_id}（任务 {task_id}）在 {stage} 阶段执行失败"
            f"（{type(exc).__name__}），已置为 recovering 并扣留建议。"
            "请登录后台核查失败工作单元与调用审计记录。",
            throttle_key=f"editorial_stage_failed:{stage}",
        )
    return False


async def run_editorial_pipeline(
    submission_id: str,
    db: Session,
    *,
    provider_factory=create_providers,
) -> dict:
    """运行编辑预审纵切，所有暂停节点均保留原始结果后返回。"""

    submission = db.get(EditorialSubmission, submission_id)
    if submission is None:
        raise ValueError(f"EditorialSubmission {submission_id} not found")
    if submission.status == "withdrawn":
        return {"status": "withdrawn"}
    paper = db.get(Paper, submission.paper_id)
    task = db.get(EvaluationTask, submission.evaluation_task_id)
    unit = db.get(EditorialUnit, submission.unit_id)
    journal = db.get(Journal, unit.journal_id) if unit else None
    if paper is None or task is None or unit is None or not paper.file_path:
        raise ValueError("编辑投稿所需数据不完整")

    policy = resolve_submission_policy(db, submission)
    auxiliary_models = resolve_editorial_auxiliary_models(policy)
    provider_names = json.loads(task.provider_names or "[]")
    # 登记本流水线创建的全部 provider，结束时在事件循环内统一关闭，
    # 避免 asyncio.run() 关闭循环后客户端 GC 触发 "Event loop is closed" 噪声。
    _created_providers: list = []

    def _tracking_factory(names):
        created = provider_factory(names)
        _created_providers.extend(created)
        return created

    providers = _tracking_factory(provider_names)
    if not providers:
        raise ValueError("未配置评价模型")
    provider_map = {provider.model_name: provider for provider in providers}
    framework = load_framework(task.framework_path or resolve_framework_path())
    plan_evaluation_work(
        db,
        task,
        dimension_keys=[dimension.key for dimension in framework.dimensions],
        provider_names=[provider.model_name for provider in providers],
        include_cross_review=task.cross_review_enabled,
        include_signal_check=framework.autonomous_knowledge_signals is not None,
        include_editorial=True,
    )

    active_stage = "initialization"
    active_unit_keys: list[str] = []
    mark_task_failed_on_error = False

    try:
        active_stage = "anonymization"
        active_unit_keys = ["anonymization"]
        document = (
            db.query(EditorialDocument)
            .filter(
                EditorialDocument.submission_id == submission.id,
                EditorialDocument.kind == "anonymized",
                EditorialDocument.version == 1,
            )
            .first()
        )
        view_document = (
            db.query(EditorialDocument)
            .filter(
                EditorialDocument.submission_id == submission.id,
                EditorialDocument.kind == "anonymized_view",
                EditorialDocument.version == 1,
            )
            .first()
        )
        if document is None:
            set_work_status(db, task.id, "anonymization", "running")
            submission.status = "anonymizing"
            db.commit()
            path, view_path, result, digest, view_digest = create_anonymized_artifacts(
                paper.file_path,
                submission.id,
                version=1,
            )
            documents = [
                EditorialDocument(
                    submission_id=submission.id,
                    kind="anonymized",
                    version=1,
                    file_path=str(path),
                    sha256=digest,
                ),
                EditorialDocument(
                    submission_id=submission.id,
                    kind="anonymized_view",
                    version=1,
                    file_path=str(view_path),
                    sha256=view_digest,
                ),
            ]
            document = documents[0]
            view_document = documents[1]
            submission.anonymization_result = {
                "policy_version": "anonymous-manuscript-v1",
                "document_version": 1,
                "redaction_counts": result.redaction_counts,
                "remaining_markers": result.remaining_markers,
                "requires_confirmation": result.requires_confirmation,
                "risk_flags": result.risk_flags or [],
                "omitted_content_types": result.omitted_content_types or [],
                "human_confirmed": False,
            }
            submission.anonymization_status = "needs_confirmation"
            task.input_file_path = str(path)
            db.add_all(documents)
            db.add(task)
            db.add(submission)
            db.commit()
        anonymization_result = dict(submission.anonymization_result or {})
        ai_result = dict(anonymization_result.get("ai_anonymization") or {})
        if (
            settings.editorial_ai_anonymization_enabled
            and not ai_result.get("attempted")
            and document is not None
            and view_document is not None
        ):
            anonymization_model = "qwen3.7-max-2026-06-08"
            try:
                ai_config = load_anonymization_config()
                anonymization_model = str(ai_config["model_name"])
                anonymization_providers = _tracking_factory([anonymization_model])
                if not anonymization_providers:
                    raise ValueError("未配置匿名检测模型")
                outcome = await run_ai_anonymization(
                    provider=anonymization_providers[0],
                    task_id=task.id,
                    db=db,
                    text_path=Path(document.file_path),
                    view_path=Path(view_document.file_path),
                    config=ai_config,
                )
            except Exception as exc:
                outcome = AIAnonymizationOutcome(
                    model_name=anonymization_model,
                    status="failed",
                    applied_count=0,
                    requires_manual_review=True,
                    uncertainty_reasons=[
                        f"模型身份检测未启动，已安全转为人工确认：{exc}"
                    ],
                    summary="模型辅助匿名未完成",
                    failure_detail=str(exc),
                )
            if outcome.text_sha256:
                document.sha256 = outcome.text_sha256
            if outcome.view_sha256:
                view_document.sha256 = outcome.view_sha256
            redaction_counts = dict(anonymization_result.get("redaction_counts") or {})
            redaction_counts["model_identity"] = outcome.applied_count
            risk_flags = list(anonymization_result.get("risk_flags") or [])
            if outcome.status == "completed":
                risk_flags = [
                    flag
                    for flag in risk_flags
                    if not flag.startswith("未检测到可自动隐去的身份信息")
                ]
            paper_title = (
                submission.title or submission.external_manuscript_id or "本稿件"
            )
            if outcome.requires_manual_review:
                for reason in outcome.uncertainty_reasons:
                    if reason not in risk_flags:
                        risk_flags.append(reason)
                notice = (
                    f"AI 模型已完成对《{paper_title}》的初步身份检测，但存在不确定项，"
                    "流程已暂停并等待编辑核对。"
                )
            else:
                notice = (
                    f"AI 模型已自动检测并处理《{paper_title}》的匿名信息，共精确隐去 "
                    f"{outcome.applied_count} 处；流程已继续，请编辑知悉并抽查。"
                )
                submission.anonymization_status = "confirmed"
                db.add(
                    Notification(
                        user_id=submission.responsible_editor_id
                        or submission.created_by,
                        event_type="anonymization_auto_processed",
                        object_type="editorial_submission",
                        object_id=submission.id,
                        payload={
                            "submission_id": submission.id,
                            "model_name": "AI 模型",
                            "applied_count": outcome.applied_count,
                        },
                    )
                )
            anonymization_result.update(
                {
                    "redaction_counts": redaction_counts,
                    "risk_flags": risk_flags,
                    "requires_confirmation": outcome.requires_manual_review,
                    "auto_confirmed": not outcome.requires_manual_review,
                    "confirmed_by_model": (
                        "AI 模型" if not outcome.requires_manual_review else None
                    ),
                    "confirmed_at": (
                        utc_now().isoformat()
                        if not outcome.requires_manual_review
                        else None
                    ),
                    "notice": notice,
                    "ai_anonymization": {
                        "attempted": True,
                        "model_name": "AI 模型",
                        "status": outcome.status,
                        "applied_count": outcome.applied_count,
                        "requires_manual_review": outcome.requires_manual_review,
                        "uncertainty_reasons": outcome.uncertainty_reasons,
                        "summary": outcome.summary,
                        "failure_detail": outcome.failure_detail,
                    },
                }
            )
            submission.anonymization_result = anonymization_result
            db.add_all([document, view_document, submission])
            db.commit()
        set_work_status(db, task.id, "anonymization", "completed")
        if submission.anonymization_status != "confirmed":
            submission.status = "awaiting_anonymization_confirmation"
            submission.recommendation_state = "withheld"
            db.commit()
            return {"status": submission.status}

        anonymized_text = Path(document.file_path).read_text(encoding="utf-8")
        active_stage = "formal_check"
        active_unit_keys = ["formal_check"]
        if submission.formal_check_result is None:
            set_work_status(db, task.id, "formal_check", "running")
            submission.status = "formal_check"
            submission.formal_check_result = evaluate_formal_completeness(
                anonymized_text
            )
            submission.formal_check_status = submission.formal_check_result["status"]
            db.add(submission)
            db.commit()
        set_work_status(db, task.id, "formal_check", "completed")
        if (
            submission.formal_check_status == "boundary"
            and not submission.formal_check_override_reason
        ):
            submission.status = "awaiting_formal_check_confirmation"
            submission.recommendation_state = "withheld"
            db.commit()
            return {"status": submission.status}

        active_stage = "precheck"
        active_unit_keys = ["precheck"]
        mark_task_failed_on_error = True
        if paper.precheck_result:
            precheck = PrecheckResult(**paper.precheck_result)
        else:
            set_work_status(db, task.id, "precheck", "running")
            submission.status = "prechecking"
            db.commit()
            processed = process_file(document.file_path)
            precheck_provider = _resolve_stage_provider(
                "precheck",
                auxiliary_models["precheck"],
                provider_map,
                _tracking_factory,
            )
            precheck = await run_precheck(
                precheck_provider, framework, processed, task.id, db
            )
            paper.precheck_status = precheck.status
            paper.precheck_result = precheck.model_dump()
            db.add(paper)
            db.commit()
        mark_task_failed_on_error = False
        set_work_status(db, task.id, "precheck", "completed")
        if precheck.status == "reject" and not submission.precheck_override_reason:
            submission.status = "awaiting_precheck_confirmation"
            submission.recommendation_state = "withheld"
            db.commit()
            return {"status": submission.status}

        active_stage = "journal_fit"
        active_unit_keys = ["journal_fit"]
        if submission.fit_result is None:
            set_work_status(db, task.id, "journal_fit", "running")
            submission.status = "journal_fit_check"
            db.commit()
            fit_provider = _resolve_stage_provider(
                "journal_fit",
                auxiliary_models["journal_fit"],
                provider_map,
                _tracking_factory,
            )
            fit = await evaluate_journal_fit(
                db,
                task_id=task.id,
                provider=fit_provider,
                policy=policy,
                anonymized_text=anonymized_text,
                journal_name=journal.name if journal else unit.name,
                unit_name=unit.name,
            )
            submission.fit_status = fit["status"]
            submission.fit_result = fit
            db.commit()
        set_work_status(db, task.id, "journal_fit", "completed")
        if (
            submission.fit_status in {"boundary", "reject"}
            and not submission.fit_override_reason
        ):
            submission.status = "awaiting_fit_confirmation"
            submission.recommendation_state = "withheld"
            db.commit()
            return {"status": submission.status}

        active_stage = "six_dimension"
        active_unit_keys = []
        if task.status == "completed":
            if not _has_complete_six_dimension_results(
                db, task, paper, framework, provider_names
            ):
                raise RuntimeError(
                    "六维已完成任务缺少完整终轮评分、可靠性或综合汇总产物，已中止并交人工核查"
                )
        else:
            submission.status = "evaluating"
            db.commit()
            await run_evaluation_pipeline(
                task.id,
                db,
                provider_factory=lambda _: providers,
                precheck_result=precheck,
                force_continue_after_precheck=bool(submission.precheck_override_reason),
            )

        active_stage = "position_r1"
        active_unit_keys = ["position_r1:model-1", "position_r1:model-2"]
        position = (
            db.query(PositionAssessment)
            .filter(
                PositionAssessment.submission_id == submission.id,
                PositionAssessment.status == "completed",
            )
            .order_by(PositionAssessment.version.desc())
            .first()
        )
        if position is None:
            position_providers = resolve_position_providers(
                providers,
                _tracking_factory,
            )
            for slot in (1, 2):
                set_work_status(
                    db,
                    task.id,
                    f"position_r1:model-{slot}",
                    "running",
                    commit=False,
                )
            db.commit()
            position = await run_position_assessment(
                db,
                submission_id=submission.id,
                task_id=task.id,
                providers=position_providers,
                title=submission.title or paper.title or "",
                journal_name=journal.name if journal else "",
                anonymized_text=anonymized_text,
            )
        for slot in (1, 2):
            set_work_status(
                db,
                task.id,
                f"position_r1:model-{slot}",
                "completed",
                commit=False,
            )
        position_r2_status = (
            "skipped"
            if (position.result_data or {}).get("round2_policy", {}).get("mode")
            == "skip"
            else "completed"
        )
        for slot in (1, 2):
            set_work_status(
                db,
                task.id,
                f"position_r2:model-{slot}",
                position_r2_status,
                commit=False,
            )
        db.commit()

        active_stage = "opinion_synthesis"
        active_unit_keys = ["opinion-synthesis"]
        bands, means = _final_bands(db, task, policy)
        final_scores = (
            db.query(DimensionScore)
            .filter(
                DimensionScore.task_id == task.id,
                DimensionScore.round_number == task.final_round,
            )
            .all()
        )
        final_reliability = (
            db.query(ReliabilityResult)
            .filter(
                ReliabilityResult.task_id == task.id,
                ReliabilityResult.round_number == task.final_round,
            )
            .all()
        )
        evaluation_context = {
            "six_dimension_bands": bands,
            "six_dimension_means": means,
            "four_model_summary": build_six_dimension_summary(
                final_scores,
                final_reliability,
                policy,
                provider_names,
            ),
            "ccb": paper.aggregate_result,
            "position_assessment": position.result_data,
        }
        has_synthesis = (
            db.query(EditorialOpinion)
            .filter(
                EditorialOpinion.submission_id == submission.id,
                EditorialOpinion.opinion_type == "ai_synthesis",
            )
            .first()
        )
        if has_synthesis is None:
            set_work_status(db, task.id, "opinion-synthesis", "running")
            submission.status = "generating_opinions"
            db.commit()
            synthesis_provider = _resolve_stage_provider(
                "opinion_synthesis",
                auxiliary_models["opinion_synthesis"],
                provider_map,
                _tracking_factory,
            )
            await generate_editorial_opinions(
                db,
                submission_id=submission.id,
                task_id=task.id,
                providers=[synthesis_provider],
                policy=policy,
                anonymized_text=anonymized_text,
                evaluation_context=evaluation_context,
            )
        set_work_status(db, task.id, "opinion-synthesis", "completed")

        position_review = bool(
            (position.result_data or {}).get("final", {}).get("review_required")
        )
        if position_review:
            task.manual_review_requested = True
            db.add(task)
        recommendation = build_recommendation(
            bands,
            policy,
            rollout_state=unit.rollout_state,
            requires_expert_review=task.manual_review_requested,
        )
        target_status = (
            "expert_review" if task.manual_review_requested else "awaiting_editor"
        )
        db.refresh(submission)
        if submission.status == "withdrawn":
            return {"status": "withdrawn"}
        submission.internal_candidate_decision = recommendation.candidate_decision
        submission.recommendation_state = recommendation.state
        db.add(submission)
        db.commit()

        active_stage = "report"
        active_unit_keys = ["report"]
        if submission.current_report_version == 0:
            set_work_status(db, task.id, "report", "running")
            generate_editorial_report(
                db,
                submission.id,
                submission_status_override=target_status,
            )
            set_work_status(db, task.id, "report", "completed")

        db.refresh(submission)
        if submission.status == "withdrawn":
            return {"status": "withdrawn"}
        submission.status = target_status
        _notify_responsible(db, submission, "editorial_review_ready")
        db.add(submission)
        db.commit()
        return {
            "status": submission.status,
            "recommendation_state": recommendation.state,
            "withheld_reasons": recommendation.withheld_reasons,
        }
    except Exception as exc:
        withdrawn = _record_stage_failure(
            db,
            task_id=task.id,
            submission_id=submission.id,
            unit_keys=active_unit_keys,
            stage=active_stage,
            exc=exc,
            mark_task_failed=mark_task_failed_on_error,
        )
        if withdrawn:
            return {"status": "withdrawn"}
        raise
    finally:
        # 在事件循环关闭前关闭本流水线创建的 provider 客户端（去重，
        # 因 synthesis/position 可能复用主 provider 实例）。
        _seen_provider_ids: set = set()
        for provider in _created_providers:
            if id(provider) in _seen_provider_ids:
                continue
            _seen_provider_ids.add(id(provider))
            await provider.aclose()
