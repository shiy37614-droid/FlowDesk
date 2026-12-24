from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Path, Request
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from app.api.deps import require_roles
from app.db.session import get_db
from app.models import AutomationRule, User
from app.schemas.automation import AutomationRuleRead, AutomationRuleWrite, RoutingTrial
from app.services.audit_log_service import record_audit_event
from app.services.automation_service import list_rules

router = APIRouter(prefix="/automation/rules", tags=["Automation Rules"])
DB = Annotated[Session, Depends(get_db)]
Admin = Annotated[User, Depends(require_roles("ADMIN"))]
RuleId = Annotated[int, Path(gt=0)]

@router.get("", response_model=list[AutomationRuleRead])
def get_rules(db: DB, user: Admin):
    return list_rules(db)

@router.post("", response_model=AutomationRuleRead, status_code=201)
def create_rule(data: AutomationRuleWrite, request: Request, db: DB, user: Admin):
    rule = AutomationRule(name=data.name.strip(), description=data.description, trigger_event="TICKET_CREATED", conditions=data.conditions.model_dump(exclude_none=True), action_type=data.action_type, action_value=data.action_value, priority=data.priority, is_enabled=data.is_enabled, created_by=user.id)
    db.add(rule)
    try:
        db.flush()
        record_audit_event(db, action="automation.rule_created", resource_type="automation_rule", resource_id=rule.id, description="创建工单自动化规则", actor=user, details={"name":rule.name,"action_type":rule.action_type}, request=request)
        db.commit(); db.refresh(rule); return rule
    except SQLAlchemyError as exc:
        db.rollback(); raise HTTPException(503, "自动化规则保存失败") from exc

@router.put("/{rule_id}", response_model=AutomationRuleRead)
def update_rule(rule_id: RuleId, data: AutomationRuleWrite, request: Request, db: DB, user: Admin):
    rule = db.get(AutomationRule, rule_id)
    if rule is None: raise HTTPException(404, "规则不存在")
    for key, value in data.model_dump().items():
        if key == "conditions": value = data.conditions.model_dump(exclude_none=True)
        setattr(rule, key, value.strip() if key == "name" else value)
    try:
        record_audit_event(db, action="automation.rule_updated", resource_type="automation_rule", resource_id=rule.id, description="更新工单自动化规则", actor=user, details={"name":rule.name}, request=request)
        db.commit(); db.refresh(rule); return rule
    except SQLAlchemyError as exc:
        db.rollback(); raise HTTPException(503, "自动化规则更新失败") from exc

@router.delete("/{rule_id}", status_code=204)
def delete_rule(rule_id: RuleId, request: Request, db: DB, user: Admin):
    rule = db.get(AutomationRule, rule_id)
    if rule is None: raise HTTPException(404, "规则不存在")
    try:
        db.delete(rule); db.flush()
        record_audit_event(db, action="automation.rule_deleted", resource_type="automation_rule", resource_id=rule_id, description="删除工单自动化规则", actor=user, request=request)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback(); raise HTTPException(503, "自动化规则删除失败") from exc


@router.post("/trial", summary="仅试算当前智能策略")
def trial(data: RoutingTrial, db: DB, user: Admin):
    from app.services.smart_routing import plan
    c = data.conditions
    if not c.strategy:
        raise HTTPException(422, "请先选择智能策略")
    if (c.category_id and c.category_id != data.category_id) or (c.priority and c.priority != data.priority):
        return {"matched": False}
    return dict(matched=True, **plan(db, data.title, data.description, data.category_id, data.priority, c.strategy))
