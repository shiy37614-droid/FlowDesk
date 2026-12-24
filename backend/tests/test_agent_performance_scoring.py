from app.services.agent_performance_service import (
    _new_accumulator,
    _score_from_accumulator,
    _score_summary,
)
from app.schemas.agent_performance import AgentPerformanceItem
from app.services.agent_performance_service import _metrics_from_accumulator


def test_score_uses_documented_weights_and_marks_small_samples_provisional():
    acc = _new_accumulator()
    acc["response_sla_evaluated"] = 2
    acc["response_sla_met"] = 1
    acc["resolution_sla_evaluated"] = 2
    acc["resolution_sla_met"] = 2
    acc["response_efficiency_scores"] = [100, 50]
    acc["resolution_efficiency_scores"] = [100, 80]
    acc["first_resolved_durations_hours"] = [1, 2, 3]

    score = _score_from_accumulator(acc, team_max_resolved_tickets=6)

    assert score.total_score == 72.25
    assert score.grade == "C"
    assert score.status == "PROVISIONAL"
    assert score.sample_count == 4
    assert [item.key for item in score.components] == [
        "response_sla",
        "resolution_sla",
        "response_efficiency",
        "resolution_efficiency",
        "workload",
    ]
    assert [item.contribution_points for item in score.components] == [
        12.5, 25.0, 11.25, 13.5, 10.0
    ]


def test_score_is_not_issued_without_sla_evaluable_events():
    acc = _new_accumulator()
    acc["first_resolved_durations_hours"] = [1, 2]

    score = _score_from_accumulator(acc, team_max_resolved_tickets=2)

    assert score.total_score is None
    assert score.grade is None
    assert score.status == "NO_DATA"
    assert score.components[-1].score_percent == 100


def test_score_normalizes_weights_when_some_dimensions_are_unavailable():
    acc = _new_accumulator()
    acc["response_sla_evaluated"] = 1
    acc["response_sla_met"] = 0
    acc["response_efficiency_scores"] = [75]

    score = _score_from_accumulator(acc, team_max_resolved_tickets=0)

    assert score.total_score == 28.12
    assert score.status == "PROVISIONAL"
    assert score.components[1].score_percent is None
    assert score.components[-1].score_percent is None


def test_score_summary_ignores_agents_without_a_score():
    first = _new_accumulator()
    first["response_sla_evaluated"] = 5
    first["response_sla_met"] = 5
    first["response_efficiency_scores"] = [100] * 5
    first["resolution_sla_evaluated"] = 5
    first["resolution_sla_met"] = 5
    first["resolution_efficiency_scores"] = [100] * 5
    first["first_resolved_durations_hours"] = [1, 2]

    second = _new_accumulator()
    second["response_sla_evaluated"] = 5
    second["response_sla_met"] = 4
    second["response_efficiency_scores"] = [80] * 5
    second["resolution_sla_evaluated"] = 5
    second["resolution_sla_met"] = 4
    second["resolution_efficiency_scores"] = [80] * 5
    second["first_resolved_durations_hours"] = [1]

    no_data = _new_accumulator()
    team_max = 2
    items = [
        AgentPerformanceItem(
            agent_id=1,
            display_name="Agent A",
            metrics=_metrics_from_accumulator(first),
            score=_score_from_accumulator(first, team_max),
        ),
        AgentPerformanceItem(
            agent_id=2,
            display_name="Agent B",
            metrics=_metrics_from_accumulator(second),
            score=_score_from_accumulator(second, team_max),
        ),
        AgentPerformanceItem(
            agent_id=3,
            display_name="Agent C",
            metrics=_metrics_from_accumulator(no_data),
            score=_score_from_accumulator(no_data, team_max),
        ),
    ]

    summary = _score_summary(items)

    assert summary.scored_agent_count == 2
    assert summary.top_agent_id == 1
    assert summary.top_agent_name == "Agent A"
    assert summary.top_score == 100
    assert summary.average_score is not None


def test_admin_performance_dependency_rejects_agent_role():
    import pytest
    from fastapi import HTTPException

    from app.api.deps import require_roles

    admin_only = require_roles("ADMIN")
    agent_user = type("UserStub", (), {"role": type("RoleStub", (), {"code": "AGENT"})()})()

    with pytest.raises(HTTPException) as exc_info:
        admin_only(agent_user)

    assert exc_info.value.status_code == 403


def test_agent_personal_performance_dependency_rejects_user_role():
    import pytest
    from fastapi import HTTPException

    from app.api.deps import require_roles

    agent_only = require_roles("AGENT")
    ordinary_user = type("UserStub", (), {"role": type("RoleStub", (), {"code": "USER"})()})()

    with pytest.raises(HTTPException) as exc_info:
        agent_only(ordinary_user)

    assert exc_info.value.status_code == 403
