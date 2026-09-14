"""任务状态机转换校验测试。

重点覆盖编辑预审 precheck 失败写入的 "failed" 状态可被管理员 retry
重新入队（failed -> processing），避免 retry 端点对 failed 任务 500。
"""

import pytest

from src.core.state_machine import (
    ALLOWED_TASK_TRANSITIONS,
    ensure_valid_task_transition,
)


@pytest.mark.parametrize(
    ("current", "new"),
    [
        ("failed", "processing"),
        ("failed", "closed"),
        ("recovering", "processing"),
        ("pending", "processing"),
        ("processing", "completed"),
        ("processing", "recovering"),
        ("completed", "reviewing"),
    ],
)
def test_allowed_transitions_do_not_raise(current: str, new: str) -> None:
    """合法转换（含 failed -> processing 的 retry 路径）不应抛错。"""
    ensure_valid_task_transition(current, new)


@pytest.mark.parametrize(
    ("current", "new"),
    [
        ("failed", "completed"),
        ("failed", "reviewing"),
        ("closed", "processing"),
        ("completed", "processing"),
        ("pending", "completed"),
    ],
)
def test_illegal_transitions_raise(current: str, new: str) -> None:
    """非法转换应抛 ValueError。"""
    with pytest.raises(ValueError, match="Illegal task status transition"):
        ensure_valid_task_transition(current, new)


def test_same_status_is_noop() -> None:
    """当前状态与目标状态相同时视为幂等，不抛错。"""
    ensure_valid_task_transition("processing", "processing")


def test_failed_is_registered_state() -> None:
    """ "failed" 必须是已登记状态，且允许回到 processing 供 retry 使用。"""
    assert "failed" in ALLOWED_TASK_TRANSITIONS
    assert "processing" in ALLOWED_TASK_TRANSITIONS["failed"]
