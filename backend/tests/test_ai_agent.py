"""Offline HTTP tests. No request reaches a model or a configured FlowDesk DB."""
from datetime import datetime
from types import SimpleNamespace
import json
import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateTable

from app.api.deps import get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.main import app
from app.models import (AIUsageRecord, AuditLog, Category, GuidanceProposal, KnowledgeArticle, KnowledgeSource, Role,
                        Ticket, TicketComment, TicketHistory, User)
from app.services import ai_agent_service as service

BASE = "/api/v1/ai/agent/"
ASSIGN = {"ticket_id": 1, "assignee_id": 2}


@pytest.fixture
def agent(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with engine.begin() as conn:
        for model in [Role, User, Category, Ticket, TicketComment, TicketHistory, KnowledgeArticle, KnowledgeSource, AIUsageRecord, AuditLog, GuidanceProposal]:
            ddl = str(CreateTable(model.__table__).compile(dialect=engine.dialect))
            conn.execute(text(ddl.replace(" ON UPDATE CURRENT_TIMESTAMP", "")))
    with Session(engine) as db:
        db.add_all([Role(id=1, name="管理员", code="ADMIN"), Role(id=2, name="处理人", code="AGENT"),
                    Category(id=1, name="网络问题")])
        for i in range(1, 7):
            db.add(User(id=i, role_id=1 if i in (1, 6) else 2, username=f"user{i}", display_name=f"处理人{i}",
                        password_hash="unused", is_active=i != 5))
        for i, status, owner in [(1, "OPEN", None), (2, "ASSIGNED", 3), (3, "RESOLVED", 2), (4, "OPEN", None)]:
            db.add(Ticket(id=i, title=f"VPN 问题 {i}", description="内部描述", ticket_no=f"FD-20261218-{i:05d}",
                          category_id=1, creator_id=1, assignee_id=owner, status=status,
                          priority="HIGH" if i == 1 else "NORMAL", deleted_at=datetime.now() if i == 4 else None))
        for i, status in enumerate(["PUBLISHED", "DRAFT", "ARCHIVED"], 1):
            db.add(KnowledgeArticle(id=i, title=f"VPN {i}", summary="排查", content="检查网络", category_id=1,
                                    status=status, created_by=1, updated_by=1))
        db.commit()
    actor = SimpleNamespace(id=1, username="user1", role=SimpleNamespace(code="ADMIN"))

    def session():
        with Session(engine, autoflush=False, expire_on_commit=False) as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: actor)
    monkeypatch.setitem(app.dependency_overrides, get_db, session)
    monkeypatch.setattr(settings, "ai_enabled", True)
    monkeypatch.setattr(settings, "ai_api_key", SecretStr("placeholder"))
    monkeypatch.setattr(settings, "ai_api_base_url", "https://provider.invalid")
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: pytest.fail("unexpected remote request"))
    with TestClient(app) as client:
        yield client, actor, engine
    engine.dispose()


def prepare(client, change=ASSIGN):
    r = client.post(BASE+"preview", json=change)
    assert r.status_code == 200, r.text
    return {k: r.json()[k] for k in ("change", "expires", "signature")} | {"confirmed": True}


@pytest.mark.parametrize("role", ["AGENT", "USER"])
def test_only_admin(agent, role):
    client, actor, _ = agent
    body = prepare(client)
    actor.role.code = role
    for route, data in [("search", {"text": "工单"}), ("preview", ASSIGN), ("confirm", body)]:
        assert client.post(BASE+route, json=data).status_code == 403
    assert client.get(BASE+"candidates/1").status_code == 403


@pytest.mark.parametrize("question,ids", [("待分配工单", [1]), ("本周高优先级的网络工单", [1]),
                                            ("高优先级未解决工单", [1]), ("#4", []),
                                            ("查FD-20261218-00003", [3]), ("分配工单 #1", [1]),
                                            ("最近工单", [3, 2, 1]), ("不存在", [])])
def test_local_queries(agent, question, ids):
    client, _, engine = agent
    r = client.post(BASE+"search", json={"text": question})
    assert [row["id"] for row in r.json()["tickets"]] == ids
    assert "内部描述" not in r.text
    with Session(engine) as db:
        assert db.get(Ticket, 1).status == "OPEN"
        assert db.scalar(select(AIUsageRecord)) is None


def test_search_only_published(agent):
    r = agent[0].post(BASE+"search", json={"text": "知识库 VPN"})
    assert [a["id"] for a in r.json()["articles"]] == [1]


@pytest.mark.parametrize("valid", [True, False])
def test_model_only_produces_filters(agent, monkeypatch, valid):
    client, _, engine = agent
    def reply(url, **kwargs):
        assert kwargs["json"]["messages"][1]["content"] == "待分配工单"
        assert "内部描述" not in str(kwargs)
        obj = {"scope": "tickets", "status": "OPEN"} if valid else {"scope": "tickets", "assignee_id": 2}
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "choices": [{"message": {"content": json.dumps(obj)}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 5}})
    monkeypatch.setattr(httpx, "post", reply)
    r = client.post(BASE+"search", json={"text": "待分配工单", "remote": True}).json()
    assert r["receipt"]["total_tokens"] == 17 and r["total"] == 1
    with Session(engine) as db:
        record = db.scalar(select(AIUsageRecord))
        assert record.request_type == "AGENT_SEARCH" and record.fallback_used == (not valid)
        assert db.get(Ticket, 1).status == "OPEN"


