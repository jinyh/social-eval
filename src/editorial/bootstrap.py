from __future__ import annotations

from sqlalchemy.orm import Session

from src.editorial.constants import INITIAL_EDITORIAL_UNITS
from src.core.time import utc_now
from src.editorial.policy import (
    build_policy_snapshot,
    load_editorial_policy,
    policy_snapshot_digest,
)
from src.models.editorial import EditorialPolicyVersion, EditorialUnit, Journal


class AmbiguousInitialJournalError(ValueError):
    """初始期刊按历史代码或完整名称无法唯一确定已有记录。"""


def ensure_initial_editorial_units(db: Session) -> list[EditorialUnit]:
    """幂等补齐初始编辑单元；新增单元保持 shadow，已有策略不回写。"""

    units: list[EditorialUnit] = []
    try:
        for item in INITIAL_EDITORIAL_UNITS:
            journal = (
                db.query(Journal).filter(Journal.code == item["journal_code"]).first()
            )
            if journal is None:
                aliases = item.get("journal_code_aliases", ())
                matches = (
                    db.query(Journal).filter(Journal.code.in_(aliases)).limit(2).all()
                    if aliases
                    else []
                )
                if len(matches) > 1:
                    raise AmbiguousInitialJournalError(
                        f"期刊“{item['journal_name']}”的历史代码对应多个已有期刊"
                    )
                journal = matches[0] if matches else None
            if journal is None:
                matches = (
                    db.query(Journal)
                    .filter(Journal.name == item["journal_name"])
                    .limit(2)
                    .all()
                )
                if len(matches) > 1:
                    raise AmbiguousInitialJournalError(
                        f"期刊名称“{item['journal_name']}”对应多个已有期刊"
                    )
                journal = matches[0] if matches else None
            if journal is None:
                journal = Journal(
                    code=item["journal_code"],
                    name=item["journal_name"],
                    is_active=True,
                )
                db.add(journal)
                db.flush()
            unit = (
                db.query(EditorialUnit)
                .filter(
                    EditorialUnit.journal_id == journal.id,
                    EditorialUnit.code == item["unit_code"],
                )
                .first()
            )
            if unit is None:
                policy = load_editorial_policy(item["policy_key"])
                unit = EditorialUnit(
                    journal_id=journal.id,
                    code=item["unit_code"],
                    name=item["unit_name"],
                    policy_key=policy.key,
                    policy_version=policy.version,
                    rollout_state="shadow",
                )
                db.add(unit)
                db.flush()
            if unit.rollout_state != "active" and unit.trial_policy_version_id is None:
                policy = load_editorial_policy(item["policy_key"])
                version = "1.1"
                profile = {
                    "accepted_scope": [str(policy.profile["fit_focus"])],
                    "excluded_scope": [],
                    "column_positioning": [],
                    "article_types": ["法学研究论文"],
                    "target_readers": ["法学研究者与法律实务工作者"],
                    "special_notes": "",
                    **policy.profile,
                }
                snapshot = build_policy_snapshot(
                    policy_key=policy.key,
                    version=version,
                    profile=profile,
                    model_set_version="six-dimension-v2-candidate",
                )
                policy_version = EditorialPolicyVersion(
                    unit_id=unit.id,
                    policy_key=policy.key,
                    version=version,
                    status="trial",
                    snapshot=snapshot,
                    content_sha256=policy_snapshot_digest(snapshot),
                    frozen_at=utc_now(),
                )
                db.add(policy_version)
                db.flush()
                unit.trial_policy_version_id = policy_version.id
                unit.policy_version = version
                db.add(unit)
            units.append(unit)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return units
