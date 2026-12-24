"""Read-only dialogue. The browser supplies a bounded context, never an authorization."""
import re

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import User
from app.schemas.ai_agent import Filters
from app.schemas.ai_conversation import ChatQuestion, Context, ModelReply
from app.services import ai_agent_service as agent
from app.services.knowledge_service import find_article

ORDINAL = re.compile(r"第\s*([0-9]{1,3}|[一二两三四五六七八九十])\s*(?:张|条|篇|个|单|项|份|号|(?=$|[？?。，]))")
REFERENCE = re.compile(r"这张|那张|这篇|那篇|当前选中|这一条|当前工单|这条|它的|该工单|这个工单|下一[张条篇个]|上一[张条篇个]|最后一[张条篇个]")
OWNER = re.compile(r"分给谁|分配给谁|谁来处理|谁负责|处理人是谁|负责人是谁|推荐处理人|分配建议|为什么推荐")
FOLLOW = re.compile(r"^(?:只看|仅看|只要|只查|再看|再筛|其中|这些里面|这些|那就|换成|改为|改成|筛选|限定|那)|呢[?？]?$")
BACK = re.compile(r"^(?:返回|回到|恢复|查看)(?:刚才的|之前的|上一个|上一页|原来的|原)?(?:工单|文章|结果)?列表$")
CLEAR = {"priority": r"所有优先级|全部优先级|不限优先级|取消优先级筛选",
         "status": r"所有状态|全部状态|不限状态|取消状态筛选",
         "period": r"全部日期|不限日期|不限时间|所有日期",
         "keyword": r"清除关键词|不限关键词"}
CN = {c: i for i, c in enumerate("零一二三四五六七八九十")} | {"两": 2}


def describe(result):
    count = result["total"]
    kind = "张工单" if result["scope"] == "tickets" else "篇文章"
    return f"「{result['criteria']}」匹配 {count} {kind}。" + ("可以换个关键词或放宽筛选。" if not count else "")


def listing(db, filters, *, ids=(), numbers=(), category=None, focus=None, engine="本地解析", receipt=None):
    result = agent.retrieve(db, filters, engine, receipt, ids=ids, numbers=numbers, category_id=category)
    rows = result["tickets"] or result["articles"]
    visible = [item["id"] for item in rows]
    context = Context(filters=filters, ids=visible, category_id=category,
                      target_ids=list(ids), target_numbers=list(numbers),
                      focus=focus if focus in visible else next(iter(visible), None))
    return dict(**result, context=context, answer=describe(result))


def restore(db, ctx, *, back=False):
    if ctx.single and not back:
        return focus_item(db, ctx, ctx.focus)
    return listing(db, ctx.filters, category=ctx.category_id, focus=ctx.focus,
                   ids=ctx.target_ids, numbers=ctx.target_numbers)


def focus_item(db, ctx, item_id):
    result = dict(scope=ctx.filters.scope, engine="本地解析", receipt=None,
                  total=1, tickets=[], articles=[], criteria="当前工单")
    if ctx.filters.scope == "knowledge":
        article = find_article(db, item_id, admin=False)
        if not article:
            raise HTTPException(409, "该文章已下架或已删除，请重新检索。")
        result["articles"] = [dict(id=article.id, title=article.title, category=article.category.name,
                                   summary=article.summary, content=article.content)]
        result["criteria"] = "当前文章"
        result["answer"] = f"《{article.title}》：{article.summary}"
    else:
        item = agent.ticket_item(agent.get_ticket(db, item_id))
        result["tickets"] = [item]
        owner = f"负责人为{item['owner']}。" if item["owner"] else "暂无负责人。"
        result["answer"] = f"{item['number']} · {agent.STATUS[item['status']]}，{agent.PRIORITY[item['priority']]}。{owner}"
        if item["status"] == "OPEN":
            people = agent.candidates(db, item_id)
            if people:
                p = people[0]
                result["answer"] += f"建议分配给{p['name']}，目前在办 {p['active']} 单，同类已解决 {p['similar']} 单。尚未分配。"
            else:
                result["answer"] += "暂无启用的处理人。"
    result["context"] = ctx.model_copy(update={"focus": item_id, "single": True})
    return result