def test_rank_preview_apply_replay(agent):
    client, _, engine = agent
    assert [p["id"] for p in client.get(BASE+"candidates/1").json()] == [2, 4, 3]
    approval = prepare(client)
    with Session(engine) as db:
        assert db.get(Ticket, 1).status == "OPEN" and not db.scalar(select(AuditLog))
    assert client.post(BASE+"confirm", json=approval).status_code == 200
    assert client.post(BASE+"confirm", json=approval).status_code == 409
    with Session(engine) as db:
        t = db.get(Ticket, 1)
        assert t.status == "ASSIGNED" and t.assignee_id == 2
        assert len(t.histories) == 2
        assert [log.action for log in db.scalars(select(AuditLog))] == ["agent.assigned"]


@pytest.mark.parametrize("scenario", ["expired", "actor", "forged", "edited", "disabled", "cancelled"])
def test_reject_changed_proposals(agent, monkeypatch, scenario):
    client, actor, engine = agent
    body = prepare(client)
    if scenario == "expired":
        monkeypatch.setattr(service, "time", SimpleNamespace(time=lambda: body["expires"]+1))
    elif scenario == "actor":
        actor.id = 6
    elif scenario == "forged":
        body["change"]["assignee_id"] = 4
    elif scenario == "cancelled":
        body["confirmed"] = False
    else:
        with Session(engine) as db:
            if scenario == "edited":
                db.get(Ticket, 1).title = "另一问题"
            else:
                db.get(User, 2).is_active = False
            db.commit()
    assert client.post(BASE+"confirm", json=body).status_code == (422 if scenario == "cancelled" else 409)
    with Session(engine) as db:
        assert not db.scalar(select(AuditLog)) and db.get(Ticket, 1).status == "OPEN"


def test_transitions_and_stale_after_reopening(agent):
    c, _, engine = agent
    assert c.post(BASE+"preview", json={"ticket_id": 1, "status": "CLOSED"}).status_code == 409
    assert c.post(BASE+"preview", json={**ASSIGN, "status": "RESOLVED"}).status_code == 422
    old = prepare(c, {"ticket_id": 3, "status": "CLOSED"})
    for target in ["IN_PROGRESS", "RESOLVED"]:
        body = prepare(c, {"ticket_id": 3, "status": target})
        assert c.post(BASE+"confirm", json=body).json()["status"] == target
    assert c.post(BASE+"confirm", json=old).status_code == 409
    with Session(engine) as db:
        assert db.get(Ticket, 3).status == "RESOLVED"
        assert len(db.scalars(select(AuditLog)).all()) == 2


def chat(client, question, context=None, **kwargs):
    response = client.post(BASE+"chat", json={"text": question, "context": context, **kwargs})
    assert response.status_code == 200, response.text
    return response.json()


def test_chat_refines_filters_and_starts_fresh(agent):
    c, _, _ = agent
    first = chat(c, "本周未解决的网络工单")
    assert first["total"] == 2
    high = chat(c, "只看高优先级的", first["context"])
    assert high["total"] == 1 and high["tickets"][0]["id"] == 1
    assert high["context"]["filters"] == {
        "scope": "tickets", "keyword": "网络", "priority": "HIGH", "status": "ACTIVE", "period": "week"}
    normal = chat(c, "换成普通的", high["context"])
    assert normal["tickets"][0]["id"] == 2
    all_levels = chat(c, "不限优先级", normal["context"])
    assert all_levels["total"] == 2
    new = chat(c, "最近工单", normal["context"])
    assert new["total"] == 3 and new["context"]["filters"]["priority"] is None


def test_chat_rank_reference_stays_bound_to_seen_ids(agent):
    c, _, engine = agent
    context = chat(c, "最近工单")["context"]
    assert context["ids"] == [3, 2, 1]
    with Session(engine) as db:
        db.add(Ticket(id=6, ticket_no="FD-20261218-00006", status="OPEN", creator_id=1,
                      title="新增", description="网络", category_id=1, priority="HIGH"))
        db.commit()
    second = chat(c, "把第二张分给谁合适", context)
    assert second["tickets"][0]["id"] == 2 and "处理人3" in second["answer"]
    third = chat(c, "下一张", second["context"])
    assert third["tickets"][0]["id"] == 1 and "处理人2" in third["answer"]
    assert chat(c, "上一张", third["context"])["tickets"][0]["id"] == 2
    assert chat(c, "返回列表", third["context"])["total"] == 4
    with Session(engine) as db:
        assert db.get(Ticket, 1).status == "OPEN"
        assert not db.scalar(select(AuditLog))


def test_chat_click_and_knowledge_reference(agent):
    c, _, engine = agent
    context = chat(c, "最近工单")["context"]
    context["focus"] = 2
    assert "处理人3" in chat(c, "这张谁负责", context)["answer"]
    related = chat(c, "这张有相关文章吗", context)
    assert related["scope"] == "knowledge" and related["total"] == 1
    article = chat(c, "查看第一篇", related["context"])
    assert article["articles"][0]["content"] == "检查网络"
    with Session(engine) as db:
        db.get(KnowledgeArticle, 1).status = "ARCHIVED"
        db.commit()
    assert c.post(BASE+"chat", json={"text":"恢复会话","resume":True,"context":article["context"]}).status_code == 409


@pytest.mark.parametrize("phrase", ["第五张", "上一张", "第1张和第2张", "第一篇"])
def test_invalid_reference_never_guesses(agent, phrase):
    c, _, _ = agent
    ctx = chat(c, "最近工单")["context"]
    assert c.post(BASE+"chat", json={"text": phrase, "context":ctx}).status_code == 422


