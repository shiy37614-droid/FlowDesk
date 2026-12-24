"""服务端 CSV：与列表共享筛选和权限，只返回明确允许的公开字段。"""
import csv
import io
import re
from datetime import timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.models import Category, Ticket, User
from app.schemas.ticket_export import TicketExportRequest
from app.services.ticket_service import ticket_query_parts

EXPORT_LIMIT = 10000
EXPORT_MAX_BYTES = 30 * 1024 * 1024
STATUS = {"OPEN": "待处理", "ASSIGNED": "已分配", "IN_PROGRESS": "处理中",
          "RESOLVED": "已解决", "CLOSED": "已关闭"}
PRIORITY = {"LOW": "低", "NORMAL": "普通", "HIGH": "高"}
HEADERS = {
    "ticket_no": "工单编号", "title": "工单标题", "description": "问题描述",
    "status": "工单状态", "priority": "优先级", "category": "分类名称",
    "creator": "创建人", "assignee": "负责人", "created_at": "创建时间 (UTC)",
    "updated_at": "更新时间 (UTC)",
}


class ExportTooLarge(Exception):
    pass


def _cell(value):
    value = "" if value is None else str(value)
    # 引号处理交给 csv.writer；危险前缀（含前导空白及全角符号）按文本保存。
    if re.match(r"^[\s\ufeff]*[=+\-@＝＋－＠]", value) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def build_ticket_csv(db: Session, user: User, request: TicketExportRequest) -> tuple[bytes, int]:
    filters = request.model_dump(exclude={"fields"})
    for name in ("created_from", "created_before"):
        if filters[name] is not None:
            filters[name] = filters[name].astimezone(timezone.utc).replace(tzinfo=None)
    conditions, order = ticket_query_parts(user, **filters)
    creator, assignee = aliased(User), aliased(User)
    columns = {
        "ticket_no": Ticket.ticket_no, "title": Ticket.title, "description": Ticket.description,
        "status": Ticket.status, "priority": Ticket.priority, "category": Category.name,
        "creator": creator.display_name, "assignee": assignee.display_name,
        "created_at": Ticket.created_at, "updated_at": Ticket.updated_at,
    }
    statement = (
        select(*(columns[field].label(field) for field in request.fields))
        .select_from(Ticket)
        .outerjoin(Category, Category.id == Ticket.category_id)
        .outerjoin(creator, creator.id == Ticket.creator_id)
        .outerjoin(assignee, assignee.id == Ticket.assignee_id)
        .where(*conditions).order_by(*order).limit(EXPORT_LIMIT + 1)
    )
    # 一次查询避免逐页导出时遗漏或重复；超过限制拒绝而不是静默截断。
    output = io.BytesIO()
    output.write(b"\xef\xbb\xbf")
    line = io.StringIO(newline="")
    writer = csv.writer(line, quoting=csv.QUOTE_ALL, lineterminator="\r\n")

    def write(values):
        writer.writerow([_cell(v) for v in values])
        output.write(line.getvalue().encode("utf-8"))
        line.seek(0)
        line.truncate(0)
        if output.tell() > EXPORT_MAX_BYTES:
            raise ExportTooLarge("导出文件超过 30 MiB，请缩小筛选范围或取消问题描述字段。")

    write(HEADERS[f] for f in request.fields)
    count = 0
    with db.execute(statement.execution_options(yield_per=200)) as rows:
        for count, row in enumerate(rows, 1):
            if count > EXPORT_LIMIT:
                raise ExportTooLarge("符合条件的工单超过 10000 张，请缩小筛选范围。")
            values = []
            for field, value in zip(request.fields, row):
                if field == "status":
                    value = STATUS.get(value, value)
                elif field == "priority":
                    value = PRIORITY.get(value, value)
                elif field == "assignee" and value is None:
                    value = "未分配"
                elif field in {"created_at", "updated_at"} and value is not None:
                    value = value.strftime("%Y-%m-%d %H:%M:%S")
                values.append(value)
            write(values)
    return output.getvalue(), count
