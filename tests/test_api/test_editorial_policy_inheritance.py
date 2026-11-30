import json
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from src.editorial.policy import (
    policy_from_version,
    policy_snapshot_digest,
    resolve_submission_policy,
)
from src.knowledge.registry import load_model_set
from src.models.editorial import (
    EditorialPolicyVersion,
    EditorialSubmission,
    EditorialUnit,
)
from tests.test_api.conftest import create_user


@pytest.fixture
def base_policy(client: TestClient, db_session: Session) -> EditorialPolicyVersion:
    """建立含部署定制字段的合成基础快照。"""
    admin = create_user(db_session, email="inheritance@example.com", role="admin")
    assert (
        client.post(
            "/api/auth/login", json={"email": admin.email, "password": "secret123"}
        ).status_code
        == 200
    )
    response = client.post("/api/admin/editorial/bootstrap")
    assert response.status_code == 200
    row = db_session.get(
        EditorialPolicyVersion, response.json()["items"][0]["trial_policy_version_id"]
    )
    snapshot = deepcopy(row.snapshot)
    snapshot["opinion"]["synthesis_prompt_template"] = "部署定制的合成测试提示词"
    snapshot["opinion"]["synthesis_model"] = "glm-5.2"
    snapshot["provider_names"] = list(reversed(snapshot["provider_names"]))
    snapshot["journal_fit"]["prompt_template"] = "部署定制适配提示词"
    snapshot["band_fallback"]["good"]["min_score"] = 61
    row.snapshot = snapshot
    row.content_sha256 = policy_snapshot_digest(snapshot)
    db_session.commit()
    return row


def _payload(row: EditorialPolicyVersion) -> dict:
    profile = deepcopy(policy_from_version(row).profile)
    profile["fit_focus"] = "修订后的合成测试期刊适配范围"
    return {
        "version": "1.2",
        "based_on_id": row.id,
        "model_set_version": row.snapshot["model_set_version"],
        "profile": profile,
    }


@pytest.mark.parametrize("serialized", [False, True])
@pytest.mark.parametrize("switch_models", [False, True])
def test_derived_policy_preserves_snapshot_except_requested_changes(
    client: TestClient,
    db_session: Session,
    base_policy: EditorialPolicyVersion,
    monkeypatch: pytest.MonkeyPatch,
    serialized: bool,
    switch_models: bool,
) -> None:
    original = deepcopy(base_policy.snapshot)
    original_digest = base_policy.content_sha256
    payload = _payload(base_policy)
    expected = deepcopy(original)
    expected["version"] = payload["version"]
    expected["profile"] = payload["profile"]
    if switch_models:
        payload["model_set_version"] = "six-dimension-v1"
        models = load_model_set(payload["model_set_version"])
        expected.update(
            provider_names=models["provider_names"],
            model_set_version=models["name"],
            review_protocol_version=models["review_protocol"],
        )
    if serialized:
        base_policy.snapshot = json.dumps(original, ensure_ascii=False)
        db_session.commit()

    def unexpected_reload(*args: object, **kwargs: object) -> dict:
        raise AssertionError("派生快照不应重新从配置组装")

    monkeypatch.setattr(
        "src.api.routers.editorial_admin.build_policy_snapshot", unexpected_reload
    )
    if not switch_models:
        monkeypatch.setattr(
            "src.api.routers.editorial_admin.load_model_set", unexpected_reload
        )
    response = client.post(
        f"/api/admin/editorial/units/{base_policy.unit_id}/policy-versions",
        json=payload,
    )
    assert response.status_code == 201
    draft_id = response.json()["id"]
    draft = db_session.get(EditorialPolicyVersion, draft_id)
    assert draft.snapshot == expected
    assert draft.based_on_id == base_policy.id
    policy_from_version(draft)

    payload["profile"]["special_notes"] = "仅修改适配说明"
    expected["profile"]["special_notes"] = "仅修改适配说明"
    assert (
        client.put(
            f"/api/admin/editorial/policy-versions/{draft_id}", json=payload
        ).status_code
        == 200
    )
    db_session.refresh(draft)
    assert draft.snapshot == expected
    policy_from_version(draft)
    db_session.refresh(base_policy)
    assert base_policy.content_sha256 == original_digest
    actual = base_policy.snapshot
    assert (json.loads(actual) if isinstance(actual, str) else actual) == original


@pytest.mark.parametrize(
    ("failure", "status"),
    [("digest", 409), ("missing", 404), ("other_unit", 400), ("model", 400)],
)
def test_invalid_inheritance_does_not_create_a_version(
    client: TestClient,
    db_session: Session,
    base_policy: EditorialPolicyVersion,
    failure: str,
    status: int,
) -> None:
    payload = _payload(base_policy)
    if failure == "digest":
        base_policy.content_sha256 = "0" * 64
        db_session.commit()
    elif failure == "missing":
        payload["based_on_id"] = "nonexistent-policy"
    elif failure == "other_unit":
        payload["based_on_id"] = (
            db_session.query(EditorialPolicyVersion)
            .filter(EditorialPolicyVersion.unit_id != base_policy.unit_id)
            .first()
            .id
        )
    else:
        payload["model_set_version"] = "nonexistent-model-set"
    before = db_session.query(EditorialPolicyVersion).count()
    response = client.post(
        f"/api/admin/editorial/units/{base_policy.unit_id}/policy-versions",
        json=payload,
    )
    assert response.status_code == status
    assert db_session.query(EditorialPolicyVersion).count() == before


@pytest.mark.parametrize("active", [False, True])
def test_trial_update_preserves_historical_submission_and_active_binding(
    client: TestClient,
    db_session: Session,
    base_policy: EditorialPolicyVersion,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    active: bool,
) -> None:
    monkeypatch.setattr("src.core.storage.UPLOAD_ROOT", tmp_path / "uploads")

    async def runner(_: str, __: Session) -> None:
        return None

    client.app.state.editorial_pipeline_runner = runner
    unit = db_session.get(EditorialUnit, base_policy.unit_id)
    if active:
        base_policy.status = "active"
        unit.rollout_state = "active"
        unit.active_policy_version_id = base_policy.id
        unit.trial_policy_version_id = None
        db_session.commit()

    def upload() -> EditorialSubmission:
        response = client.post(
            "/api/editorial/submissions",
            data={"unit_id": unit.id},
            files={
                "file": ("synthetic.txt", ("合成测试正文" * 80).encode(), "text/plain")
            },
        )
        assert response.status_code == 202
        return db_session.get(EditorialSubmission, response.json()["submission_id"])

    historical = upload()
    payload = _payload(base_policy)
    response = client.post(
        f"/api/admin/editorial/units/{unit.id}/policy-versions", json=payload
    )
    assert response.status_code == 201
    draft_id = response.json()["id"]
    assert (
        client.post(
            f"/api/admin/editorial/policy-versions/{draft_id}/trial"
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/api/admin/editorial/policy-versions/{draft_id}", json=payload
        ).status_code
        == 409
    )
    current = upload()
    db_session.refresh(historical)
    db_session.refresh(unit)
    assert historical.policy_version_id == base_policy.id
    assert (
        resolve_submission_policy(db_session, historical).profile
        == base_policy.snapshot["profile"]
    )
    assert current.policy_version_id == (base_policy.id if active else draft_id)
    assert unit.rollout_state == ("active" if active else "shadow")
    assert unit.active_policy_version_id == (base_policy.id if active else None)
