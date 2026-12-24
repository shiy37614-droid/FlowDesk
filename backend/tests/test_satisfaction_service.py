from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.schemas.satisfaction import SatisfactionCreate
from app.services.satisfaction_service import (
    SatisfactionAlreadySubmittedError,
    SatisfactionForbiddenError,
    SatisfactionTicketNotEligibleError,
    submit_ticket_satisfaction,
)


def _user(role: str = "USER", user_id: int = 12):
    return SimpleNamespace(id=user_id, role=SimpleNamespace(code=role))


def _ticket(status: str = "RESOLVED"):
    return SimpleNamespace(
        id=101,
        creator_id=12,
        assignee_id=9,
        status=status,
    )


def test_submit_satisfaction_snapshots_assigned_agent():
    db = Mock()
    db.scalar.side_effect = [_ticket(), None]
    db.refresh.side_effect = lambda record: setattr(record, "created_at", None)

    result = submit_ticket_satisfaction(
        db,
        ticket_id=101,
        current_user=_user(),
        data=SatisfactionCreate(rating=5, feedback="  服务很好  "),
    )

    assert result.ticket_id == 101
    assert result.customer_id == 12
    assert result.agent_id == 9
    assert result.rating == 5
    assert result.feedback == "服务很好"
    db.add.assert_called_once_with(result)
    db.commit.assert_called_once()


def test_submit_satisfaction_rejects_non_user_role():
    db = Mock()
    with pytest.raises(SatisfactionForbiddenError):
        submit_ticket_satisfaction(
            db,
            ticket_id=101,
            current_user=_user("AGENT", 9),
            data=SatisfactionCreate(rating=4),
        )
    db.scalar.assert_not_called()


def test_submit_satisfaction_requires_resolved_or_closed_ticket():
    db = Mock()
    db.scalar.return_value = _ticket("IN_PROGRESS")
    with pytest.raises(SatisfactionTicketNotEligibleError):
        submit_ticket_satisfaction(
            db,
            ticket_id=101,
            current_user=_user(),
            data=SatisfactionCreate(rating=4),
        )
    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_submit_satisfaction_rejects_duplicate_rating():
    db = Mock()
    db.scalar.side_effect = [_ticket(), SimpleNamespace(id=7)]
    with pytest.raises(SatisfactionAlreadySubmittedError):
        submit_ticket_satisfaction(
            db,
            ticket_id=101,
            current_user=_user(),
            data=SatisfactionCreate(rating=4),
        )
    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_satisfaction_schema_trims_empty_feedback_to_null():
    assert SatisfactionCreate(rating=3, feedback="   ").feedback is None


def test_satisfaction_schema_rejects_rating_outside_one_to_five():
    with pytest.raises(ValueError):
        SatisfactionCreate(rating=6)
