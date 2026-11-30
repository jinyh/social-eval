from copy import deepcopy

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from src.models.audit import AuditLog
from src.models.editorial import (
    EditorialPolicyVersion,
    EditorialUnit,
    EditorialUnitMembership,
    Journal,
)
from tests.test_api.conftest import create_user


@pytest.fixture
def admin_unit(client: TestClient, db_session: Session) -> tuple[str, str, str]:
    admin = create_user(db_session, email="names-admin@example.com", role="admin")
    response = client.post(
        "/api/auth/login",
        json={"email": admin.email, "password": "secret123"},
    )
    assert response.status_code == 200
    response = client.post("/api/admin/editorial/bootstrap")
    assert response.status_code == 200
    unit = response.json()["items"][0]
    return admin.id, unit["journal_id"], unit["id"]


def test_rename_journal_preserves_unit_and_snapshot(
    client: TestClient,
    db_session: Session,
    admin_unit: tuple[str, str, str],
) -> None:
    admin_id, journal_id, unit_id = admin_unit
    journal = db_session.get(Journal, journal_id)
    unit = db_session.get(EditorialUnit, unit_id)
    version = db_session.get(EditorialPolicyVersion, unit.trial_policy_version_id)
    original_name = journal.name
    original_code = journal.code
    original_active = journal.is_active
    original_unit = (
        unit.journal_id,
        unit.code,
        unit.name,
        unit.policy_key,
        unit.policy_version,
        unit.rollout_state,
        unit.trial_policy_version_id,
        unit.active_policy_version_id,
    )
    original_snapshot = deepcopy(version.snapshot)
    original_digest = version.content_sha256

    response = client.patch(
        f"/api/admin/editorial/journals/{journal_id}",
        json={"name": "  新期刊名称  "},
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": journal_id,
        "code": original_code,
        "name": "新期刊名称",
    }
    db_session.refresh(journal)
    db_session.refresh(unit)
    db_session.refresh(version)
    assert journal.name == "新期刊名称"
    assert journal.is_active == original_active
    assert (
        unit.journal_id,
        unit.code,
        unit.name,
        unit.policy_key,
        unit.policy_version,
        unit.rollout_state,
        unit.trial_policy_version_id,
        unit.active_policy_version_id,
    ) == original_unit
    assert version.snapshot == original_snapshot
    assert version.content_sha256 == original_digest
    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "update_journal_name")
        .one()
    )
    assert (audit.actor_id, audit.object_type, audit.object_id) == (
        admin_id,
        "journal",
        journal_id,
    )
    assert audit.details == {
        "old_name": original_name,
        "new_name": "新期刊名称",
    }


def test_rename_unit_preserves_membership_and_policy(
    client: TestClient,
    db_session: Session,
    admin_unit: tuple[str, str, str],
) -> None:
    admin_id, journal_id, unit_id = admin_unit
    editor = create_user(db_session, email="names-editor@example.com", role="editor")
    member = EditorialUnitMembership(
        unit_id=unit_id, user_id=editor.id, membership_role="unit_admin"
    )
    db_session.add(member)
    db_session.commit()
    unit = db_session.get(EditorialUnit, unit_id)
    version = db_session.get(EditorialPolicyVersion, unit.trial_policy_version_id)
    original_name = unit.name
    original_fields = (
        unit.journal_id,
        unit.code,
        unit.policy_key,
        unit.policy_version,
        unit.rollout_state,
        unit.is_active,
        unit.trial_policy_version_id,
        unit.active_policy_version_id,
    )
    original_snapshot = deepcopy(version.snapshot)
    original_digest = version.content_sha256

    response = client.patch(
        f"/api/admin/editorial/units/{unit_id}",
        json={"name": "  新编辑单元  "},
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": unit_id,
        "journal_id": journal_id,
        "journal_name": db_session.get(Journal, journal_id).name,
        "code": unit.code,
        "name": "新编辑单元",
        "policy_key": unit.policy_key,
        "policy_version": unit.policy_version,
        "rollout_state": unit.rollout_state,
        "trial_policy_version_id": unit.trial_policy_version_id,
        "active_policy_version_id": unit.active_policy_version_id,
    }
    db_session.refresh(unit)
    db_session.refresh(version)
    db_session.refresh(member)
    assert (
        unit.journal_id,
        unit.code,
        unit.policy_key,
        unit.policy_version,
        unit.rollout_state,
        unit.is_active,
        unit.trial_policy_version_id,
        unit.active_policy_version_id,
    ) == original_fields
    assert member.is_active
    assert (member.unit_id, member.user_id, member.membership_role) == (
        unit_id,
        editor.id,
        "unit_admin",
    )
    assert version.snapshot == original_snapshot
    assert version.content_sha256 == original_digest
    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "update_editorial_unit_name")
        .one()
    )
    assert (audit.actor_id, audit.object_type, audit.object_id) == (
        admin_id,
        "editorial_unit",
        unit_id,
    )
    assert audit.details == {
        "old_name": original_name,
        "new_name": "新编辑单元",
    }


@pytest.mark.parametrize("resource", ["journals", "units"])
@pytest.mark.parametrize(
    "payload",
    [
        {"name": ""},
        {"name": "  "},
        {"name": "a" * 256},
        {"name": "valid", "code": "changed"},
        {"name": "valid", "policy_key": "changed"},
    ],
)
def test_rename_rejects_invalid_payload_without_changes(
    client: TestClient,
    db_session: Session,
    admin_unit: tuple[str, str, str],
    resource: str,
    payload: dict,
) -> None:
    _, journal_id, unit_id = admin_unit
    model = Journal if resource == "journals" else EditorialUnit
    row_id = journal_id if resource == "journals" else unit_id
    original_name = db_session.get(model, row_id).name
    response = client.patch(f"/api/admin/editorial/{resource}/{row_id}", json=payload)
    assert response.status_code == 422
    assert db_session.get(model, row_id).name == original_name
    assert (
        db_session.query(AuditLog)
        .filter(
            AuditLog.action.in_(["update_journal_name", "update_editorial_unit_name"])
        )
        .count()
        == 0
    )


@pytest.mark.parametrize("resource", ["journals", "units"])
def test_rename_requires_admin_and_existing_id(
    client: TestClient,
    db_session: Session,
    admin_unit: tuple[str, str, str],
    resource: str,
) -> None:
    _, journal_id, unit_id = admin_unit
    row_id = journal_id if resource == "journals" else unit_id
    assert (
        client.patch(
            f"/api/admin/editorial/{resource}/missing", json={"name": "new"}
        ).status_code
        == 404
    )
    editor = create_user(
        db_session, email=f"names-{resource}@example.com", role="editor"
    )
    client.cookies.clear()
    assert (
        client.post(
            "/api/auth/login",
            json={"email": editor.email, "password": "secret123"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/admin/editorial/{resource}/{row_id}", json={"name": "new"}
        ).status_code
        == 403
    )
    assert (
        db_session.query(AuditLog)
        .filter(
            AuditLog.action.in_(["update_journal_name", "update_editorial_unit_name"])
        )
        .count()
        == 0
    )
