from copy import deepcopy

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from src.editorial.constants import INITIAL_EDITORIAL_UNITS
from src.editorial.policy import load_editorial_policy, policy_from_version
from src.models.editorial import EditorialPolicyVersion, EditorialUnit, Journal
from tests.test_api.conftest import create_user


def test_bootstrap_profiles_are_complete_and_frozen(
    client: TestClient, db_session: Session
) -> None:
    admin = create_user(db_session, email="profiles@example.com", role="admin")
    assert (
        client.post(
            "/api/auth/login",
            json={"email": admin.email, "password": "secret123"},
        ).status_code
        == 200
    )
    response = client.post("/api/admin/editorial/bootstrap")
    assert response.status_code == 200
    items = response.json()["items"]
    assert {item["journal_name"] for item in items} == {
        "交大法学",
        "学术月刊",
        "东方法学",
        "法学",
        "上海政法学院学报（法治论丛）",
        "政治与法律",
    }
    originals = {}
    for item in items:
        assert item["rollout_state"] == "shadow"
        row = db_session.get(EditorialPolicyVersion, item["trial_policy_version_id"])
        assert row.status == "trial"
        profile = policy_from_version(row).profile
        assert profile == load_editorial_policy(item["policy_key"]).profile
        assert profile["accepted_scope"]
        assert profile["target_readers"]
        originals[row.id] = deepcopy(row.snapshot)

    # 已启用单元与试运行单元均不得被再次初始化覆盖。
    unit = db_session.get(EditorialUnit, items[0]["id"])
    row = db_session.get(EditorialPolicyVersion, unit.trial_policy_version_id)
    row.status = "active"
    unit.rollout_state = "active"
    unit.active_policy_version_id = row.id
    unit.trial_policy_version_id = None
    db_session.commit()
    repeated = client.post("/api/admin/editorial/bootstrap")
    assert repeated.status_code == 200
    db_session.expire_all()
    assert db_session.query(Journal).count() == 6
    assert db_session.query(EditorialUnit).count() == 6
    assert db_session.query(EditorialPolicyVersion).count() == 6
    assert unit.rollout_state == "active"
    assert unit.trial_policy_version_id is None
    for row in db_session.query(EditorialPolicyVersion).all():
        assert row.snapshot == originals[row.id]
        policy_from_version(row)


def test_manual_unit_creation_preserves_configured_profile(
    client: TestClient, db_session: Session
) -> None:
    admin = create_user(db_session, email="profile-create@example.com", role="admin")
    client.post(
        "/api/auth/login",
        json={"email": admin.email, "password": "secret123"},
    )
    journal = client.post(
        "/api/admin/editorial/journals",
        json={"code": "manual-law", "name": "法学"},
    )
    assert journal.status_code == 201
    response = client.post(
        "/api/admin/editorial/units",
        json={
            "journal_id": journal.json()["id"],
            "code": "default",
            "name": "法学编辑部",
            "policy_key": "faxue-v1",
        },
    )
    assert response.status_code == 201
    row = db_session.get(
        EditorialPolicyVersion, response.json()["trial_policy_version_id"]
    )
    assert policy_from_version(row).profile == load_editorial_policy("faxue-v1").profile


@pytest.mark.parametrize(
    ("legacy_code", "journal_name"),
    [
        ("law-science", "法学"),
        ("law-science", "法学（更名后）"),
        ("manual-law", "法学"),
    ],
)
def test_bootstrap_reuses_existing_journal(
    client: TestClient, db_session: Session, legacy_code: str, journal_name: str
) -> None:
    journal = Journal(code=legacy_code, name=journal_name)
    db_session.add(journal)
    db_session.commit()
    legacy_id = journal.id
    admin = create_user(db_session, email="legacy-journal@example.com", role="admin")
    assert (
        client.post(
            "/api/auth/login",
            json={"email": admin.email, "password": "secret123"},
        ).status_code
        == 200
    )

    first = client.post("/api/admin/editorial/bootstrap")
    assert first.status_code == 200
    law_unit = next(
        item for item in first.json()["items"] if item["journal_id"] == legacy_id
    )
    assert law_unit["journal_id"] == legacy_id
    assert law_unit["journal_name"] == journal_name
    assert db_session.query(Journal).count() == 6
    assert db_session.query(Journal).filter(Journal.code == "faxue").count() == 0

    repeated = client.post("/api/admin/editorial/bootstrap")
    assert repeated.status_code == 200
    repeated_law_unit = next(
        item for item in repeated.json()["items"] if item["journal_id"] == legacy_id
    )
    assert repeated_law_unit["id"] == law_unit["id"]
    assert db_session.query(Journal).count() == 6
    assert db_session.query(EditorialUnit).count() == 6
    assert db_session.query(EditorialPolicyVersion).count() == 6
    assert db_session.get(Journal, legacy_id).code == legacy_code