def test_chat_resume_is_local_and_rechecks_access(agent):
    c, actor, engine = agent
    ctx = chat(c, "最近工单")["context"]
    with Session(engine) as db:
        db.get(Ticket, 2).deleted_at = datetime.now()
        db.commit()
    assert c.post(BASE+"chat", json={"text": "第二张", "context": ctx}).status_code == 404
    restored = chat(c, "恢复会话", ctx, remote=True, resume=True)
    assert restored["total"] == 2
    actor.role.code = "USER"
    assert c.post(BASE+"chat", json={"text":"最近工单","context":ctx}).status_code == 403


def test_chat_rejects_forged_context_or_overlong_history(agent):
    c, _, _ = agent
    ctx = chat(c, "最近工单")["context"]
    for invalid in [{"context":ctx | {"focus":73}}, {"context":ctx | {"change":ASSIGN}},
                    {"history":[{"question":"问题"}]*4}, {"confirmed":True}]:
        assert c.post(BASE+"chat", json={"text":"最近工单", **invalid}).status_code == 422


def test_model_followup_uses_only_explicit_bounded_context(agent, monkeypatch):
    c, _, engine = agent
    context = chat(c, "未解决网络工单")["context"]
    def reply(url, **kwargs):
        messages = kwargs["json"]["messages"]
        assert [m["content"] for m in messages[1:]] == ["VPN 怎么排查？", "第一步查网络，第二步查配置", "第二步怎么做？"]
        assert "内部描述" not in str(messages) and "处理人" not in str(messages[1:])
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "choices":[{"message":{"content":json.dumps({"scope":"tickets","intent":"advice","advice":"检查配置文件。"})}}],
            "usage":{"prompt_tokens":60,"completion_tokens":12}})
    monkeypatch.setattr(httpx,"post",reply)
    result = chat(c,"第二步怎么做？",context,remote=True,
                  history=[{"question":"VPN 怎么排查？","advice":"第一步查网络，第二步查配置"}])
    assert result["scope"] == "advice" and "检查配置" in result["answer"]
    assert result["context"] == context
    with Session(engine) as db:
        usage = db.scalar(select(AIUsageRecord))
        assert usage.request_type == "AGENT_CHAT" and usage.total_tokens == 72


def test_failed_model_retains_local_context(agent, monkeypatch):
    c, _, _ = agent
    def fail(*args, **kwargs):
        raise httpx.ReadTimeout("test")
    monkeypatch.setattr(httpx, "post", fail)
    ctx = chat(c, "未解决工单")["context"]
    answer = chat(c, "只看高优先级的", ctx, remote=True)
    assert answer["total"] == 1 and "TIMEOUT" in answer["engine"]
    assert answer["context"]["filters"]["status"] == "ACTIVE"


def test_empty_target_result_does_not_expand_on_restore(agent):
    c, _, _ = agent
    for text in ["#9999", "FD-20261218-09999"]:
        ctx = chat(c, text)["context"]
        assert chat(c, "恢复会话", ctx, resume=True)["total"] == 0
    ctx = chat(c, "#1")["context"]
    narrowed = chat(c, "只看低优先级的", ctx)
    assert narrowed["total"] == 0
    assert chat(c, "不限优先级", narrowed["context"])["context"]["ids"] == [1]
    assert c.post(BASE+"chat", json={"text": "#0"}).status_code == 422


GUIDE = "/api/v1/ai/assist/tickets/"


def guidance(client, tid=1, remote=False):
    response = client.post(GUIDE + str(tid), json={"remote": remote})
    assert response.status_code == 200, response.text
    return response.json()


def test_guidance_local_scoped_cases_and_draft(agent):
    client, _, engine = agent
    with Session(engine) as db:
        db.add(TicketComment(ticket_id=3, user_id=2, content="重新配置 VPN 后恢复"))
        db.add(TicketComment(ticket_id=3, user_id=1, content="提交者的补充"))
        db.add(Ticket(id=7, ticket_no="D7", title="VPN 问题", description="内部描述",
                      category_id=1, creator_id=1, status="CLOSED", assignee_id=2, deleted_at=datetime.now()))
        db.commit()
    result = guidance(client)
    assert result["engine"] == "LOCAL_RULES"
    assert [case["id"] for case in result["cases"]] == [3]
    assert result["cases"][0]["excerpt"] == "重新配置 VPN 后恢复"
    assert "网关地址" in result["solution"]
    assert "VPN 客户端版本" in result["reply_draft"] and not result["model_draft"]
    assert [a["id"] for a in result["knowledge_articles"]] == [1]
    with Session(engine) as db:
        assert not db.scalar(select(AIUsageRecord)) and not db.scalar(select(TicketHistory))
        assert not db.scalar(select(AuditLog)) and db.get(Ticket, 1).priority == "HIGH"


def test_guidance_scope_and_reassignment(agent):
    c, actor, engine = agent
    actor.role.code = "USER"
    assert c.post(GUIDE+"1", json={}).status_code == 403
    actor.id, actor.role.code = 3, "AGENT"
    assert c.post(GUIDE+"1", json={}).status_code == 404
    with Session(engine) as db:
        db.get(Ticket, 2).description = "紧急"
        db.commit()
    result = guidance(c, 2)
    assert not result["cases"]
    body = {**result["proposal"], "confirmed": True}
    with Session(engine) as db:
        db.get(Ticket, 2).assignee_id = 2
        db.commit()
    assert c.post(GUIDE+"2/adopt", json=body).status_code == 404


