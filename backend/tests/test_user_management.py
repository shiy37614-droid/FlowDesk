from datetime import datetime
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient

import app.api.v1.users as users_api
import app.api.deps as deps
from app.api.deps import get_current_user
from app.db.session import get_db
from app.main import app
from app.models import User
from app.schemas.user import AdminUserCreate, AdminUserUpdate


def test_admin_user_create_normalizes_values_and_limits_roles():
    payload = AdminUserCreate(
        username=" Agent_One ",
        password="a-long-enough-password",
        display_name=" Agent One ",
        email=" AGENT@EXAMPLE.COM ",
        role_code="AGENT",
    )
    assert payload.username == "agent_one"
    assert payload.display_name == "Agent One"
    assert payload.email == "agent@example.com"
    assert payload.role_code == "AGENT"

    with pytest.raises(ValidationError):
        AdminUserCreate(
            username="admin2",
            password="a-long-enough-password",
            display_name="Admin",
            role_code="ADMIN",
        )


def test_admin_user_password_minimum_length():
    with pytest.raises(ValidationError):
        AdminUserCreate(
            username="agent2",
            password="short",
            display_name="Agent",
            role_code="AGENT",
        )


def test_admin_user_update_rejects_admin_role_escalation():
    with pytest.raises(ValidationError):
        AdminUserUpdate(role_code="ADMIN")


def test_admin_user_update_rejects_blank_display_name():
    with pytest.raises(ValidationError):
        AdminUserUpdate(display_name="   ")


def test_user_model_has_active_account_column():
    assert "is_active" in User.__table__.columns
    assert User.__table__.c.is_active.nullable is False


def test_user_management_routes_registered():
    paths = app.openapi()["paths"]
    assert "/api/v1/users/admin" in paths
    assert "/api/v1/users/admin/{user_id}" in paths
    assert "/api/v1/users/admin/{user_id}/status" in paths
    assert "/api/v1/users/admin/{user_id}/reset-password" in paths


def test_disabled_user_token_is_rejected(monkeypatch):
    monkeypatch.setattr(
        deps,
        "decode_access_token",
        lambda token: {"sub": "5"},
    )
    disabled_user = SimpleNamespace(
        id=5,
        is_active=False,
        role=SimpleNamespace(code="AGENT"),
    )

    class FakeDB:
        def get(self, model, user_id):
            assert model is User
            assert user_id == 5
            return disabled_user

    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials

    with pytest.raises(HTTPException) as exc:
        deps.get_current_user(
            HTTPAuthorizationCredentials(
                scheme="Bearer",
                credentials="test-token",
            ),
            FakeDB(),
        )
    assert exc.value.status_code == 401


def test_non_admin_cannot_list_managed_users(monkeypatch):
    old_overrides = app.dependency_overrides.copy()
    non_admin = SimpleNamespace(
        id=8,
        role=SimpleNamespace(code="AGENT"),
    )
    app.dependency_overrides[get_current_user] = lambda: non_admin
    app.dependency_overrides[get_db] = lambda: object()

    def should_not_run(*args, **kwargs):
        raise AssertionError("Admin list service must not run for non-admin")

    monkeypatch.setattr(users_api, "list_managed_users", should_not_run)
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/users/admin")
        assert response.status_code == 403
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old_overrides)


def test_disabled_user_cannot_authenticate(monkeypatch):
    from app.services import user_service

    disabled_user = SimpleNamespace(
        id=12,
        username="disabled_agent",
        password_hash="stored-hash",
        is_active=False,
    )

    class FakeDB:
        def scalar(self, statement):
            return disabled_user

    monkeypatch.setattr(user_service, "verify_password", lambda password, password_hash: True)
    assert user_service.authenticate_user(
        FakeDB(),
        username="disabled_agent",
        password="correct-password",
    ) is None


def test_agent_with_active_tickets_cannot_be_disabled():
    from app.services.user_service import (
        ManagedUserHasActiveTicketsError,
        set_managed_user_active,
    )

    agent = SimpleNamespace(
        id=21,
        is_active=True,
        role=SimpleNamespace(code="AGENT"),
    )

    class FakeDB:
        def scalar(self, statement):
            return agent if statement.column_descriptions[0]["entity"] is User else 2

        def rollback(self):
            pass

    with pytest.raises(ManagedUserHasActiveTicketsError):
        set_managed_user_active(
            FakeDB(),
            user_id=21,
            is_active=False,
            actor_id=1,
        )


def test_administrator_account_is_protected_from_management():
    from app.services.user_service import (
        ManagedUserProtectedError,
        set_managed_user_active,
    )

    admin = SimpleNamespace(
        id=1,
        is_active=True,
        role=SimpleNamespace(code="ADMIN"),
    )

    class FakeDB:
        def scalar(self, statement):
            return admin

        def rollback(self):
            pass

    with pytest.raises(ManagedUserProtectedError):
        set_managed_user_active(
            FakeDB(),
            user_id=1,
            is_active=False,
            actor_id=99,
        )
