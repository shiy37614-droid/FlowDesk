import pytest
from pydantic import ValidationError
from app.schemas.automation import AutomationRuleWrite

def test_notify_admin_rule_is_valid():
    rule = AutomationRuleWrite(name=" 高优先级提醒 ", action_type="NOTIFY_ADMIN", conditions={"priority":"HIGH"})
    assert rule.name == "高优先级提醒"
    assert rule.conditions.priority == "HIGH"

def test_priority_rule_requires_a_target():
    with pytest.raises(ValidationError):
        AutomationRuleWrite(name="提升优先级", action_type="SET_PRIORITY")

def test_priority_rule_cannot_lower_priority_to_low():
    with pytest.raises(ValidationError):
        AutomationRuleWrite(name="错误降级", action_type="SET_PRIORITY", action_value="LOW")

def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        AutomationRuleWrite(name="规则", action_type="NOTIFY_ADMIN", unexpected=True)
