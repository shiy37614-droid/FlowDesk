from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.services.agent_performance_service import (
    _build_agent_performance,
    _metrics_from_accumulator,
    _new_accumulator,
    _summary_from_accumulators,
)


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def __iter__(self):
        return iter(self.rows)

    def all(self):
        return list(self.rows)


class FakeSession:
    def __init__(self, results):
        self.results = iter(results)

    def execute(self, _statement):
        return FakeResult(next(self.results))


def test_agent_performance_counts_first_events_and_distinct_assignments():
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    created_at = now - timedelta(hours=5)
    response_at = now - timedelta(hours=4)
    resolved_at = now - timedelta(hours=2)

    db = FakeSession([
        # Current active tickets.
        [(10, 1)],
        # Duplicate assignment history for the same Agent-ticket pair is deduped.
        [(100, 10), (100, 10), (101, 10), (102, 99)],
        # Only the first Agent comment per ticket is represented by this query.
        [SimpleNamespace(
            user_id=10,
            created_at=created_at,
            priority="HIGH",
            response_at=response_at,
        )],
        [SimpleNamespace(
            priority="HIGH",
            first_response_hours=2,
            resolution_hours=4,
        )],
        # Only the first RESOLVED transition per ticket is represented.
        [SimpleNamespace(
            operator_id=10,
            created_at=created_at,
            priority="HIGH",
            resolved_at=resolved_at,
        )],
    ])

    _start, _end, accumulators = _build_agent_performance(
        db=db,
        period="today",
        agents=[(10, "Agent A")],
    )

    metrics = _metrics_from_accumulator(accumulators[10])
    assert metrics.assigned_tickets == 2
    assert metrics.active_tickets == 1
    assert metrics.first_response_tickets == 1
    assert metrics.average_first_response_minutes == 60
    assert metrics.first_resolved_tickets == 1
    assert metrics.average_first_resolution_hours == 3
    assert metrics.response_sla_evaluated_tickets == 1
    assert metrics.response_sla_met_tickets == 1
    assert metrics.response_sla_rate_percent == 100
    assert metrics.resolution_sla_evaluated_tickets == 1
    assert metrics.resolution_sla_met_tickets == 1
    assert metrics.resolution_sla_rate_percent == 100


def test_agent_performance_sla_rate_is_null_without_enabled_policy():
    acc = _new_accumulator()
    metrics = _metrics_from_accumulator(acc)

    assert metrics.response_sla_rate_percent is None
    assert metrics.resolution_sla_rate_percent is None
    assert metrics.average_first_response_minutes is None
    assert metrics.average_first_resolution_hours is None


def test_agent_performance_summary_uses_weighted_event_counts():
    first = _new_accumulator()
    first["assigned_ticket_ids"].update({1, 2})
    first["active_tickets"] = 1
    first["response_durations_minutes"].extend([10, 30])
    first["first_resolved_durations_hours"].append(2)
    first["response_sla_evaluated"] = 2
    first["response_sla_met"] = 1
    first["resolution_sla_evaluated"] = 1
    first["resolution_sla_met"] = 1

    second = _new_accumulator()
    second["assigned_ticket_ids"].add(3)
    second["active_tickets"] = 2
    second["response_durations_minutes"].append(60)
    second["first_resolved_durations_hours"].extend([4, 6])
    second["response_sla_evaluated"] = 1
    second["response_sla_met"] = 1
    second["resolution_sla_evaluated"] = 2
    second["resolution_sla_met"] = 1

    summary = _summary_from_accumulators({10: first, 11: second})
    assert summary.agent_count == 2
    assert summary.assigned_tickets == 3
    assert summary.active_tickets == 3
    assert summary.average_first_response_minutes == 33.33
    assert summary.average_first_resolution_hours == 4
    assert summary.response_sla_rate_percent == 66.67
    assert summary.resolution_sla_rate_percent == 66.67


def test_overview_with_no_agents_returns_empty_safe_summary():
    from app.services.agent_performance_service import (
        get_agent_performance_overview,
        get_my_agent_performance,
    )

    response = get_agent_performance_overview(
        db=FakeSession([[]]),
        period="week",
    )

    assert response.agents == []
    assert response.summary.agent_count == 0
    assert response.summary.assigned_tickets == 0
    assert response.summary.response_sla_rate_percent is None


def test_personal_performance_rejects_non_agent_role():
    from app.services.agent_performance_service import (
        UnsupportedAgentPerformanceRoleError,
        get_my_agent_performance,
    )

    user = SimpleNamespace(
        id=99,
        display_name="Customer",
        role=SimpleNamespace(code="USER"),
    )

    try:
        get_my_agent_performance(db=FakeSession([]), current_user=user, period="week")
    except UnsupportedAgentPerformanceRoleError:
        pass
    else:
        raise AssertionError("USER must not access personal Agent performance")


