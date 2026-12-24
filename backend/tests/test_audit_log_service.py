from app.services.audit_log_service import _safe_value


def test_safe_value_removes_credentials_and_message_bodies():
    value = _safe_value({
        "changed_fields": ["display_name", "email"],
        "smtp_password": "never-store-this",
        "access_token": "never-store-this-either",
        "comment_content": "private customer message",
        "after": {"enabled": True, "resolution_hours": 12},
    })

    assert value == {
        "changed_fields": ["display_name", "email"],
        "after": {"enabled": True, "resolution_hours": 12},
    }


def test_safe_value_truncates_long_strings_and_limits_list_size():
    value = _safe_value({
        "note": "x" * 700,
        "ids": list(range(50)),
    })

    assert len(value["note"]) == 500
    assert len(value["ids"]) == 30


def test_safe_value_handles_nested_payloads():
    value = _safe_value({"a": {"b": {"c": {"d": "deep"}}}})
    assert value["a"]["b"]["c"]["d"] == "[nested]"


def test_record_and_query_audit_event_with_sqlite():
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    from app.models.audit_log import AuditLog
    from app.services.audit_log_service import query_audit_logs, record_audit_event

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
    AuditLog.__table__.create(engine)

    with Session(engine) as db:
        created = record_audit_event(
            db,
            actor_username="invalid_user",
            action="auth.login_failed",
            resource_type="auth",
            description="登录验证失败",
            details={"password": "do-not-store", "reason": "invalid_credentials"},
        )
        assert created is not None

        items, total = query_audit_logs(
            db,
            page=1,
            page_size=20,
            action="auth.login_failed",
        )
        assert total == 1
        assert items[0].actor_username == "invalid_user"
        assert items[0].details == {"reason": "invalid_credentials"}
