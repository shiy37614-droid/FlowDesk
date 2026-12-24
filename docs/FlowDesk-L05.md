# FlowDesk 第 5 课 · 工单并发操作与数据一致性

上一节 L04 已由用户本机确认验收成功。本节不新增数据库字段或依赖，不修改已有工单数据。本节检查并发下的工单状态、分派、转派、删除、编辑、处理人员可用性与取号。

## 1. 为什么要做

- 工单行锁（SELECT FOR UPDATE）能够让同一工单写操作顺序执行，却不能单独证明用户点确认时看到的状态仍然有效。例如已解决工单经历重新打开、再次解决，最终状态和负责人都没变化，但旧确认不能直接关闭新的处理结果。
- 之前首次分派只检查角色，不检查账号启用状态；如果停用和分派同时发生，可能将工单分给已无法处理的账号。
- 普通首次分派、状态变更的系统审计原先在业务提交后单独记录，故障时可能缺少审计，且原状态曾来自锁外读。
- 创建工单时鉴权已占用一个业务连接；命名锁若再要求同一连接池提供连接，高并发可能耗尽连接池。取号失败时也应先结束业务事务再释放锁。

## 2. 实现与兼容

详情 GET 在同一查询中返回工单状态、负责人及 workflow_revision（最近一条状态/负责人历史 ID；无历史为字符串 "0"，不用秒精度 updated_at）。普通状态和转派请求提交相应快照：

```json
{
  "status": "CLOSED",
  "expected_status": "RESOLVED",
  "expected_assignee_id": 7,
  "expected_workflow_revision": "104"
}
```

服务端锁定工单后使用当前读核验，变化则 409。前端退出确认、刷新工单与历史，保留评论草稿；已打开的旧确认也不能覆盖状态循环后的新流程。非状态/负责人历史（例如标题编辑）不会改变版本。为兼容旧客户端，普通接口允许省略 expected_*，但省略原值/版本就不具有相应的过期确认保护。AI 签名确认沿用其更广的原有版本核验和独立审计。

分配、批量分配、转派、自动分派均锁定目标启用 AGENT；停用、降级账号在用户行锁内读取是否存在在办工单。已解决工单的负责人可以按原用户管理规则被停用/降级，但重新打开前须恢复其 AGENT 角色及启用状态，否则返回 409，明确提示用户。既不自动转派，也不放宽关闭工单规则。历史上已经存在的异常指派不会被自动更改。

首次分配及状态流转的普通业务、工单历史、审计、邮件队列一起提交；任意写入失败整笔回滚。对交叉锁竞争导致的 MySQL 死锁或等待超时，回滚并返回 503，而不是自动重放用户操作。

编号仍为 UTC 请求进入取号流程的日期加固定五位流水。使用与业务池分离的有界连接池（最多两个锁连接，池等待与 GET_LOCK 等待各 10 秒）；先提交或回滚，再 RELEASE_LOCK。获取/释放结果异常时丢弃该锁连接。查询仍包括逻辑删除工单，五位耗尽明确报错，次日新请求从 00001 开始；已成功提交过的编号不复用，失败回滚的未提交编号可重用。

## 3. 本机应用和普通测试

先备份工作区现有修改，基于 L04 成功验收后的源代码。下载补丁到项目根目录，先单独执行检查，成功后再应用：

```powershell
git apply --check --ignore-space-change .\FlowDesk-L05.patch
git apply --ignore-space-change .\FlowDesk-L05.patch
cd backend
.\.venv\Scripts\python.exe -m pytest -q tests/test_ticket_concurrency.py tests/test_ticket_workflow_api.py tests/test_ticket_status_transitions.py tests/test_ticket_reassignment.py tests/test_ai_agent.py
cd ..\frontend
npm run test:unit -- --run
npm run build
```

浏览器验收仅使用临时工单：

1. 管理员同时打开两个标签页，分别打开已解决工单的“确认关闭”和“重新打开工单”二次确认区。先执行其中一个，另一个再提交须提示状态变更并刷新，不得重复修改。
2. 再试同一工单先重新打开、再解决，回到原来的状态及负责人。此前仍开启的关闭确认须被拒绝（历史版本已不同）。
3. 两个管理员页面同时尝试首次分派或转派，后提交的过期操作不得覆盖前次成功的分派。检查历史和操作审计。
4. 管理员事先打开待分配工单的人员列表，另一管理员页面停用无在办工单的测试 AGENT；旧页面尝试选择该人分配应提示不可用并刷新人员列表。已有在办工单的 AGENT 不允许停用或降级。
5. 已解决且原负责人被停用或降级的临时工单，重开应明确提示恢复原账号；恢复后可重新打开，正常关单仍允许。

