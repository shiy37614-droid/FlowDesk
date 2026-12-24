"""Local deployment contract tests (no external MySQL or SMTP/AI calls)."""
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings, load_settings
from app.core.deployment import dist_available
from app.db.session import get_db
from app.main import create_app
from scripts import production as deploy

DUMMY_JWT = "only-for-test-Uu4kLnY19S97Dk0fJvPLvKqA6Z8x0wZyQe5C6k1y"
DUMMY_PASSWORD = "test-password-not-real"


def production_settings(tmp_path, **change):
    values = dict(flowdesk_environment="production", mysql_user="deployapp",
                  mysql_database="deploytest", mysql_password=DUMMY_PASSWORD,
                  jwt_secret_key=DUMMY_JWT, attachment_storage_dir=tmp_path / "data",
                  frontend_base_url="http://127.0.0.1:8080", smtp_enabled=False, ai_enabled=False)
    values.update(change)
    return Settings(_env_file=None, **values)


@pytest.mark.parametrize("change", [
    {"mysql_user": "root"},
    {"mysql_database": "mysql"},
    {"mysql_database": "flowdeskrestoretest2"},
    {"mysql_database": "flowdesk_test"},
    {"mysql_password": "replace_with_a_strong_password"},
    {"jwt_secret_key": "A" * 64},
    {"jwt_access_token_expire_minutes": 90},
    {"frontend_base_url": "http://192.168.0.20:8000"},
    {"frontend_base_url": "https://user:password@example.org"},
    {"frontend_base_url": "https://example.org/api"},
    {"frontend_base_url": "https://*.example.org"},
    {"attachment_storage_dir": Path("storage")},
    {"attachment_storage_dir": deploy.BACKEND_DIR / "storage"},
    {"smtp_enabled": True},
    {"smtp_enabled": True, "smtp_host": "smtp.example.org", "smtp_username": "u",
     "smtp_password": "dummy", "smtp_from_email": "u@example.org", "smtp_use_tls": False},
    {"ai_enabled": True, "ai_api_key": "replace_with_key"},
    {"ai_enabled": True, "ai_api_key": "dummy", "ai_api_base_url": "http://example.org"},
])
def test_bad_production_configuration_rejected(tmp_path, change):
    with pytest.raises(ValidationError) as info:
        production_settings(tmp_path, **change)
    assert DUMMY_PASSWORD not in str(info.value)
    assert DUMMY_JWT not in str(info.value)


def test_explicit_settings_never_inherit_stale_variables(tmp_path, monkeypatch):
    path = tmp_path / ".env.production"
    path.write_text("FLOWDESK_ENVIRONMENT=production\n", encoding="utf-8")
    monkeypatch.setenv("FLOWDESK_ENV_FILE", str(path))
    monkeypatch.setenv("MYSQL_DATABASE", "stale")
    with pytest.raises(RuntimeError, match="MYSQL_DATABASE"):
        load_settings()
    monkeypatch.setenv("FLOWDESK_ENV_FILE", str(path / "missing"))
    with pytest.raises(RuntimeError, match="does not exist"):
        load_settings()


@pytest.fixture
def assets(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>FlowDesk build</html>")
    (dist / "assets" / "main.js").write_text("console.log('build')")
    (dist / "favicon.ico").write_bytes(b"ico")
    storage = tmp_path / "data"
    storage.mkdir()
    return dist, storage


@pytest.fixture
def prod_app(tmp_path, assets):
    dist, storage = assets
    return create_app(production_settings(tmp_path), dist=dist, storage_dir=storage)


@pytest.fixture
def client(prod_app):
    return TestClient(prod_app, base_url="http://127.0.0.1:8080")


@pytest.mark.parametrize("path", ["/", "/login", "/register", "/tickets/123", "/settings/email",
                                  "/assets/main.js", "/favicon.ico"])
def test_production_serves_only_built_artifacts(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    if not path.startswith("/assets") and path != "/favicon.ico":
        assert "FlowDesk build" in response.text
        assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", ["/api/does-not-exist", "/api/v1/missing", "/assets/missing.js",
                                  "/.env", "/docs", "/openapi.json", "/redoc",
                                  "/storage/attachments/private", "/tickets/not-an-id"])
