from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from src.core.exceptions import ProviderAuthError, ProviderCallError
from src.editorial.opinions import generate_editorial_opinions
from src.editorial.policy import load_editorial_policy
from src.evaluation.providers.base import BaseProvider
from src.evaluation.schemas import DimensionResult
from src.models.evaluation import AICallLog


class _SequenceOpinionProvider(BaseProvider):
    def __init__(self, responses: list[dict | Exception]) -> None:
        self.model_name = "mock-opinion"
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


def _valid_synthesis() -> dict:
    return {
        "synthesis": "本文选题具有较强法学意义，但在教义学体系衔接上仍需深化。",
        "consensus_points": ["问题意识清晰"],
        "disagreement_points": ["部分评审认为理论建构充分，另一部分认为仍有欠缺"],
        "priority_issues": ["核心概念界定需进一步明确"],
        "modification_suggestions": ["【必改】结合原文论断补强核心概念辨析。"],
    }


@pytest.mark.asyncio
async def test_opinions_retry_includes_missing_keys_and_marks_failed_audit(
    db_session: Session,
) -> None:
    provider = _SequenceOpinionProvider([{"synthesis": "仅有摘要"}, _valid_synthesis()])
    policy = load_editorial_policy("jiaoda-law-v1")

    opinions = await generate_editorial_opinions(
        db_session,
        submission_id="sub-op-1",
        task_id="task-op-1",
        providers=[provider],
        policy=policy,
        anonymized_text="",
        evaluation_context={"six_dimension_means": {"problem_originality": 80}},
    )

    assert len(opinions) == 1
    assert len(provider.prompts) == 2
    assert "consensus_points" in provider.prompts[1]
    assert "modification_suggestions" in provider.prompts[1]

    logs = (
        db_session.query(AICallLog)
        .filter_by(task_id="task-op-1", call_type="editorial_opinion_synthesis")
        .order_by(AICallLog.created_at)
        .all()
    )
    assert [log.status for log in logs] == ["failed", "success"]
    assert "contract_validation_error" in (logs[0].failure_detail or "")


@pytest.mark.asyncio
async def test_opinions_retries_once_with_short_format_on_length_truncation(
    db_session: Session,
) -> None:
    provider = _SequenceOpinionProvider(
        [
            ProviderCallError(
                "mock-opinion",
                "模型输出未正常结束：length",
                raw_response='{"synthesis": "truncated...',
                finish_reason="length",
            ),
            _valid_synthesis(),
        ]
    )
    policy = load_editorial_policy("jiaoda-law-v1")

    opinions = await generate_editorial_opinions(
        db_session,
        submission_id="sub-op-len",
        task_id="task-op-len",
        providers=[provider],
        policy=policy,
        anonymized_text="",
        evaluation_context={"six_dimension_means": {"problem_originality": 78}},
    )

    assert len(opinions) == 1
    assert len(provider.prompts) == 2
    assert "finish_reason=length" in provider.prompts[1]
    assert "600" in provider.prompts[1]


@pytest.mark.asyncio
async def test_opinions_raises_after_second_length_truncation_and_never_retries_401(
    db_session: Session,
) -> None:
    trunc = ProviderCallError(
        "mock-opinion",
        "模型输出未正常结束：length",
        finish_reason="length",
    )
    provider = _SequenceOpinionProvider([trunc, trunc])
    policy = load_editorial_policy("jiaoda-law-v1")
    with pytest.raises(ProviderCallError, match="length"):
        await generate_editorial_opinions(
            db_session,
            submission_id="sub-op-len-fail",
            task_id="task-op-len-fail",
            providers=[provider],
            policy=policy,
            anonymized_text="",
            evaluation_context={},
        )
    assert len(provider.prompts) == 2

    auth_provider = _SequenceOpinionProvider(
        [ProviderAuthError("mock-opinion", "401 invalid")]
    )
    with pytest.raises(ProviderAuthError):
        await generate_editorial_opinions(
            db_session,
            submission_id="sub-op-401",
            task_id="task-op-401",
            providers=[auth_provider],
            policy=policy,
            anonymized_text="",
            evaluation_context={},
        )
    assert len(auth_provider.prompts) == 1