def test_guidance_confirm_fields_history_and_audit(agent):
    c, actor, engine = agent
    with Session(engine) as db:
        db.add(Category(id=2, name="账号安全"))
        db.get(Ticket, 2).title = "紧急 登录密码锁定"
        db.commit()
    actor.id, actor.username, actor.role.code = 3, "user3", "AGENT"
    proposal = guidance(c, 2)["proposal"]
    body = {**proposal, "confirmed": True}
    assert c.post(GUIDE+"2/adopt", json=body).status_code == 200
    assert c.post(GUIDE+"2/adopt", json=body).status_code == 409
    assert guidance(c, 2)["proposal"] is None
    with Session(engine) as db:
        t = db.get(Ticket, 2)
        assert (t.category_id, t.priority, t.status) == (2, "HIGH", "ASSIGNED")
        assert {h.field_name for h in db.scalars(select(TicketHistory))} == {"category_id", "priority"}
        audit = db.scalars(select(AuditLog)).one()
        assert audit.action == "agent.triaged" and audit.actor_user_id == 3
        assert "signature" not in str(audit.details)
        tracked = db.scalars(select(GuidanceProposal)).one()
        assert tracked.adopted_at is not None and tracked.proposal_digest != proposal["signature"]


@pytest.mark.parametrize("mode", ["cancel", "forged", "stale", "expired", "other_user", "extra"])
def test_guidance_rejects_invalid_approval(agent, mode, monkeypatch):
    c, actor, engine = agent
    body = {**guidance(c)["proposal"], "confirmed": True}
    if mode == "cancel":
        body["confirmed"] = False
    elif mode == "forged":
        body["priority"] = "LOW"
    elif mode == "stale":
        with Session(engine) as db:
            db.get(Ticket, 1).description = "新描述"
            db.commit()
    elif mode == "expired":
        monkeypatch.setattr("app.services.ticket_guidance.time.time", lambda: body["expires"] + 1)
    elif mode == "other_user":
        actor.id = 6
    else:
        body["status"] = "CLOSED"
    assert c.post(GUIDE+"1/adopt", json=body).status_code == (422 if mode in {"cancel", "extra"} else 409)
    with Session(engine) as db:
        assert db.get(Ticket, 1).priority == "HIGH" and not db.scalar(select(AuditLog))


def test_finished_tickets_remain_read_only(agent):
    c, _, engine = agent
    with Session(engine) as db:
        db.get(Ticket, 3).priority = "HIGH"
        db.commit()
    assert guidance(c, 3)["proposal"] is None
    with Session(engine) as db:
        db.get(Ticket, 3).status = "CLOSED"
        db.commit()
    result = guidance(c, 3)
    assert result["proposal"] is None and result["reply_draft"] == ""


@pytest.mark.parametrize("valid", [True, False])
def test_guidance_model_one_request_no_comment_or_history(agent, monkeypatch, valid):
    c, _, engine = agent
    with Session(engine) as db:
        db.add(TicketComment(ticket_id=3, user_id=2, content="内部备注"))
        db.commit()

    def respond(url, **kwargs):
        assert "内部备注" not in str(kwargs) and "VPN 问题 3" not in str(kwargs)
        obj = {"priority":"HIGH", "category_id":9123, "solution":"复测连接。", "reply_draft":"请检查网络。"} if valid else {}
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "choices":[{"message":{"content":json.dumps(obj)}}],
            "usage":{"prompt_tokens":40,"completion_tokens":13}})
    monkeypatch.setattr(httpx, "post", respond)
    result = guidance(c, remote=True)
    assert result["usage_receipt"]["total_tokens"] == 53
    assert result["model_draft"] is valid
    if valid:
        assert result["model_solution"] and result["solution"] == "复测连接。"
        assert result["reply_draft"] == "请检查网络。" and not result["proposal"]
    else:
        assert result["engine"] == "LOCAL_FALLBACK" and result["reply_draft"]
    with Session(engine) as db:
        assert db.scalars(select(AIUsageRecord)).one().fallback_used != valid


KB = "/api/v1/knowledge"
CAPTURE = KB + "/tickets/3/"


def draft_preview(c):
    result = c.post(CAPTURE+"preview", json={})
    assert result.status_code == 200, result.text
    d = result.json()
    return dict(stamp=d["stamp"], article=d["article"], checked=True)


def test_capture_lifecycle_private_source_review_and_metrics(agent):
    c, user, engine = agent
    user.role.code, user.id = "AGENT", 2
    with Session(engine) as db:
        db.add_all([TicketComment(ticket_id=3, user_id=2, content="修改 VPN 网关后已恢复"),
                    TicketComment(ticket_id=3, user_id=1, content="其他人留言")])
        db.commit()
    body = draft_preview(c)
    assert "修改 VPN 网关" in body["article"]["content"] and "其他人" not in str(body)
    saved = c.post(CAPTURE+"submit", json=body)
    assert saved.status_code == 201, saved.text
    assert c.post(CAPTURE+"submit", json=body).status_code == 409
    assert c.post(CAPTURE+"preview", json={}).json()["existing"] == saved.json()
    url = KB + "/" + str(saved.json()["article_id"])
    assert c.get(url).status_code == 404
    assert c.get(KB+"/capture/stats").status_code == 403
    assert c.get(KB+"?from_tickets=true").status_code == 403
    user.role.code, user.id = "ADMIN", 1
    d = c.get(url).json()
    assert d["source"]["ticket_id"] == 3 and d["source"]["revision"] == 1
    assert c.get(KB+"?from_tickets=true&status=DRAFT").json()["total"] == 1
    publish = dict(body["article"], status="PUBLISHED", revision=1)
    assert c.put(url, json=publish).status_code == 422
    publish["reviewed"] = True
    assert c.put(url, json=publish).status_code == 422
    publish["content"] = "重新配置网关后复测通过。"
    assert c.put(url, json=publish).status_code == 200
    assert c.put(url, json=publish).status_code == 409
    assert c.get(KB+"/capture/stats").json() == dict(generated=1, submitted=1, published=1, pending=0, adoption=100)
    user.role.code = "USER"
    assert "source" not in c.get(url).json()
    user.role.code = "ADMIN"
    assert c.put(url, json=dict(publish, status="ARCHIVED", revision=2)).status_code == 200
    assert c.get(KB+"/capture/stats").json()["published"] == 1
    with Session(engine) as db:
        events = db.scalars(select(AuditLog)).all()
        assert [a.action for a in events] == ["knowledge.generated","knowledge.submitted","knowledge.reviewed","knowledge.reviewed"]
        assert "网关" not in str([a.details for a in events])


