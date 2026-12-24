from pathlib import Path
import re

from sqlalchemy import create_engine

from app.models import GuidanceProposal
from scripts.check_schema import check_schema


def test_documented_install_contains_all_sql_in_dependency_order():
    root = Path(__file__).resolve().parents[2]
    readme = (root / "README.md").read_text(encoding="utf-8")
    paths = re.findall(r"^backend/sql/[^\s]+\.sql$", readme, re.MULTILINE)
    scripts = sorted(p.relative_to(root).as_posix() for p in (root / "backend/sql").glob("*.sql"))
    assert sorted(paths) == scripts
    assert paths.index("backend/sql/20261218_create_ai_guidance_proposals.sql") < paths.index(
        "backend/sql/20261219_add_ai_guidance_proposal_details.sql"
    )


def test_check_detects_missing_and_legacy_table_without_changing_it():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        assert "缺表 ai_guidance_proposals" in check_schema(connection)
        connection.exec_driver_sql(
            "CREATE TABLE ai_guidance_proposals "
            "(proposal_digest VARCHAR(64) PRIMARY KEY, created_at DATETIME, adopted_at DATETIME)"
        )
        issues = check_schema(connection)
        assert any("缺列" in issue and "ticket_id" in issue and "adopted_by_id" in issue for issue in issues)
        assert any("idx_ai_guidance_proposals_ticket" in issue for issue in issues)
        assert check_schema(connection) == issues


def test_check_recognises_current_guidance_schema():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        GuidanceProposal.__table__.create(connection)
        issues = check_schema(connection)
        assert not any("ai_guidance_proposals" in issue for issue in issues)
        assert "缺表 tickets" in issues


def test_mysql_schema_matches_application():
    # Use the same isolated MySQL test database as tests/test_db.py.
    from app.db.session import engine

    with engine.connect() as connection:
        issues = check_schema(connection)
    assert not issues, "\n".join(issues)
