import csv
from datetime import timedelta
from io import StringIO

from sqlalchemy import case, func, select

from app.models import (
    AIUsageRecord,
    AuditLog,
    Category,
    GuidanceProposal,
    Ticket,
    User,
)

from app.schemas.ai_management import (
    AICockpitResponse,
    AIRoutingDetailList,
)
from app.services import knowledge_capture
from app.services.ai_management_service import _aggregate, _money, _period_start, _utc_now_naive


def _guidance(db, start, end):
    proposed, adopted = db.execute(select(
        func.count(),
        func.count(case((GuidanceProposal.adopted_at <= end, 1))),
    ).where(GuidanceProposal.created_at >= start, GuidanceProposal.created_at <= end)).one()
    return dict(proposed=proposed, adopted=adopted, adoption=round(adopted * 100 / proposed, 1) if proposed else None)


def _routing(db, start, end):
    changes = AuditLog.details["changes"]
    assigned = changes["assignee_id"].as_integer() > 0
    classified = (AuditLog.details["strategy"].as_string() == "CLASSIFY") & (changes["category_id"].as_integer() > 0)
    risk = AuditLog.details["risk"].as_boolean().is_(True)
    matched, classified_count, assigned_count, risk_count = db.execute(select(
        func.count(),
        func.count(case((classified, 1))),
        func.count(case((assigned, 1))),
        func.count(case((risk, 1))),
    ).where(
        AuditLog.action == "automation.routed", AuditLog.resource_type == "ticket",
        AuditLog.created_at >= start, AuditLog.created_at <= end,
    )).one()
    return dict(matched=matched, classified=classified_count, assigned=assigned_count, risk_review=risk_count,
                manual=matched - classified_count - assigned_count - risk_count)


def _positive_int(value):
    """安全解析正整数 ID。"""
    if isinstance(value, bool):
        return None

    try:
        value = int(value)
    except (TypeError, ValueError):
        return None

    return value if value > 0 else None