@pytest.mark.parametrize("mode", ["user","wrong_agent","active","deleted","reopened","new_note","unchecked","forged","publish","duplicate","secret"])
def test_capture_protections(agent, mode):
    c, user, engine = agent
    body = draft_preview(c)
    if mode == "user":
        user.role.code = "USER"
        assert c.post(CAPTURE+"preview", json={}).status_code == 403
    elif mode == "wrong_agent":
        user.role.code, user.id = "AGENT", 3
        assert c.post(CAPTURE+"preview", json={}).status_code == 404
    elif mode in ("active","deleted"):
        assert c.post(KB+"/tickets/"+("1" if mode=="active" else "4")+"/preview",json={}).status_code in (404,409)
        return
    elif mode in ("new_note", "reopened"):
        with Session(engine) as db:
            if mode == "reopened":
                db.get(Ticket, 3).status = "IN_PROGRESS"
            else:
                db.add(TicketComment(ticket_id=3, user_id=2, content="新的结论"))
            db.commit()
    elif mode == "unchecked":
        body["checked"] = False
    elif mode == "forged":
        body["stamp"]["engine"] = "REMOTE_AI"
    elif mode == "publish":
        body["article"]["status"] = "PUBLISHED"
    elif mode == "duplicate":
        body["article"]["title"] = "VPN 1"
    else:
        body["article"]["content"] = "邮箱 user@example.org"
    assert c.post(CAPTURE+"submit", json=body).status_code in (403,404,409,422)
    with Session(engine) as db:
        assert db.scalar(select(KnowledgeSource)) is None
        assert len(db.scalars(select(KnowledgeArticle)).all()) == 3


@pytest.mark.parametrize("bad", [True,False])
def test_capture_redaction_consent_usage_and_model_fallback(agent, monkeypatch, bad):
    c, user, engine = agent
    with Session(engine) as db:
        db.get(Ticket,3).description = "VPN 网络 a@example.net，密码：demo-123，13812345678，10.12.30.40"
        db.add(TicketComment(ticket_id=3, user_id=2, content="https://company.local/a 更换网关"))
        db.commit()
    user.role.code, user.id = "AGENT",2
    first = c.post(CAPTURE+"preview",json={}).json()
    assert all(i["status"]=="PUBLISHED" for i in first["matches"])
    for value in ("example.net","demo-123","13812345678","10.12.30.40","company.local"):
        assert value not in str(first)
    assert c.post(CAPTURE+"preview", json={"remote":True}).status_code == 409

    def reply(url, **kw):
        assert json.loads(kw["json"]["messages"][1]["content"]) == first["source"]
        fields = {} if bad else dict(title="VPN 修复", summary="校验地址",problem="超时", cause="待核对",
                                    solution="检查地址 192.168.1.22", verification="重新测试", keywords=["VPN"])
        return httpx.Response(200, request=httpx.Request("POST",url), json={
            "choices":[{"message":{"content":json.dumps(fields)}}],"usage":{"total_tokens":72}})
    monkeypatch.setattr(httpx, "post", reply)
    result = c.post(CAPTURE+"preview",json={"remote":True,"stamp":first["stamp"]}).json()
    assert result["stamp"]["engine"] == ("LOCAL_FALLBACK" if bad else "REMOTE_AI")
    assert "192.168" not in str(result) and result["article"]["status"] == "DRAFT"
    with Session(engine) as db:
        usage = db.scalars(select(AIUsageRecord)).one()
        assert usage.request_type == "KNOWLEDGE_DRAFT" and usage.total_tokens == 72 and usage.fallback_used == bad


def test_capture_keeps_explicit_causes_and_verification(agent):
    c, _, engine = agent
    with Session(engine) as db:
        db.add(TicketComment(ticket_id=3, user_id=2, content="根因：地址错误。处理方法：更新配置。复测：连接成功。"))
        db.commit()
    text = draft_preview(c)["article"]["content"]
    assert "原因\n地址错误" in text and "验证结果\n连接成功" in text
    assert "更新配置" in text and "【待补充】" not in text


def test_capture_masks_raw_credentials_before_preview(agent):
    c, _, engine = agent
    with Session(engine) as db:
        db.get(Ticket, 3).description = "故障排查，密码 abcdefgh，token: not-a-key，ftp://server.local/path"
        db.commit()
    result = c.post(CAPTURE+"preview", json={}).json()
    assert result["source"]["description"].count("【已隐藏】") == 3
    assert all(item not in str(result) for item in ("abcdefgh","not-a-key","server.local"))


@pytest.mark.parametrize("title,strategy,apply,risk", [
    ("VPN 超时","SUGGEST",False,False), ("VPN 超时","CLASSIFY",True,False),
    ("VPN 超时","AUTO",True,False), ("紧急 VPN 断网","AUTO",False,True),
    ("不明错误","AUTO",False,False)])
