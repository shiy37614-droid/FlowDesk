# FlowDesk 第 4 课 · 工单基本信息编辑与权限

上一小节已由用户本机确认：逻辑删除后工单不进入有效列表、普通用户无法访问、操作审计记录存在，归档只读提示文字排版修正。本课补齐普通编辑的后端权限、详情页操作和一致性保护。

## 1. 角色和字段边界

| 角色 | 普通编辑条件 | 可修改字段 |
| --- | --- | --- |
| USER | 自己创建、未删除、OPEN 且无负责人 | 标题、描述、分类、优先级 |
| AGENT | 不开放普通编辑 | 无 |
| ADMIN | 未删除且状态非 CLOSED | 标题、描述、分类 |

管理员优先级仍走原有专用调级操作（仅 OPEN、ASSIGNED、IN_PROGRESS）。状态、负责人、工单编号、创建人、删除字段均不能从普通 PATCH 修改。删除与关闭工单不会提供编辑入口。

AI 采纳与普通编辑是两条路径：已验证建议签名、当前权限及显式确认的 AI 采纳操作仍可更新进行中工单的分类、优先级，且 AGENT 必须是当前负责人。不能从普通 HTTP 请求传递内部采纳开关。

## 2. 并发与审计

详情页编辑表单提交实际变动字段以及打开表单时相应字段的原始值。例如：

```json
{
  "title": "更新后的标题",
  "expected": { "title": "原始标题" }
}
```

后端在事务内锁定工单并再次检查权限与状态；同一字段已被修改且不等于此次目标值时返回 409，拒绝整次修改，前端保留草稿。互不相干字段的更新不应冲突。同值重试不会重复写历史或审计。旧版接口请求省略 expected 仍可用，但不具有字段快照冲突保护。

实际变化的字段各自新增 UPDATE 工单历史；普通编辑的 ticket.updated 操作审计只记录变更字段名，不复制问题描述等全文。业务、历史、审计写入失败时一起回滚。AI 采纳沿用原有独立审计。

## 3. 代码阅读顺序

1. backend/app/schemas/ticket.py：请求字段白名单、原值校验。
2. backend/app/services/ticket_service.py：角色判断、行锁、条件校验、事务内记录。
3. backend/app/api/v1/tickets.py：HTTP 错误映射、请求元数据。
4. backend/app/services/ticket_guidance.py：受控采纳调用。
5. frontend/src/components/TicketEditPanel.vue、frontend/src/views/TicketDetailView.vue：按权限显示编辑操作、预填、校验、取消、保存和冲突提示。
6. backend/tests/test_ticket_editing.py、frontend/src/__tests__/TicketEditPanel.spec.ts：专项测试。

## 4. 本机操作

基于 L03 与归档排版修复后的源代码；不新增数据库迁移或依赖。先保留现有工作区修改并将 FlowDesk-L04.patch 下载至项目根目录。先单独执行检查，无错误才应用：

```powershell
git apply --check --ignore-space-change .\FlowDesk-L04.patch
git apply --ignore-space-change .\FlowDesk-L04.patch
cd backend
.\.venv\Scripts\python.exe -m pytest -q tests/test_ticket_editing.py tests/test_ai_agent.py
cd ..\frontend
npm run test:unit -- --run
npm run build
```

## 5. 浏览器验收

仅使用新建的临时工单，避免影响真实业务。

1. USER 创建工单，在详情点击“编辑工单”。检查预填内容，编辑四个字段并保存，确认显示新值与操作历史；尝试空白标题或描述，确保无法保存。取消编辑不写入。
2. ADMIN 分配该工单给 AGENT；USER 再打开详情，不再出现编辑按钮。AGENT 打开自己负责的工单也没有普通编辑按钮；如果已有 AI 建议采纳入口，确认原有流程仍可使用。
3. ADMIN 打开该有效工单，修改标题、描述、分类；优先级仍通过内部协作区专用操作。已关闭/已删除工单不显示编辑入口。
4. 用 ADMIN 同时打开两个标签页，在两个页面都开启编辑，分别修改同一字段。先保存 A，再保存 B；B 应提示变化冲突，保留草稿。选择“放弃草稿并刷新”后再编辑，不能无提示覆盖 A。
5. 在系统“操作审计”筛选“修改工单”，核对一次实际普通编辑对应一条记录。再查看工单操作历史，确认各字段变化可追溯。

## 6. 当前验收结果

- 后端相关回归：211 passed。
- 后端广泛回归：506 passed，1 deselected，1 warning；另外排除连接真实 MySQL 的 test_db.py、test_db_api.py、test_user_service.py。警告为已有 Starlette 测试客户端弃用提示。
- 前端：14 个测试文件，112 项测试通过；TypeScript 类型检查与生产构建通过。
- 测试使用独立 SQLite 与模拟前端 API，尚需上述真实浏览器验收、独立 MySQL 多会话行锁并发验证。不能把自动化通过当成生产验收完成。

## 7. 下一节

完成本课验收后检查同工单状态操作之间的并发竞争、工单编号取号与日期边界；再推进备份恢复、部署及完整验收。
