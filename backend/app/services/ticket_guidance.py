"""Read-only assistance for an existing ticket and a separately confirmed update."""
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re
import time

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import AuditLog, Category, GuidanceProposal, Role, Ticket, TicketComment, TicketHistory, User
from app.schemas.ai_assistant import TicketAssistRequest
from app.schemas.ticket import TicketUpdate
from app.schemas.ticket_guidance import Adoption, Suggestion
from app.services import ai_assistant_service as ai
from app.services import ticket_service as tickets


def features(text):
    """Use shared terms and Chinese character pairs, without a tokenizer dependency."""
    text = text.casefold()
    tokens = set(re.findall(r"[a-z][a-z0-9._+-]{1,39}", text))
    for word in re.findall(r"[一-鿿]{2,}", text):
        tokens.update(word[i:i+2] for i in range(len(word)-1))
    return tokens - {"无法", "不能", "问题", "出现", "帮忙", "处理", "故障", "使用", "需要", "不行", "请问", "麻烦"}


def similar_cases(db, actor, ticket):
    # Rank within this viewer's own recent, resolved cases only.
    stmt = select(Ticket.id, Ticket.ticket_no, Ticket.title, Ticket.category_id,
                  Ticket.status, Ticket.assignee_id, func.substr(Ticket.description, 1, 1200).label("description")).where(
        Ticket.id != ticket.id, Ticket.deleted_at.is_(None), Ticket.status.in_(["RESOLVED", "CLOSED"]))
    if actor.role.code != "ADMIN":
        stmt = stmt.where(Ticket.assignee_id == actor.id)
    title = features(ticket.title)
    terms = title | features(ticket.description[:1200])
    ranked = []
    for row in db.execute(stmt.order_by(Ticket.updated_at.desc(), Ticket.id.desc()).limit(200)):
        subject = features(row.title)
        other = subject | features(row.description[:1200])
        shared = terms & other
        if not shared:
            continue
        same = ticket.category_id == row.category_id
        common = title & subject
        if not common and len(shared) < 2 and not (same and any(t.isascii() for t in shared)):
            continue
        score = (2 * len(common) / max(1, len(title | subject))
                 + len(shared) / len(terms | other) + 0.2 * same)
        ranked.append((score, row, bool(common), same))
    results = []
    for _, row, in_title, same in sorted(ranked, key=lambda item: -item[0])[:3]:
        note = db.scalar(select(TicketComment.content).where(
            TicketComment.ticket_id == row.id, TicketComment.user_id == row.assignee_id
        ).order_by(TicketComment.created_at.desc(), TicketComment.id.desc()).limit(1))
        reason = "标题含相同关键词" if in_title else "问题描述有相似内容"
        results.append(dict(id=row.id, number=row.ticket_no, title=row.title, status=row.status,
                            reason=("同分类 · " if same else "") + reason,
                            excerpt=(note[:240] + ("…" if len(note) > 240 else "")) if note else None))
    return results


# Local guidance never copies a different customer's comments into an outgoing draft.
TOPICS = (
    (("vpn",), "请告知所用网络、VPN 客户端版本和报错代码",
     "若外网正常但 VPN 超时，先核对客户端配置与当前网关地址。多人同时异常时检查网关服务，恢复后验证内网访问。"),
    (("账号", "登录", "密码", "权限"), "请告知登录入口、遇到问题的步骤，以及其他账号是否也受影响",
     "核对账号状态和授权记录。若已锁定，按身份核验流程解锁，再请本人重试并确认访问权限。"),
    (("打印",), "请告知打印机型号、报错提示及其他设备能否打印",
     "检查设备在线状态和队列暂停标记。恢复连接后打印测试页，清理他人任务前需取得授权。"),
    (("邮件", "smtp", "邮箱"), "请说明收件还是发件异常，以及是否有退信或错误代码",
     "按退信代码区分地址、容量或服务异常，修正对应设置后用测试邮件验证收发。"),
    (("网络", "断网", "连接"), "请告知当前使用的网络、无法连接的服务及切换网络后的情况",
     "对比同网络下的其他设备。仅单机异常时核对网络配置，多人同时异常时检查网关和服务状态，恢复后复测。"),
    (("硬件", "电脑"), "请告知设备型号及指示灯状态",
     "核对电源和外设连接，使用已验证的配件交叉测试。故障仍在时记录资产编号并安排检修。"),
    (("软件", "安装", "崩溃"), "请补充软件版本、操作系统及复现步骤",
     "先保存工作并核对版本兼容性。若与近期发布有关，请维护人员评估回退方案，并在测试环境复现验证。"),
)


def local_guidance(ticket, result):
    text = (ticket.title + " " + ticket.description[:5000]).casefold()
    prompt, solution = next(((p, s) for terms, p, s in TOPICS if any(k in text for k in terms)),
                            ("请补充复现步骤和具体报错信息",
                             "先复现问题并排查近期变更。若能定位原因，按已批准的流程修复，再请报障人验证。"))
    if ticket.status == "RESOLVED":
        return solution, "您好，请您确认原来的问题是否已解决。如仍有异常，请补充复现步骤和最新报错，并隐去个人信息及凭据。"
    impact = "、受影响的业务和人数" if result["recommended_priority"] == "HIGH" else ""
    return solution, f"您好，已收到您的工单。{prompt}，并说明问题开始的时间{impact}。请勿提供密码、验证码或其他敏感信息。谢谢！"