def test_routing_preview(agent, title, strategy, apply, risk):
    c, actor, engine = agent
    url = "/api/v1/automation/rules/trial"
    data = dict(title=title, category_id=1, priority="NORMAL", conditions={"strategy":strategy})
    result = c.post(url,json=data).json()
    assert result["apply"] == apply and result["risk"] == risk
    if strategy=="AUTO" and apply:
        assert result["candidate"]["id"] == 2
    data["conditions"]["priority"]="HIGH"
    assert c.post(url,json=data).json()=={"matched":False}
    actor.role.code = "AGENT"
    assert c.post(url,json=data).status_code==403
    with Session(engine) as db:
        assert not db.scalar(select(AuditLog)) and not db.scalar(select(TicketHistory))


def test_cockpit_cohorts_permissions_and_csv(agent, monkeypatch):
    import csv
    from io import StringIO

    client, actor, engine = agent
    monkeypatch.setattr("app.services.ai_cockpit_service._utc_now_naive", lambda: datetime(2026, 12, 18, 16))
    current = datetime(2026, 12, 18, 10)
    older = datetime(2026, 12, 17, 10)
    base = "/api/v1/ai/admin/cockpit"

    with Session(engine) as db:
        db.add_all([
            GuidanceProposal(proposal_digest="a" * 64, created_at=current, adopted_at=current),
            GuidanceProposal(proposal_digest="b" * 64, created_at=current),
            GuidanceProposal(proposal_digest="c" * 64, created_at=older, adopted_at=current),
            KnowledgeSource(ticket_id=1, article_id=1, submitted_by=1, engine="LOCAL_RULES",
                            draft_digest="a" * 64, submitted_at=older, published_at=current),
            KnowledgeSource(ticket_id=2, article_id=2, submitted_by=1, engine="LOCAL_RULES",
                            draft_digest="b" * 64, submitted_at=current),
            KnowledgeSource(ticket_id=3, article_id=3, submitted_by=1, engine="LOCAL_RULES",
                            draft_digest="c" * 64, submitted_at=current, published_at=current),
            AIUsageRecord(model="demo", status="SUCCESS", usage_available=True, total_tokens=12,
                          estimated_cost="0.001", currency="CNY", created_at=current),
            AIUsageRecord(model="demo", status="FAILED", fallback_used=True, usage_available=True,
                          total_tokens=3, estimated_cost="0.002", currency="USD", created_at=current),
        ])
        for i, fields in enumerate([
            {"risk": False, "changes": {"category_id": 1}, "strategy": "CLASSIFY"},
            {"risk": False, "changes": {"category_id": 1, "assignee_id": 3}, "strategy": "AUTO"},
            {"risk": True, "changes": {}, "strategy": "AUTO"},
            {"risk": False, "changes": {}, "strategy": "SUGGEST"},
        ], 1):
            db.add(AuditLog(action="automation.routed", resource_type="ticket", resource_id=str(i),
                            description="不应导出的敏感详情", details=fields, created_at=current))
        for ticket_id in (2, 2, 3):
            db.add(AuditLog(action="knowledge.generated", resource_type="ticket", resource_id=str(ticket_id),
                            description="生成草稿", created_at=current))
        db.commit()

    report = client.get(base, params={"period": "today"}).json()
    assert report["guidance"] == dict(proposed=2, adopted=1, adoption=50)
    assert report["knowledge"] == dict(generated=2, submitted=2, published=1, pending=1, adoption=50)
    assert report["routing"] == dict(matched=4, classified=1, assigned=1, risk_review=1, manual=1)
    assert report["usage"]["total_tokens"] == 15 and report["usage"]["fallback_calls"] == 1
    assert report["costs"] == [{"currency": "CNY", "estimated_cost": 0.001},
                               {"currency": "USD", "estimated_cost": 0.002}]

    exported = client.get(base + "/export", params={"period": "today"})
    assert exported.headers["content-disposition"] == 'attachment; filename="flowdesk-ai-report-today-20261218.csv"'
    assert exported.content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(StringIO(exported.content.decode("utf-8-sig"))))
    assert ["工单建议", "采纳率（%）", "50.0"] in rows
    assert ["远程模型", "预估费用（USD）", "0.00200000"] in rows
    assert "敏感详情" not in exported.text and "VPN" not in exported.text
    assert client.get(base, params={"period": "invalid"}).status_code == 422
    for role in ("AGENT", "USER"):
        actor.role.code = role
        assert client.get(base).status_code == 403
        assert client.get(base + "/export").status_code == 403

def test_capture_captcha_heading_regression(agent):
    c, user, engine = agent

    user.role.code = "AGENT"
    user.id = 2

    with Session(engine) as db:
        db.add(TicketComment(
            ticket_id=3,
            user_id=2,
            content=(
                "原因：图片接口路由错误。\n\n"
                "解决步骤：修正接口并重新请求验证码。\n\n"
                "验证结果：图片正常显示。"
            )
        ))
        db.commit()

    body = draft_preview(c)

    assert (
        "重新请求验证码\n\n验证结果\n图片正常显示"
        in body["article"]["content"]
    )

    result = c.post(CAPTURE + "submit", json=body)

    assert result.status_code == 201, result.text


@pytest.mark.parametrize("secret", [
    "验证码：123456",
    "密码：Demo-secret-123",
    "密码：\nDemo-secret-123",
    "密码\nDemo-secret-123",
    "密码\n\nDemo-secret-123",
    "token: Bearer demo-token",
    "user@example.org",
    "10.20.30.40",
    "13812345678",
    "https://example.org/internal",
])
def test_capture_real_credentials_still_blocked(agent, secret):
    c, _, engine = agent

    # 模拟原始工单中包含敏感信息
    with Session(engine) as db:
        db.get(Ticket, 3).description = secret
        db.commit()

    # 验证生成草稿前能够正确脱敏
    preview = c.post(CAPTURE + "preview", json={})
    assert preview.status_code == 200

    data = preview.json()

    assert data["source"]["description"] == "【已隐藏】"

    # 模拟用户手动将敏感信息写回草稿
    body = {
        "stamp": data["stamp"],
        "article": data["article"],
        "checked": True,
    }

    body["article"]["content"] = secret

    # 验证后端仍然拒绝保存敏感信息
    result = c.post(CAPTURE + "submit", json=body)

    assert result.status_code == 422
    assert "联系方式、内部地址或凭据" in result.json()["detail"]

    
