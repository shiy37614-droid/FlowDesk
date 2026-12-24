# FlowDesk 第 2 课 · 管理员逻辑删除与事务

对应路线图 G08、G09、G10 的第一小节；不是整个 G08～G10、I03、K07 的最终验收。

## 这一节达成什么

之前的项目已经有 tickets.deleted_at 字段、普通业务查询也过滤 deleted_at，但没有对应的工单删除入口。这次补齐：

- DELETE /api/v1/tickets/{ticket_id}，仅启用的 ADMIN 可以调用；成功或重复删除均返回 204 且无响应体。
- 不改工单编号、业务状态和负责人，不物理删除工单和任何子资源。
- 在事务内按工单主键进行 SELECT ... FOR UPDATE（故意不排除已删除行），读取最新标记。
- 首次删除将 UTC 秒精度时间写入 deleted_at，同时新增 TICKET_DELETED / deleted_at 工单历史、ticket.deleted 系统审计。历史新值为 ISO 8601 UTC 字符串；旧值为 SQL NULL。
- 如果历史或审计写入失败，回滚整笔事务。重复删除不修改原删除时间、不重复记录。
- 非管理员 403，未登录或停用管理员 401，不存在的工单对管理员返回 404，数据库异常返回 503。

这里保留现有数据库、模型、前端和工单状态机，不新增表，不改 SQL 初始化，也不改变其他业务接口的查询权限。

## 为什么加行锁

两个管理员同时删除时，如果都先读到 deleted_at 为 NULL、再分别写历史，会出现两条删除历史。锁住同一工单后第二位管理员必须等第一位提交，再读取最新的 deleted_at 并直接成功返回。必须在写入后释放锁，而不是在读到 NULL 时提前释放。

系统审计此处刻意采用同事务写入，而不是调用提交后的 best-effort 审计方法。逻辑删除如果发生却没有历史，就是业务一致性问题。失败时服务统一 rollback，用户重试也不会产生重复记录。

## 文件阅读顺序

1. backend/app/services/ticket_deletion.py：业务权限、锁、幂等与事务。
2. backend/app/api/v1/tickets.py：新增 DELETE 路由，依赖 require_roles("ADMIN")。
3. backend/tests/test_ticket_deletion.py：测试实际 API 响应及独立会话写入结果。
4. backend/tests/acceptance_first_run.py：新增 MySQL 双会话并发删除验收。

## 本机操作

补丁基于你本次上传的完整源码，而非旧 Git HEAD。保留原项目的未提交修改和本机配置，并把补丁下载到项目根目录上一层。从项目根目录执行：

```powershell
git status --short
git apply --check --ignore-space-change ../FlowDesk-L02.patch
```

确认检查通过和本地修改已备份，再执行：

```powershell
git apply --ignore-space-change ../FlowDesk-L02.patch
cd backend
.\.venv\Scripts\python.exe -m pytest -q tests/test_ticket_deletion.py
```

预期 13 passed。这组测试使用内存 SQLite 并注入测试数据库会话，不读写你本机 MySQL；仍需项目已有合法的运行配置以便应用模块完成导入。反馈测试汇总或完整报错即可，不提供 .env、密码或 Token。

**现阶段请勿用真实工单调用删除接口。** 下一节才加入管理员已删除列表、只读详情和历史子资源访问，届时再接前端确认与删除入口。现在正常列表详情包括管理员在内都只读取有效工单，已删除数据仍保留在数据库。

## 本轮验收

| 检查 | 本次结果 |
| --- | --- |
| 删除专项 SQLite API 与事务 | 13 项通过：角色限制、不存在、首次删除、幂等及原时间保持、历史与审计失败回滚、服务层防绕过、普通列表及详情/评论/历史/附件访问限制、修改及状态流转拒绝 |
| 广泛后端回归 | 461 项通过；不执行 test_db.py、test_db_api.py、test_user_service.py 和 test_schema_check.py 中的真实 MySQL 连接测试（当前环境没有 MySQL 服务） |
| MySQL 真正的行锁、并发和数据库结构 | 本轮未运行；已经补充专门的双会话并发验收代码 |
| 前端 | 本轮未修改或重新验收 |

环境：Python 3.12.16，按 requirements.txt 安装 Linux 依赖到临时目录，使用独立生成的测试 JWT 密钥、假数据库配置（本地地址）并禁用 SMTP 与远程 AI。保留现有 TestClient/httpx 弃用警告。SQLite 不支持 MySQL FOR UPDATE 的行锁语义，不能据此宣称 MySQL 并发测试通过。

MySQL 重现步骤仍参照第 1 课：专用全新空库 flowdesk_first_run_test，禁用邮件和远程 AI，按 README 完成建库后执行 python -m pytest -q tests/acceptance_first_run.py。现在该测试会在原首装及并发取号场景后增加双会话删除。注意它会保留测试数据，不能用于业务库，也不能对同一个已写入数据的测试库重复直接执行。

## 思考与下一步

请说明为什么删除时不能像普通查询一样使用 deleted_at IS NULL 过滤已经删除的数据。重点是理解幂等与锁内重查，而不是记住代码。

下一节完成 G08～G10 的管理员归档筛选、只读详情、评论和历史（附件读权限根据现行 PRD 核对），并专项检查所有扩展写接口不能修改已删除工单。然后接前端列表/详情的删除确认、归档提示，走完三角色验收。