可选：在现有业务数据库中只读检查过去版本可能遗留的不可用负责人（不要直接改数据库，先在管理员界面核对处理）：

```sql
SELECT t.ticket_no, t.status, t.assignee_id
FROM tickets t
LEFT JOIN users u ON t.assignee_id = u.id
LEFT JOIN roles r ON u.role_id = r.id
WHERE t.deleted_at IS NULL
  AND t.status IN ('ASSIGNED', 'IN_PROGRESS')
  AND (u.id IS NULL OR u.is_active = 0 OR r.code IS NULL OR r.code <> 'AGENT');
```

## 4. 独立 MySQL 验收（本节完工的重要证据）

严禁在业务库执行多会话验收。可复用上一课的专用数据库 flowdesk_first_run_test（仅保留 L01 测试数据、无通知邮箱、无启用自动化规则），或新建 flowdesk_concurrency_test 独立库，依 README 首次初始化的 schema、seed、12 份增量 SQL、附件迁移及内部备注安装完成表结构。设置对应专用账号；无需创建管理员。测试代码自动生成仅供测试的唯一账号及工单以验证并发，不删除数据、不清库。每次运行保留本轮测试数据以便检查，不会写真实工单或调用远程 AI、SMTP。不要将测试库接入邮件/SLA 任务或正常应用。

在**新的 PowerShell 终端**中进入 backend，先明确选择专用测试库：

```powershell
$env:MYSQL_DATABASE = "flowdesk_first_run_test"
# 若使用新建独立库，替换为 flowdesk_concurrency_test
# 若配置了专用 MySQL 测试账号，请同时设置 MYSQL_USER、MYSQL_PASSWORD 等连接项
$env:SMTP_ENABLED = "false"
$env:AI_ENABLED = "false"
$env:FLOWDESK_RUN_CONCURRENCY_TEST = "1"
.\.venv\Scripts\python.exe -m scripts.check_schema
# 上一步必须成功，才能运行下方显式验收文件
.\.venv\Scripts\python.exe -m pytest -q tests/acceptance_concurrency.py
```

验证 10 个实际 MySQL 场景：
- 15 个会话先建立鉴权读快照、占住业务连接池，再同时取号，15 张工单均有唯一编号和创建历史。
- 首次分派竞争、关闭/重开竞争、转派/旧负责人解决竞争、删除/关闭竞争、重复删除。
- L04 同字段并发编辑；停用/分派、降级/分派、停用/重开竞争。若出现 MySQL 1213/1205，账号与工单至少一方合法提交、另一方失败回滚，最终不产生不可用的在办负责人。

仅显式指定文件才会运行，脚本还会检查环境开关、数据库名、实际连接的数据库、表结构、测试账号、邮箱和规则。执行完毕**关闭测试终端**，不得在这个终端启动正常 FlowDesk 服务。

## 5. 验收状态和限制

现有 L04 本机验收已完成。当前 L05 相关回归 148 passed（其中新增专项 29 项）；广泛后端回归 535 passed、1 deselected、2 warnings（另排除 test_db.py、test_db_api.py、test_user_service.py 的真实 MySQL 连线测试）。前端 14 个测试文件、116 项通过，TypeScript 类型检查和生产构建通过。两条警告均为 Starlette/FastAPI 弃用提示。用户首次在独立 MySQL 测试库 flowdesk_concurrency_test 中从空库安装，结构检查通过；实际执行 10 项 MySQL 多会话测试，**10 passed in 3.96s**，全部通过。L05 普通测试及页面人工验收也已由用户确认。此结果来自用户提供的 Windows 终端输出；不是当前辅助环境运行的结果。普通旧版调用可以省略快照，状态与转派以锁内合法性为最低保护；本版详情页会提交版本。交叉锁竞争可返回 503 需核对当前状态再操作；不宣称高负载无故障。本节未做生产压测。

下一节：数据备份和恢复演练（数据库与附件存储），之后是生产配置、启动部署、故障演练和正式验收。