def test_cockpit_routing_details(agent, monkeypatch):
    client, actor, engine = agent

    now = datetime(2026, 12, 18, 16)
    current = datetime(2026, 12, 18, 10)

    monkeypatch.setattr(
        "app.services.ai_cockpit_service._utc_now_naive",
        lambda: now,
    )

    base = "/api/v1/ai/admin/cockpit"

    with Session(engine) as db:
        for ticket_id, details in [
            (1, {
                "strategy": "CLASSIFY",
                "risk": False,
                "changes": {"category_id": 1},
            }),
            (3, {
                "strategy": "AUTO",
                "risk": False,
                "changes": {
                    "category_id": 1,
                    "assignee_id": 3,
                },
            }),
            (2, {
                "strategy": "AUTO",
                "risk": True,
                "changes": {},
            }),
            (4, {
                "strategy": "SUGGEST",
                "risk": False,
                "changes": {},
            }),
        ]:
            db.add(AuditLog(
                action="automation.routed",
                resource_type="ticket",
                resource_id=str(ticket_id),
                description="智能分流测试",
                details=details,
                created_at=current,
            ))

        db.commit()

    report = client.get(
        base, params={"period": "today"}
    ).json()

    params = {
        "period": "today",
        "end_at": report["end_at"],
        "page": 1,
        "page_size": 2,
    }

    response = client.get(
        base + "/routing/details",
        params=params,
    )

    assert response.status_code == 200, response.text

    data = response.json()

    # 测试统计数量和分页
    assert data["total"] == 4
    assert len(data["items"]) == 2
    assert data["total_pages"] == 2

    # 测试各类筛选结果与驾驶舱一致
    for outcome in (
        "assigned", "classified", "risk_review", "manual"
    ):
        response = client.get(
            base + "/routing/details",
            params={**params, "outcome": outcome},
        )

        assert response.status_code == 200
        assert response.json()["total"] == report["routing"][outcome]

    # 测试历史分派负责人
    response = client.get(
        base + "/routing/details",
        params={**params, "outcome": "assigned"},
    )

    item = response.json()["items"][0]

    assert item["ticket_id"] == 3
    assert item["assignee_id"] == 3

    # 测试非管理员无法访问
    for role in ("AGENT", "USER"):
        actor.role.code = role

        assert client.get(
            base + "/routing/details",
            params=params,
        ).status_code == 403


# Append this test to backend/tests/test_ai_agent.py.
def test_guidance_proposal_detail_lifecycle(agent, monkeypatch):
    from datetime import timezone
    import time

    c, actor, engine = agent

    with Session(engine) as db:
        db.add(Category(id=2, name="账号安全"))
        db.get(Ticket, 2).title = "紧急 登录密码锁定"
        db.commit()

    actor.id, actor.username, actor.role.code = 3, "user3", "AGENT"

    # Fix the issue time to verify that identical proposals are deduplicated.
    issued_at = int(time.time())
    monkeypatch.setattr(
        "app.services.ticket_guidance.time.time", lambda: issued_at
    )
    proposal = guidance(c, 2)["proposal"]
    assert proposal is not None
    assert guidance(c, 2)["proposal"] == proposal

    with Session(engine) as db:
        tracked = db.scalars(select(GuidanceProposal)).one()
        assert tracked.ticket_id == 2
        assert tracked.generated_by_id == 3
        assert tracked.previous_values == {"category_id": 1, "priority": "NORMAL"}
        assert tracked.suggested_changes == {"category_id": 2, "priority": "HIGH"}
        assert tracked.expires_at == datetime.fromtimestamp(
            proposal["expires"], tz=timezone.utc
        ).replace(tzinfo=None)
        assert tracked.adopted_at is None
        assert tracked.adopted_by_id is None

    # Rejected adoption must not mark the suggestion as adopted.
    rejected = {**proposal, "priority": "LOW", "confirmed": True}
    assert c.post(GUIDE + "2/adopt", json=rejected).status_code == 409
    with Session(engine) as db:
        tracked = db.scalars(select(GuidanceProposal)).one()
        assert tracked.adopted_at is None
        assert tracked.adopted_by_id is None
        assert db.get(Ticket, 2).priority == "NORMAL"

    # A successful adoption updates the same record and preserves the snapshot.
    body = {**proposal, "confirmed": True}
    response = c.post(GUIDE + "2/adopt", json=body)
    assert response.status_code == 200, response.text
    assert c.post(GUIDE + "2/adopt", json=body).status_code == 409

    with Session(engine) as db:
        tracked = db.scalars(select(GuidanceProposal)).one()
        assert tracked.adopted_at is not None
        assert tracked.adopted_by_id == 3
        assert tracked.previous_values == {"category_id": 1, "priority": "NORMAL"}
        assert tracked.suggested_changes == {"category_id": 2, "priority": "HIGH"}
        ticket = db.get(Ticket, 2)
        assert (ticket.category_id, ticket.priority) == (2, "HIGH")

