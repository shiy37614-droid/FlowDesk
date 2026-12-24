# FlowDesk 第 3 课 · 工单归档与只读业务闭环

本课紧接 L02。用户在 Windows 本机成功应用 L02 补丁，专项测试 **13 passed, 1 warning**。本课补齐管理员已删除工单列表、只读详情、评论/历史查看以及前端二次确认删除入口。

## 1. 权限边界与接口约定

工单删除不是新的业务状态，而是独立的 deleted_at 时间戳。被删除工单仍保留原来的 OPEN、ASSIGNED、IN_PROGRESS、RESOLVED 或 CLOSED 状态、编号与关联数据。

| 接口 | 默认行为 | 显式 archived=true |
| --- | --- | --- |
| GET /api/v1/tickets | 三角色各自范围的有效工单 | 仅 ADMIN，筛选已删除工单 |
| GET /api/v1/tickets/{id} | 有效工单详情 | 仅 ADMIN，只读已删除详情 |
| GET /api/v1/tickets/{id}/comments | 有效工单评论 | 仅 ADMIN，归档评论 |
| GET /api/v1/tickets/{id}/histories | 有效工单历史 | 仅 ADMIN，归档历史 |
| 附件、内部备注、导出 | 原有有效工单规则 | 不支持归档模式 |
| DELETE /api/v1/tickets/{id} | 仅 ADMIN；204，可重复调用 | 无需归档参数 |
| 其他写入 | 保持有效工单权限和状态机 | 不因为附加归档参数放宽权限 |

归档查询与普通查询是互斥的：管理员归档模式查询有效工单 ID 时也返回 404，非管理员请求归档查询返回 403。未登录仍返回 401。

附件和内部备注遵守当前 PRD 原规则，不随归档开放。管理员归档列表保留已有的搜索、分页、状态及优先级等筛选，不开放批量操作和 CSV 导出。没有工单恢复或物理删除功能。

## 2. 代码阅读顺序

- 后端：ticket_service.py 中 ticket_query_parts、list_tickets、get_ticket、list_ticket_comments，以及 ticket_history_service.py。默认 archived=False，且服务层验证归档权限。
- API：tickets.py 中四个读取路由显式传递归档参数；之前的写入路由无需放宽。
- 前端：TicketListPanel.vue 添加管理员工单范围选择；TicketDetailView.vue 在管理员详情提供二次确认，DELETE 成功后跳到 ?archived=true，隐藏写操作与附件区；若导航异常，当前页面仍锁定为只读，可返回归档列表。
- 测试：test_ticket_deletion.py 扩充读取与隔离验证；TicketList.spec.ts、TicketDetailWorkflow.spec.ts 验证归档 UI、二次确认、重复提交与重试。

本课不需要迁移数据库，不修改本机配置，不引入新依赖，不改历史数据。

## 3. 本机应用与自动化验收

补丁基于 L02 已应用后的源码；用户的补丁放在项目根目录。新补丁也下载到根目录。从项目根目录执行：

```powershell
git apply --check --ignore-space-change .\FlowDesk-L03.patch
git apply --ignore-space-change .\FlowDesk-L03.patch
cd backend
.\.venv\Scripts\python.exe -m pytest -q tests/test_ticket_deletion.py
cd ..\frontend
npm run test:unit -- --run
npm run build
```

先单独执行 check，确认无错误且原有未提交修改已备份，再 apply。不要 reset 或 clean 当前工作区。

## 4. 浏览器人工验收（只用明确创建的临时测试工单）

1. USER 创建一张标题含“归档测试”的工单；记录工单编号。
2. ADMIN 登录，在“工单管理”打开该工单，点击“删除工单”，取消确认。核对仍能正常查看。
3. 再确认删除，确保自动进入“已删除工单 · 只读”的详情，删除时间与历史可见，评论表单、附件、内部协作、AI 建议及状态操作均隐藏。
4. 点击返回，在“工单范围”选择“已删除工单（只读）”。核对该工单出现，删除时间可见，不能批量操作；切回有效工单后该工单消失。
5. USER 和 AGENT 登录确认各自列表不展示该工单，也没有已删除筛选；直接访问原详情链接得到无权限/不存在状态。
6. 在 ADMIN 系统操作审计使用“逻辑删除工单”筛选，核对动作存在。不要对真实工单试验；不能恢复已删除数据。

## 5. 本轮验收与限制

- 后端删除及归档专项：30 passed。验证普通与归档列表/详情隔离、评论和历史、权限、写操作、附件访问与保留、内部协作、批量、AI、知识捕获、满意度等。
- 广泛后端回归：478 passed，1 deselected（另排除 test_db.py、test_db_api.py、test_user_service.py 的真实 MySQL 连接用例）。
- 前端：13 个测试文件、98 项通过；类型检查和生产构建均通过。前端测试是组件/API 模拟，不等于真实浏览器联调。
- MySQL 实际行锁与并发删除仍需执行独立空库验收测试（见 L02）；当前执行环境无 MySQL 服务，真实连接相关测试隔离执行，不在业务库中运行。
- 浏览器实测由第 4 节验收补证据。核心接口与前端归档闭环已实现，项目尚未完成整体生产验收。

## 6. 下一小节

核对 PRD 与现有代码的工单基本信息编辑范围（尤其 AGENT 手动编辑和 AI 建议采纳），完成用户和管理员的编辑入口、字段白名单及权限回归。随后检查同单并发、取号边界及部署准备。