def test_bootstrap_prefers_code_to_duplicate_name(
    client: TestClient, db_session: Session
) -> None:
    expected = Journal(code="faxue", name="法学")
    other = Journal(code="law-science", name="法学")
    db_session.add_all([expected, other])
    db_session.commit()
    expected_id = expected.id
    admin = create_user(db_session, email="code-priority@example.com", role="admin")
    assert (
        client.post(
            "/api/auth/login",
            json={"email": admin.email, "password": "secret123"},
        ).status_code
        == 200
    )

    response = client.post("/api/admin/editorial/bootstrap")
    assert response.status_code == 200
    law_unit = next(
        item for item in response.json()["items"] if item["journal_name"] == "法学"
    )
    assert law_unit["journal_id"] == expected_id
    assert db_session.query(Journal).count() == 7


def test_bootstrap_prefers_legacy_code_to_duplicate_name(
    client: TestClient, db_session: Session
) -> None:
    expected = Journal(code="law-science", name="法学（更名后）")
    other = Journal(code="manual-law", name="法学")
    db_session.add_all([expected, other])
    db_session.commit()
    expected_id = expected.id
    admin = create_user(db_session, email="alias-priority@example.com", role="admin")
    assert (
        client.post(
            "/api/auth/login",
            json={"email": admin.email, "password": "secret123"},
        ).status_code
        == 200
    )

    response = client.post("/api/admin/editorial/bootstrap")
    assert response.status_code == 200
    law_unit = next(
        item for item in response.json()["items"] if item["policy_key"] == "faxue-v1"
    )
    assert law_unit["journal_id"] == expected_id
    assert db_session.query(Journal).count() == 7


def test_bootstrap_ambiguous_name_returns_409_and_rolls_back(
    client: TestClient, db_session: Session
) -> None:
    db_session.add_all(
        [
            Journal(code="manual-law", name="法学"),
            Journal(code="another-law", name="法学"),
        ]
    )
    db_session.commit()
    admin = create_user(db_session, email="ambiguous-journal@example.com", role="admin")
    assert (
        client.post(
            "/api/auth/login",
            json={"email": admin.email, "password": "secret123"},
        ).status_code
        == 200
    )

    response = client.post("/api/admin/editorial/bootstrap")
    assert response.status_code == 409
    assert "法学" in response.json()["detail"]
    db_session.expire_all()
    assert db_session.query(Journal).count() == 2
    assert db_session.query(EditorialUnit).count() == 0
    assert db_session.query(EditorialPolicyVersion).count() == 0


def test_bootstrap_ambiguous_legacy_codes_roll_back(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    law_item = {
        **INITIAL_EDITORIAL_UNITS[3],
        "journal_code_aliases": ("law-science", "other-law-science"),
    }
    monkeypatch.setattr(
        "src.editorial.bootstrap.INITIAL_EDITORIAL_UNITS",
        (*INITIAL_EDITORIAL_UNITS[:3], law_item, *INITIAL_EDITORIAL_UNITS[4:]),
    )
    db_session.add_all(
        [
            Journal(code="law-science", name="法学（旧刊名一）"),
            Journal(code="other-law-science", name="法学（旧刊名二）"),
        ]
    )
    db_session.commit()
    admin = create_user(db_session, email="ambiguous-alias@example.com", role="admin")
    assert (
        client.post(
            "/api/auth/login",
            json={"email": admin.email, "password": "secret123"},
        ).status_code
        == 200
    )

    response = client.post("/api/admin/editorial/bootstrap")
    assert response.status_code == 409
    db_session.expire_all()
    assert db_session.query(Journal).count() == 2
    assert db_session.query(EditorialUnit).count() == 0
    assert db_session.query(EditorialPolicyVersion).count() == 0