def test_agent_performance_queries_existing_ticket_history_and_sla_models():
    import json

    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import Session

    from app.db.base import Base
    from app.models import Category, Role, SLAPolicy, Ticket, TicketComment, TicketHistory, User
    from app.services.agent_performance_service import (
        get_agent_performance_overview,
        get_my_agent_performance,
    )

    engine = create_engine("sqlite+pysqlite://")

    @event.listens_for(engine, "connect")
    def add_mysql_json_function(connection, _record):
        connection.create_function(
            "json_unquote",
            1,
            lambda value: json.loads(value) if value is not None else None,
        )

    @event.listens_for(engine, "before_cursor_execute", retval=True)
    def adapt_mysql_timestamp_for_sqlite(
        _conn, _cursor, statement, parameters, _context, _executemany
    ):
        if statement.lstrip().upper().startswith("CREATE TABLE"):
            statement = statement.replace(
                "DEFAULT (CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP)",
                "DEFAULT CURRENT_TIMESTAMP",
            )
        return statement, parameters

    Base.metadata.create_all(engine)
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    with Session(engine) as db:
        db.add_all([
            Role(id=1, name="管理员", code="ADMIN"),
            Role(id=2, name="处理人员", code="AGENT"),
            Role(id=3, name="普通用户", code="USER"),
        ])
        db.flush()
        db.add_all([
            User(id=1, username="admin", password_hash="x", display_name="Admin", role_id=1),
            User(id=2, username="agent-a", password_hash="x", display_name="Agent A", role_id=2),
            User(id=3, username="agent-b", password_hash="x", display_name="Agent B", role_id=2),
            User(id=4, username="requester", password_hash="x", display_name="Requester", role_id=3),
        ])
        db.add(Category(id=10, name="网络问题"))
        db.flush()

        db.add_all([
            Ticket(
                id=100, ticket_no="FD-TEST-00100", title="Resolved ticket", description="test",
                priority="HIGH", status="RESOLVED", creator_id=4, assignee_id=2,
                category_id=10, created_at=now - timedelta(hours=3), updated_at=now,
            ),
            Ticket(
                id=101, ticket_no="FD-TEST-00101", title="Active ticket", description="test",
                priority="HIGH", status="IN_PROGRESS", creator_id=4, assignee_id=2,
                category_id=10, created_at=now - timedelta(minutes=30), updated_at=now,
            ),
        ])
        db.flush()

        db.add_all([
            TicketHistory(
                ticket_id=100, operator_id=1, action_type="ASSIGN", field_name="assignee_id",
                old_value=None, new_value=2, created_at=now - timedelta(hours=2, minutes=50),
            ),
            TicketHistory(
                ticket_id=100, operator_id=2, action_type="STATUS_CHANGE", field_name="status",
                old_value="IN_PROGRESS", new_value="RESOLVED", created_at=now - timedelta(hours=1),
            ),
            # Reopen/re-resolve is deliberately not counted as a second first resolution.
            TicketHistory(
                ticket_id=100, operator_id=2, action_type="STATUS_CHANGE", field_name="status",
                old_value="IN_PROGRESS", new_value="RESOLVED", created_at=now - timedelta(minutes=20),
            ),
            TicketHistory(
                ticket_id=101, operator_id=1, action_type="ASSIGN", field_name="assignee_id",
                old_value=None, new_value=2, created_at=now - timedelta(minutes=20),
            ),
            TicketComment(
                ticket_id=100, user_id=2, content="First response", created_at=now - timedelta(hours=2),
            ),
            TicketComment(
                ticket_id=100, user_id=2, content="Follow-up", created_at=now - timedelta(hours=1, minutes=30),
            ),
            SLAPolicy(
                id=1, priority="HIGH", first_response_hours=2, resolution_hours=4,
                enabled=True, updated_by_id=1,
            ),
        ])
        db.commit()

        result = get_agent_performance_overview(db=db, period="today")
        personal_result = get_my_agent_performance(
            db=db,
            current_user=db.get(User, 2),
            period="today",
        )

    agent_a = next(agent for agent in result.agents if agent.agent_id == 2)
    assert agent_a.metrics.assigned_tickets == 2
    assert agent_a.metrics.active_tickets == 1
    assert agent_a.metrics.first_response_tickets == 1
    assert agent_a.metrics.average_first_response_minutes == 60
    assert agent_a.metrics.first_resolved_tickets == 1
    assert agent_a.metrics.average_first_resolution_hours == 2
    assert agent_a.metrics.response_sla_rate_percent == 100
    assert agent_a.metrics.resolution_sla_rate_percent == 100
    assert agent_a.score.total_score == 100
    assert agent_a.score.grade == "A"
    assert agent_a.score.status == "PROVISIONAL"
    assert agent_a.score.sample_count == 2
    assert result.score_summary.average_score == 100
    assert result.score_summary.top_agent_id == 2
    assert personal_result.agent.score.total_score == 100
    assert personal_result.agent.score.status == "PROVISIONAL"