def reference(ctx, text, ordinal):
    if not ctx or not ctx.ids:
        raise HTTPException(422, "当前没有可引用的结果，请先查询工单或知识库。")
    if (ctx.filters.scope == "knowledge" and (re.search(r"工单|张", text) or OWNER.search(text))) or (
            ctx.filters.scope == "tickets" and re.search(r"第.+篇|这篇|下一篇|上一篇", text)):
        raise HTTPException(422, "引用的类型与当前列表不符，请先切换查询范围。")
    if ordinal:
        n = ordinal[1]
        pos = (int(n) if n.isdigit() else CN[n]) - 1
    elif "最后一" in text:
        pos = len(ctx.ids) - 1
    else:
        if not ctx.focus:
            raise HTTPException(422, "请先选中一个结果。")
        pos = ctx.ids.index(ctx.focus)
        if re.search(r"下一[张条篇个]", text):
            pos += 1
        elif re.search(r"上一[张条篇个]", text):
            pos -= 1
    if not 0 <= pos < len(ctx.ids):
        raise HTTPException(422, f"当前列表只展示了 {len(ctx.ids)} 条，请按列表序号选择。")
    return ctx.ids[pos]


def respond(db: Session, actor: User, question: ChatQuestion):
    text, ctx = question.text, question.context
    if question.resume or BACK.fullmatch(text):
        if not ctx:
            raise HTTPException(422, "当前没有可恢复的结果。")
        return restore(db, ctx, back=not question.resume)
    numbers = re.findall(r"FD-[0-9]{8}-[0-9]{5}(?![0-9])", text.upper())
    ids = [int(i) for i in agent.ID.findall(text)]
    if 0 in ids or len(ids) + len(numbers) > 8:
        raise HTTPException(422, "请提供有效的工单编号，一次最多查询 8 张。")
    if numbers or ids:
        return listing(db, Filters(scope="tickets"), numbers=numbers, ids=ids)

    matches = list(ORDINAL.finditer(text))
    if len(matches) > 1:
        raise HTTPException(422, "请一次选择一条结果。")
    if matches or REFERENCE.search(text) or OWNER.search(text) or text in ("当前负责人", "现在什么状态", "谁在处理"):
        item_id = reference(ctx, text, matches[0] if matches else None)
        if ctx.filters.scope == "tickets" and re.search(r"知识库|相关文章|相关方案", text):
            category = agent.get_ticket(db, item_id).category_id
            return listing(db, Filters(scope="knowledge"), category=category)
        return focus_item(db, ctx, item_id)

    if ctx and re.fullmatch(r"(?:这些|一共|总共|目前|现在|合计|总计|还有|有)*(?:多少|几)(?:张|条|个|篇|单)(?:工单|文章)?[?？]?", text):
        return restore(db, ctx, back=True)

    clear = [k for k, pattern in CLEAR.items() if re.search(pattern, text)]
    clean = text
    for key in clear:
        clean = re.sub(CLEAR[key], "", clean)
    clean = re.sub(r"^(?:只看|仅看|只要|只查|再看|再筛|其中|这些里面|这些|那就|换成|改为|改成|筛选|限定|那)[，,：: ]*", "", clean)
    clean = re.sub(r"呢[?？]?$", "", clean)
    follow = bool(clear or FOLLOW.search(text))
    engine, receipt = "本地解析", None
    parsed = None
    if follow and re.fullmatch(r"(高|普通|低)(?:的)?", clean):
        clean = clean.rstrip("的") + "优先级"
    if question.remote and not clear:
        parsed, engine, receipt = agent.interpret(db, actor, text, question)
        if isinstance(parsed, ModelReply):
            if parsed.intent == "advice":
                return dict(scope="advice", criteria="模型建议", engine="模型问答", receipt=receipt,
                            tickets=[], articles=[], total=0, answer=parsed.advice, context=ctx)
            follow = follow or parsed.intent == "refine"
            parsed = Filters.model_validate(parsed.model_dump(exclude={"intent", "advice"}))
        else:
            parsed = None  # apply the same local follow-up rules on provider errors

    filters = parsed or agent.local_filters(clean)
    category = None
    if ctx and follow:
        old = ctx.filters
        if old.scope == "knowledge" and not re.search("工单", text) and not (filters.status or filters.priority or filters.period):
            filters = Filters(scope="knowledge", keyword=filters.keyword or old.keyword)
            category = ctx.category_id
        elif old.scope == filters.scope == "tickets":
            changes = {k: v for k, v in filters.model_dump().items() if v}
            filters = old.model_copy(update=changes)
    for key in clear:
        setattr(filters, key, "" if key == "keyword" else None)
    retain_targets = ctx and follow and filters.scope == "tickets"
    return listing(db, filters, category=category, engine=engine, receipt=receipt,
                   ids=ctx.target_ids if retain_targets else (),
                   numbers=ctx.target_numbers if retain_targets else ())
