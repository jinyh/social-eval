import pytest
from sqlalchemy.orm import Session

from src.core.exceptions import ProviderAuthError
from src.editorial.fit import (
    _format_fit_profile,
    _validate_fit_payload,
    evaluate_journal_fit,
)
from src.editorial.policy import load_editorial_policy
from src.evaluation.providers.base import BaseProvider
from src.evaluation.schemas import DimensionResult
from src.models.evaluation import AICallLog


class _SequenceFitProvider(BaseProvider):
    def __init__(self, responses: list[dict | Exception]) -> None:
        self.model_name = "mock-fit"
        self._responses = list(responses)
        self.prompts: list[str] = []

    async def generate_json_response(self, prompt: str) -> dict:
        self.prompts.append(prompt)
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    async def evaluate_dimension(self, prompt: str) -> DimensionResult:
        raise NotImplementedError


def test_fit_profile_includes_versioned_journal_scope() -> None:
    prompt = _format_fit_profile(
        {
            "accepted_scope": ["法学理论", "制度研究"],
            "excluded_scope": ["泛社会评论"],
            "column_positioning": ["专题论文"],
            "article_types": ["研究论文"],
            "target_readers": ["法学研究者"],
            "special_notes": "比较法须回应中国问题",
        }
    )

    assert "收稿范围：法学理论；制度研究" in prompt
    assert "明确排除范围：泛社会评论" in prompt
    assert "目标读者：法学研究者" in prompt
    assert "比较法须回应中国问题" in prompt


def test_fit_payload_normalizes_structured_reasons_and_evidence() -> None:
    result = _validate_fit_payload(
        {
            "status": "pass",
            "reasons": [{"reason": "符合期刊关注范围"}],
            "evidence_quotes": [{"quote": "稿件中的相关原文"}],
            "requires_editor_confirmation": False,
        }
    )

    assert result["reasons"] == ["符合期刊关注范围"]
    assert result["evidence_quotes"] == ["稿件中的相关原文"]


def test_fit_payload_normalizes_single_string_reasons_only() -> None:
    result = _validate_fit_payload(
        {
            "status": "pass",
            "reasons": "本稿聚焦部门法解释与制度变革，与本刊收稿范围高度契合。",
            "evidence_quotes": ["原文引文片段"],
            "requires_editor_confirmation": False,
        }
    )
    assert result["reasons"] == [
        "本稿聚焦部门法解释与制度变革，与本刊收稿范围高度契合。"
    ]
    assert result["evidence_quotes"] == ["原文引文片段"]

    with pytest.raises(ValueError, match="证据必须是原文引文列表"):
        _validate_fit_payload(
            {
                "status": "pass",
                "reasons": ["理由"],
                "evidence_quotes": "单段字符串不应被当作引文列表",
                "requires_editor_confirmation": False,
            }
        )


def test_fit_payload_rejects_unrecognized_structured_items() -> None:
    with pytest.raises(ValueError, match="理由必须是文字列表"):
        _validate_fit_payload(
            {
                "status": "pass",
                "reasons": [{"unknown": "无法识别"}],
                "evidence_quotes": [],
                "requires_editor_confirmation": False,
            }
        )


@pytest.mark.asyncio
async def test_evaluate_journal_fit_retries_with_error_and_logs_failed_contract(
    db_session: Session,
) -> None:
    provider = _SequenceFitProvider(
        [
            {
                "status": "pass",
                "reasons": ["符合法学研究范围"],
                "evidence_quotes": "非列表引文",
                "requires_editor_confirmation": False,
            },
            {
                "status": "pass",
                "reasons": ["符合法学研究范围"],
                "evidence_quotes": ["原文引文一"],
                "requires_editor_confirmation": False,
            },
        ]
    )
    policy = load_editorial_policy("jiaoda-law-v1")
    result = await evaluate_journal_fit(
        db_session,
        task_id="task-fit-retry",
        provider=provider,
        policy=policy,
        anonymized_text="法学论文匿名正文。",
        journal_name="交大法学",
        unit_name="交大法学编辑部",
    )

    assert result["status"] == "pass"
    assert len(provider.prompts) == 2
    assert "原文引文列表" in provider.prompts[1]

    logs = (
        db_session.query(AICallLog)
        .filter_by(task_id="task-fit-retry", call_type="journal_fit")
        .order_by(AICallLog.created_at)
        .all()
    )
    assert [log.status for log in logs] == ["failed", "success"]
    assert "contract_validation_error" in (logs[0].failure_detail or "")


@pytest.mark.asyncio
async def test_evaluate_journal_fit_does_not_retry_auth_error(
    db_session: Session,
) -> None:
    provider = _SequenceFitProvider([ProviderAuthError("mock-fit", "401 invalid key")])
    policy = load_editorial_policy("jiaoda-law-v1")
    with pytest.raises(ProviderAuthError):
        await evaluate_journal_fit(
            db_session,
            task_id="task-fit-401",
            provider=provider,
            policy=policy,
            anonymized_text="正文",
            journal_name="交大法学",
            unit_name="交大法学编辑部",
        )
    assert len(provider.prompts) == 1