# Append this test to backend/tests/test_ai_agent.py.
def test_cockpit_guidance_details(agent, monkeypatch):
    from datetime import timedelta

    client, actor, engine = agent
    now = datetime(2026, 12, 18, 16)
    current = datetime(2026, 12, 18, 10)
    recent = now - timedelta(minutes=1)
    monkeypatch.setattr(
        "app.services.ai_cockpit_service._utc_now_naive", lambda: now
    )

    base = "/api/v1/ai/admin/cockpit"
    url = base + "/guidance/details"

    with Session(engine) as db:
        db.add(Category(id=2, name="账号问题"))
        db.add_all([
            # A new adopted proposal with a complete historical snapshot.
            GuidanceProposal(
                proposal_digest="a" * 64, created_at=current,
                adopted_at=current + timedelta(minutes=1),
                ticket_id=2, generated_by_id=3, adopted_by_id=3,
                previous_values={"category_id": 1, "priority": "NORMAL"},
                suggested_changes={"category_id": 2, "priority": "HIGH"},
                expires_at=current + timedelta(minutes=5),
            ),
            # Legacy adopted and unadopted records must not disappear.
            GuidanceProposal(
                proposal_digest="b" * 64, created_at=current,
                adopted_at=current,
            ),
            GuidanceProposal(proposal_digest="c" * 64, created_at=current),
            # Adopted after the report cutoff: unadopted in this snapshot.
            GuidanceProposal(
                proposal_digest="d" * 64, created_at=recent,
                adopted_at=now + timedelta(minutes=1),
                ticket_id=1, generated_by_id=1, adopted_by_id=1,
                previous_values={"category_id": 1, "priority": "HIGH"},
                suggested_changes={"priority": "NORMAL"},
                expires_at=recent + timedelta(minutes=5),
            ),
            # Expired and linked to a soft-deleted ticket.
            GuidanceProposal(
                proposal_digest="e" * 64, created_at=current,
                ticket_id=4, generated_by_id=1,
                previous_values={"category_id": 1, "priority": "NORMAL"},
                suggested_changes={"priority": "HIGH"},
                expires_at=current + timedelta(minutes=5),
            ),
            # Outside the cohort, although adoption was within the period.
            GuidanceProposal(
                proposal_digest="f" * 64,
                created_at=current - timedelta(days=1), adopted_at=current,
            ),
            # Created after the report cutoff.
            GuidanceProposal(
                proposal_digest="1" * 64,
                created_at=now + timedelta(minutes=1),
            ),
        ])
        db.commit()

    report_response = client.get(base, params={"period": "today"})
    assert report_response.status_code == 200, report_response.text
    report = report_response.json()
    assert report["guidance"] == {
        "proposed": 5, "adopted": 2, "adoption": 40.0,
    }
    params = {
        "period": "today",
        "start_at": report["start_at"],
        "end_at": report["end_at"],
        "page": 1,
        "page_size": 2,
    }

    response = client.get(url, params=params)
    assert response.status_code == 200, response.text
    first = response.json()
    assert first["total"] == report["guidance"]["proposed"]
    assert first["start_at"] == report["start_at"]
    assert first["end_at"] == report["end_at"]
    assert first["total_pages"] == 3
    assert len(first["items"]) == 2
    assert response.headers["cache-control"] == "no-store"

    for page, size in [(2, 2), (3, 1), (4, 0)]:
        response = client.get(url, params={**params, "page": page})
        assert response.status_code == 200, response.text
        assert len(response.json()["items"]) == size

    expected = {
        "adopted": report["guidance"]["adopted"],
        "unadopted": report["guidance"]["proposed"] - report["guidance"]["adopted"],
    }
    for outcome, total in expected.items():
        response = client.get(
            url, params={**params, "outcome": outcome, "page_size": 10}
        )
        assert response.status_code == 200, response.text
        assert response.json()["total"] == total
        assert all(item["outcome"] == outcome for item in response.json()["items"])

    response = client.get(url, params={**params, "page_size": 10})
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert len(items) == 5

    adopted = next(item for item in items if item["ticket_id"] == 2)
    assert adopted["legacy"] is False
    assert adopted["generated_by_id"] == adopted["adopted_by_id"] == 3
    assert adopted["generated_by_name"] == adopted["adopted_by_name"] == "处理人3"
    assert adopted["previous_values"] == {"category_id": 1, "priority": "NORMAL"}
    assert adopted["suggested_changes"] == {"category_id": 2, "priority": "HIGH"}
    assert adopted["previous_category_name"] == "网络问题"
    assert adopted["suggested_category_name"] == "账号问题"

    later = next(item for item in items if item["ticket_id"] == 1)
    assert later["outcome"] == "unadopted"
    assert later["adopted_at"] is None
    assert later["adopted_by_id"] is None
    assert later["adopted_by_name"] is None
    assert later["expired"] is False

    deleted = next(item for item in items if item["ticket_id"] == 4)
    assert deleted["outcome"] == "unadopted"
    assert deleted["expired"] is True
    assert deleted["legacy"] is False
    assert deleted["ticket_no"] is None and deleted["ticket_title"] is None

    legacy = [item for item in items if item["legacy"]]
    assert len(legacy) == 2
    assert {item["outcome"] for item in legacy} == {"adopted", "unadopted"}
    assert all(item["ticket_id"] is None for item in legacy)
    assert all(item["previous_values"] is None for item in legacy)
    assert all(item["suggested_changes"] is None for item in legacy)

    assert "proposal_digest" not in response.text
    assert "signature" not in response.text
    assert "内部描述" not in response.text

    assert client.get(url, params={**params, "page_size": 101}).status_code == 422
    assert client.get(url, params={**params, "outcome": "invalid"}).status_code == 422
    assert client.get(
        url, params={**params, "start_at": "2026-12-19T00:00:00"}
    ).status_code == 422

    for role in ("AGENT", "USER"):
        actor.role.code = role
        assert client.get(url, params=params).status_code == 403