def test_no_spa_fallback_for_unknown_or_private_routes(client, path):
    result = client.get(path)
    assert result.status_code == 404
    assert "FlowDesk build" not in result.text


def test_host_and_cors_are_restricted(client):
    assert client.get("/health", headers={"Host": "evil.test"}).status_code == 400
    response = client.options("/api/v1/auth/login",
                              headers={"Origin": "https://evil.test",
                                       "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in response.headers


def test_validation_response_does_not_echo_password(client, prod_app):
    prod_app.dependency_overrides[get_db] = lambda: None
    secret = "p" * 150
    result = client.post("/api/v1/auth/login", json={"username": "", "password": secret})
    assert result.status_code == 422
    assert secret not in result.text
    assert "input" not in result.json()["detail"][0]
    assert result.headers["cache-control"] == "no-store"


def test_unexpected_failure_is_sanitized(client, prod_app, caplog):
    def broken_db():
        raise RuntimeError("PRIVATE-PASSWORD")
    prod_app.dependency_overrides[get_db] = broken_db
    result = client.get("/health/db")
    assert result.status_code == 500
    assert "PRIVATE-PASSWORD" not in result.text
    assert "PRIVATE-PASSWORD" not in caplog.text


def test_readiness_and_db_details(client, prod_app, assets):
    class OK:
        def execute(self, statement):
            assert str(statement) == "SELECT 1"
            return SimpleNamespace(scalar_one=lambda: 1)
    prod_app.dependency_overrides[get_db] = lambda: OK()
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/health/db").json() == {"status": "ok"}
    assert client.get("/health/ready").json() == {"status": "ready"}
    _, storage = assets
    storage.rmdir()
    assert client.get("/health/ready").status_code == 503
    class Broken:
        def execute(self, statement):
            raise SQLAlchemyError("private")
    prod_app.dependency_overrides[get_db] = lambda: Broken()
    assert client.get("/health/db").status_code == 503
    assert client.get("/health/ready").status_code == 503
    assert client.get("/health").status_code == 200


def test_missing_dist_fails_startup(tmp_path):
    with pytest.raises(RuntimeError, match="frontend missing"):
        create_app(production_settings(tmp_path), dist=tmp_path / "missing")
    assert not dist_available(tmp_path / "missing")


GRANTS = ["GRANT USAGE ON *.* TO `app`@`localhost`",
          "GRANT SELECT, INSERT, UPDATE, DELETE ON `deploytest`.* TO `app`@`localhost`"]


def test_direct_dml_grants_allowed():
    deploy.validate_runtime_grants(GRANTS, "deploytest")


@pytest.mark.parametrize("grants", [
    GRANTS + ["GRANT SELECT ON `other`.* TO `app`@`localhost`"],
    ["GRANT ALL PRIVILEGES ON *.* TO `app`@`localhost`"],
    [GRANTS[1] + " WITH GRANT OPTION"],
    GRANTS + ["GRANT `role`@`%` TO `app`@`localhost`"],
    ["GRANT SELECT ON `deploytest`.* TO `app`@`localhost`"],
    GRANTS + ["GRANT CREATE ON `deploytest`.* TO `app`@`localhost`"],
])
def test_excess_or_incomplete_grants_rejected(grants):
    with pytest.raises(deploy.DeploymentError):
        deploy.validate_runtime_grants(grants, "deploytest")


def test_expected_database_and_backup_drill_guard(tmp_path, monkeypatch):
    config = production_settings(tmp_path)
    with pytest.raises(deploy.DeploymentError):
        deploy.verify_target(config, "flowdesk")
    monkeypatch.setenv("FLOWDESK_RUN_BACKUP_DRILL", "1")
    with pytest.raises(deploy.DeploymentError, match="L06"):
        deploy.verify_target(config, "deploytest")


class FakeConnection:
    def __init__(self, grant=True, release=True):
        self.grant = grant
        self.release = release
        self.calls = []
        self.invalid = False
    def execute(self, statement, params=None):
        sql = str(statement)
        self.calls.append(sql)
        if "GET_LOCK" in sql:
            return SimpleNamespace(scalar_one=lambda: int(self.grant))
        if "RELEASE_LOCK" in sql:
            return SimpleNamespace(scalar_one=lambda: int(self.release))
        if "SHOW GRANTS" in sql:
            return SimpleNamespace(scalars=lambda: GRANTS)
        return SimpleNamespace(one=lambda: ("deploytest", "+00:00"))
    def invalidate(self):
        self.invalid = True


def fake_engine(connection):
    @contextmanager
    def connect():
        yield connection
    return SimpleNamespace(connect=connect)


def test_preflight_read_only_schema_and_temporary_probe(tmp_path, assets, monkeypatch):
    import scripts.check_schema as schema
    monkeypatch.setattr(schema, "check_schema", lambda connection: [])
    dist, storage = assets
    conn = FakeConnection()
    config = production_settings(tmp_path)
    deploy.preflight(config, fake_engine(conn), "deploytest", dist, storage, port=8080)
    assert list(storage.iterdir()) == []
    assert conn.calls == ["SELECT DATABASE(), @@session.time_zone", "SHOW GRANTS FOR CURRENT_USER"]
    with pytest.raises(deploy.DeploymentError, match="端口"):
        deploy.preflight(config, fake_engine(conn), "deploytest", dist, storage, port=8081)
    monkeypatch.setattr(schema, "check_schema", lambda connection: ["missing"])
    with pytest.raises(deploy.DeploymentError, match="业务表"):
        deploy.preflight(config, fake_engine(conn), "deploytest", dist, storage)


def test_job_lock_releases_on_failure():
    conn = FakeConnection()
    with pytest.raises(ValueError):
        with deploy.job_lock(fake_engine(conn), "deploytest", "email"):
            raise ValueError("worker failed")
    assert len(conn.calls) == 2
    assert "RELEASE_LOCK" in conn.calls[1]


def test_job_lock_rejects_overlap_and_invalidates_if_release_failed():
    conn = FakeConnection(grant=False)
    with pytest.raises(deploy.DeploymentError):
        with deploy.job_lock(fake_engine(conn), "deploytest", "email"):
            pytest.fail("must not run")
    conn = FakeConnection(release=False)
    with deploy.job_lock(fake_engine(conn), "deploytest", "sla"):
        pass
    assert conn.invalid


def test_log_dir_must_be_outside_project(tmp_path):
    with pytest.raises(deploy.DeploymentError, match="日志目录"):
        deploy.configure_logging(deploy.BACKEND_DIR, "serve")
    with pytest.raises(deploy.DeploymentError, match="日志目录"):
        deploy.configure_logging(tmp_path / "missing", "serve")


def test_explicit_config_can_load_without_ambient_credentials(tmp_path, monkeypatch):
    import os
    for key in list(os.environ):
        if key.lower() in Settings.model_fields:
            monkeypatch.delenv(key)
    path = tmp_path / ".env.production"
    path.write_text(
        f"FLOWDESK_ENVIRONMENT=production\nMYSQL_USER=deployapp\n"
        f"MYSQL_DATABASE=deploytest\nMYSQL_PASSWORD={DUMMY_PASSWORD}\n"
        f"JWT_SECRET_KEY={DUMMY_JWT}\nATTACHMENT_STORAGE_DIR={tmp_path / 'data'}\n"
        f"FRONTEND_BASE_URL=http://127.0.0.1:8080\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("FLOWDESK_ENV_FILE", str(path))
    assert load_settings().mysql_database == "deploytest"
    assert load_settings().flowdesk_environment == "production"