def get_routing_details(
    db,
    period,
    outcome=None,
    page=1,
    page_size=20,
    start_at=None,
    end_at=None,
):
    """查询 AI 智能分流审计明细。"""

    end = end_at or _utc_now_naive()
    start = start_at or _period_start(period, end)

    if start > end:
        raise ValueError("开始时间不能晚于结束时间")

    changes_json = AuditLog.details["changes"]

    assigned = (
        func.coalesce(
            changes_json["assignee_id"].as_integer(), 0
        ) > 0
    )

    classified = (
        (AuditLog.details["strategy"].as_string() == "CLASSIFY")
        & (
            func.coalesce(
                changes_json["category_id"].as_integer(), 0
            ) > 0
        )
    )

    risk = func.coalesce(
        AuditLog.details["risk"].as_boolean(), False
    ).is_(True)

    outcome_filters = {
        "assigned": assigned,
        "classified": classified,
        "risk_review": risk,
        "manual": ~(assigned | classified | risk),
    }

    filters = [
        AuditLog.action == "automation.routed",
        AuditLog.resource_type == "ticket",
        AuditLog.created_at >= start,
        AuditLog.created_at <= end,
    ]

    if outcome is not None:
        filters.append(outcome_filters[outcome])

    total = db.scalar(
        select(func.count(AuditLog.id)).where(*filters)
    ) or 0

    audits = db.scalars(
        select(AuditLog)
        .where(*filters)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    # 解析审计记录
    parsed = []

    ticket_ids = set()
    category_ids = set()
    assignee_ids = set()

    for audit in audits:
        details = audit.details if isinstance(audit.details, dict) else {}

        changes = details.get("changes")
        if not isinstance(changes, dict):
            changes = {}

        ticket_id = _positive_int(audit.resource_id)

        category_id = (
            _positive_int(details.get("recommended_category"))
            or _positive_int(changes.get("category_id"))
        )

        assignee_id = _positive_int(changes.get("assignee_id"))

        strategy_value = details.get("strategy")
        strategy = (
            strategy_value
            if isinstance(strategy_value, str)
            else None
        )

        is_risk = details.get("risk") is True

        if is_risk:
            actual_outcome = "risk_review"
        elif assignee_id:
            actual_outcome = "assigned"
        elif strategy == "CLASSIFY" and _positive_int(
            changes.get("category_id")
        ):
            actual_outcome = "classified"
        else:
            actual_outcome = "manual"

        if ticket_id:
            ticket_ids.add(ticket_id)

        if category_id:
            category_ids.add(category_id)

        if assignee_id:
            assignee_ids.add(assignee_id)

        parsed.append({
            "audit": audit,
            "details": details,
            "changes": changes,
            "ticket_id": ticket_id,
            "category_id": category_id,
            "assignee_id": assignee_id,
            "strategy": strategy,
            "risk": is_risk,
            "outcome": actual_outcome,
        })

    # 批量查询关联数据，避免逐条查询造成 N+1 问题
    tickets = (
        db.scalars(
            select(Ticket).where(Ticket.id.in_(ticket_ids))
        ).all()
        if ticket_ids else []
    )

    categories = (
        db.scalars(
            select(Category).where(Category.id.in_(category_ids))
        ).all()
        if category_ids else []
    )

    users = (
        db.scalars(
            select(User).where(User.id.in_(assignee_ids))
        ).all()
        if assignee_ids else []
    )

    ticket_map = {item.id: item for item in tickets}
    category_map = {item.id: item for item in categories}
    user_map = {item.id: item for item in users}

    # 组装响应
    items = []

    for row in parsed:
        audit = row["audit"]

        ticket = ticket_map.get(row["ticket_id"])
        category = category_map.get(row["category_id"])
        assignee = user_map.get(row["assignee_id"])

        items.append({
            "audit_id": audit.id,
            "ticket_id": row["ticket_id"],
            "ticket_no": ticket.ticket_no if ticket else None,
            "ticket_title": ticket.title if ticket else None,

            "strategy": row["strategy"],
            "risk": row["risk"],
            "outcome": row["outcome"],

            "rule_id": _positive_int(
                row["details"].get("rule_id")
            ),

            "recommended_category_id": row["category_id"],
            "recommended_category_name": (
                category.name if category else None
            ),

            "assignee_id": row["assignee_id"],
            "assignee_name": (
                assignee.display_name if assignee else None
            ),

            "changes": row["changes"],
            "reason": audit.description or "",
            "created_at": audit.created_at,
        })

    return AIRoutingDetailList(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=(
            (total + page_size - 1) // page_size
            if total else 0
        ),
        start_at=start,
        end_at=end,
    )

def get_cockpit(db, period):
    end = _utc_now_naive()
    start = _period_start(period, end)
    costs = db.execute(select(AIUsageRecord.currency, func.sum(AIUsageRecord.estimated_cost)).where(
        AIUsageRecord.created_at >= start, AIUsageRecord.created_at <= end, AIUsageRecord.usage_available.is_(True),
    ).group_by(AIUsageRecord.currency).order_by(AIUsageRecord.currency)).all()
    return AICockpitResponse(
        period=period, start_at=start, end_at=end, timezone="UTC",
        guidance=_guidance(db, start, end), knowledge=knowledge_capture.stats(db, start, end),
        routing=_routing(db, start, end), usage=_aggregate(db, start, end + timedelta(microseconds=1)),
        costs=[dict(currency=currency, estimated_cost=_money(amount)) for currency, amount in costs],
    )


def cockpit_csv(report: AICockpitResponse) -> bytes:
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(("模块", "指标", "数值"))
    writer.writerows([
        ("统计范围", "起始时间（UTC）", report.start_at.isoformat(timespec="seconds")),
        ("统计范围", "截止时间（UTC）", report.end_at.isoformat(timespec="seconds")),
        ("工单建议", "可采纳建议", report.guidance.proposed),
        ("工单建议", "已采纳", report.guidance.adopted),
        ("工单建议", "采纳率（%）", report.guidance.adoption),
        ("知识沉淀", "已生成草稿的工单", report.knowledge.generated),
        ("知识沉淀", "已提交审核", report.knowledge.submitted),
        ("知识沉淀", "待审核", report.knowledge.pending),
        ("知识沉淀", "曾发布", report.knowledge.published),
        ("知识沉淀", "采纳率（%）", report.knowledge.adoption),
        ("智能分流", "命中策略", report.routing.matched),
        ("智能分流", "自动分类", report.routing.classified),
        ("智能分流", "自动分派", report.routing.assigned),
        ("智能分流", "高风险转人工", report.routing.risk_review),
        ("智能分流", "建议或其他人工处理", report.routing.manual),
        ("远程模型", "API 调用", report.usage.total_calls),
        ("远程模型", "调用成功", report.usage.success_calls),
        ("远程模型", "调用失败", report.usage.failed_calls),
        ("远程模型", "本地降级", report.usage.fallback_calls),
        ("远程模型", "返回用量的调用", report.usage.usage_available_calls),
        ("远程模型", "Token", report.usage.total_tokens),
    ])
    for item in report.costs:
        # Currency comes from app configuration, but a CSV cell should never interpret it as a formula.
        currency = item.currency if item.currency.isascii() and item.currency.isalpha() else "其他"
        writer.writerow(("远程模型", f"预估费用（{currency}）", f"{item.estimated_cost:.8f}"))
    return output.getvalue().encode("utf-8-sig")