def signature(db, actor, ticket, changes, expires, lock=False):
    revision = select(TicketHistory.id).where(TicketHistory.ticket_id == ticket.id).order_by(
        TicketHistory.id.desc()).limit(1)
    last = db.scalar(revision.with_for_update() if lock else revision)
    name = None
    if changes.get("category_id"):
        query = select(Category.name).where(Category.id == changes["category_id"])
        name = db.scalar(query.with_for_update() if lock else query)
        if name is None:
            raise HTTPException(409, "建议分类已失效，请重新分析。")
    data = ["ticket-guidance-v1", actor.id, actor.role.code, ticket.id, ticket.ticket_no,
            ticket.title, ticket.description, ticket.category_id, ticket.priority, ticket.status,
            ticket.assignee_id, str(ticket.updated_at), last, changes, name, expires]
    return hmac.new(settings.jwt_secret_key.get_secret_value().encode(),
                    json.dumps(data, sort_keys=True).encode(), "sha256").hexdigest()


def _proposal_digest(signature: str) -> str:
    return hashlib.sha256(signature.encode()).hexdigest()


def _track_proposal(db: Session, proposal: Suggestion, actor: User, ticket: Ticket) -> None:
    digest = _proposal_digest(proposal.signature)
    try:
        with db.begin_nested():
            db.add(GuidanceProposal(
                proposal_digest=digest,
                ticket_id=ticket.id,
                generated_by_id=actor.id,
                previous_values={
                    "category_id": ticket.category_id,
                    "priority": ticket.priority,
                },
                suggested_changes=proposal.model_dump(
                    include={"category_id", "priority"}, exclude_none=True,
                ),
                expires_at=datetime.fromtimestamp(
                    proposal.expires, tz=timezone.utc,
                ).replace(tzinfo=None),
            ))
            db.flush()
    except IntegrityError:
        # Identical proposals issued in the same second share one receipt.
        if db.get(GuidanceProposal, digest, with_for_update=True) is None:
            raise


def analyse(db: Session, actor: User, ticket_id: int, remote: bool):
    ticket = tickets.get_ticket(db, actor, ticket_id)
    data = TicketAssistRequest(title=ticket.title, description=ticket.description[:5000],
                               current_category_id=ticket.category_id)
    categories = list(db.scalars(select(Category).order_by(Category.id)))
    local = ai._local_analysis(db, data, categories)
    result = local
    if remote:
        result = ai._remote_analysis(db, data, categories, local, actor.id, actor.username,
                                     actor.role.code, include_reply=True)
        if result is None:
            result = dict(local, engine_message="未启用远程模型，本次使用本地规则。")
    category = result["recommended_category_id"]
    priority = result["recommended_priority"]
    changes = {}
    if category and category != ticket.category_id:
        changes["category_id"] = category
    if priority != ticket.priority:
        changes["priority"] = priority
    proposal = None
    if changes and ticket.status not in ("CLOSED", "RESOLVED"):
        expires = int(time.time()) + 300
        proposal = Suggestion(**changes, expires=expires, signature=signature(db, actor, ticket, changes, expires))
    solution, local_draft = local_guidance(ticket, result)
    draft = result.get("reply_draft")
    if not result["suggested_steps"]:
        result["suggested_steps"] = local["suggested_steps"]
    cases = similar_cases(db, actor, ticket)
    if proposal:
        _track_proposal(db, proposal, actor, ticket)
    return dict(result, ticket_id=ticket.id, status=ticket.status, current_category=ticket.category.name,
                current_category_id=ticket.category_id, current_priority=ticket.priority,
                solution=result.get("solution") or solution,
                model_solution=bool(result.get("solution")),
                reply_draft=(draft or local_draft) if ticket.status != "CLOSED" else "",
                model_draft=bool(draft), cases=cases, proposal=proposal)


def adopt(db: Session, actor: User, ticket_id: int, choice: Adoption):
    allowed = db.scalar(select(User.id).join(User.role).where(
        User.id == actor.id, User.is_active.is_(True), Role.code == actor.role.code,
        Role.code.in_(["ADMIN", "AGENT"])).with_for_update())
    if not allowed:
        raise HTTPException(403, "当前账号已无操作权限。")
    stmt = select(Ticket).where(Ticket.id == ticket_id, Ticket.deleted_at.is_(None))
    if actor.role.code == "AGENT":
        stmt = stmt.where(Ticket.assignee_id == actor.id)
    ticket = db.scalar(stmt.with_for_update().execution_options(populate_existing=True))
    if not ticket:
        raise tickets.TicketNotFoundError()
    changes = choice.model_dump(include={"category_id", "priority"}, exclude_none=True)
    if (ticket.status in ("CLOSED", "RESOLVED") or choice.expires <= time.time()
            or not hmac.compare_digest(choice.signature, signature(db, actor, ticket, changes, choice.expires, True))):
        raise HTTPException(409, "建议已过期或工单有变化，请刷新工单并重新分析。")
    db.execute(update(GuidanceProposal).where(
        GuidanceProposal.proposal_digest == _proposal_digest(choice.signature),
        GuidanceProposal.adopted_at.is_(None),
    ).values(
        adopted_at=datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0),
        adopted_by_id=actor.id,
    ))
    previous = {key: getattr(ticket, key) for key in changes}
    db.add(AuditLog(actor_user_id=actor.id, actor_username=actor.username, actor_role=actor.role.code,
                    action="agent.triaged", resource_type="ticket", resource_id=str(ticket.id),
                    description=f"采纳 AI 工单建议 · {ticket.ticket_no}",
                    details={"previous": previous, "changes": changes}))
    # update_ticket commits the audit entry and field histories in the same transaction.
    return tickets.update_ticket(db, TicketUpdate(**changes), actor, ticket.id, via_guidance=True)
