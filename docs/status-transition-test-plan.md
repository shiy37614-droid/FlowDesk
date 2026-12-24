# FlowDesk 工单状态流转专项测试标准

| 文档属性 | 内容 |
| --- | --- |
| 文档版本 | v1.0 |
| 对应 PRD | v1.4 |
| 对应数据库设计 | v1.5 |
| 修订日期 | 2026-12-16 |
| 测试范围 | 工单状态流转、角色权限、审计记录、事务一致性 |

## 1. 测试目标

验证 FlowDesk 的状态机规则在后端服务、HTTP API、数据库事务和前端操作入口之间保持一致。前端按钮是否显示不是权限证明；所有权限必须由后端重新验证。

本专项重点验证已解决工单重新打开：`RESOLVED → IN_PROGRESS`。

## 2. 状态流转基线

| 原状态 | 目标状态 | 允许角色 | 说明 |
| --- | --- | --- | --- |
| `OPEN` | `ASSIGNED` | `ADMIN` | 必须通过分配接口，同时设置 `assignee_id`。 |
| `ASSIGNED` | `IN_PROGRESS` | 当前负责人 `AGENT`、`ADMIN` | 开始处理。 |
| `IN_PROGRESS` | `RESOLVED` | 当前负责人 `AGENT`、`ADMIN` | 标记已解决。 |
| `RESOLVED` | `CLOSED` | 工单创建人 `USER`、`ADMIN` | 确认关闭。 |
| `RESOLVED` | `IN_PROGRESS` | 工单创建人 `USER`、`ADMIN` | 重新打开；保留原负责人。 |
| `CLOSED` | — | 无 | 终态，不允许重新打开。 |

### 2.1 角色边界

- `USER` 只能操作自己创建的工单；对自己的 `RESOLVED` 工单可以关闭或重新打开。
- `ADMIN` 可以执行表中定义的全部合法状态流转。
- `AGENT` 只能操作分配给自己的工单，且只能执行 `ASSIGNED → IN_PROGRESS`、`IN_PROGRESS → RESOLVED`；不能关闭工单，也不能发起重新打开。
- 任何角色都不能对已逻辑删除工单执行状态流转。

### 2.2 重新打开后的数据约束

1. `status` 从 `RESOLVED` 更新为 `IN_PROGRESS`。
2. 原 `assignee_id` 保持不变，不清空、不自动改派。
3. 新增一条 `ticket_histories` 记录：
   - `action_type = 'STATUS_CHANGE'`
   - `field_name = 'status'`
   - `old_value = 'RESOLVED'`
   - `new_value = 'IN_PROGRESS'`
4. 状态更新和历史记录必须在同一数据库事务中提交；任一步失败，二者整体回滚。
5. 不增加新的状态枚举值、数据库字段或专用历史 `action_type`。

## 3. 自动化服务单元测试

测试文件：`backend/tests/test_ticket_status_transitions.py`

| 测试 ID | 场景 | 预期结果 |
| --- | --- | --- |
| ST-UNIT-001 | 创建人 USER 重新打开自己创建的 RESOLVED 工单 | 成功；状态变为 IN_PROGRESS；负责人不变；写入正确 STATUS_CHANGE 历史；提交一次。 |
| ST-UNIT-002 | ADMIN 重新打开 RESOLVED 工单 | 成功；状态变为 IN_PROGRESS；写入正确历史。 |
| ST-UNIT-003 | 非创建人 USER 尝试重新打开 | 抛出权限异常；不修改状态、不写历史。 |
| ST-UNIT-004 | 当前负责人 AGENT 尝试重新打开 | 抛出权限异常；不修改状态、不写历史。 |
| ST-UNIT-005 | USER 尝试重新打开 CLOSED 工单 | 抛出非法状态流转异常；不修改状态、不写历史。 |
| ST-UNIT-006 | 对已删除或不存在的工单重新打开 | 按资源不可用处理；不写历史。查询必须排除 `deleted_at IS NOT NULL` 的工单。 |
| ST-UNIT-007 | 重新打开事务提交失败 | 工单状态和历史整体回滚。 |

执行命令（在 `backend/` 目录）：

```powershell
pytest tests/test_ticket_status_transitions.py -q
```

## 4. API 权限与状态码验收

接口：`PATCH /api/v1/tickets/{ticket_id}/status`

请求示例：

```json
{
  "status": "IN_PROGRESS"
}
```

| 测试 ID | 登录角色及工单归属 | 当前状态 | 请求目标 | 预期 HTTP 状态码 |
| --- | --- | --- | --- | --- |
| ST-API-001 | 工单创建人 USER | RESOLVED | IN_PROGRESS | `200` |
| ST-API-002 | ADMIN | RESOLVED | IN_PROGRESS | `200` |
| ST-API-003 | 非创建人 USER | RESOLVED | IN_PROGRESS | `403` |
| ST-API-004 | 当前负责人 AGENT | RESOLVED | IN_PROGRESS | `403` |
| ST-API-005 | 其他 AGENT | RESOLVED | IN_PROGRESS | `403` |
| ST-API-006 | 工单创建人 USER | CLOSED | IN_PROGRESS | `409` |
| ST-API-007 | 工单创建人 USER | RESOLVED | ASSIGNED | `409` |
| ST-API-008 | 任意已认证角色 | 已删除或不存在 | IN_PROGRESS | `404` |

API 验收还必须检查成功响应中的 `status` 为 `IN_PROGRESS`，且不得暴露密码哈希或内部文件存储路径。

## 5. MySQL 集成与事务测试

以下项目必须在独立 MySQL 测试数据库执行，不得在生产数据库或含有真实用户数据的开发库执行：

- 创建一张由 USER 创建、分配给 AGENT、状态为 `RESOLVED` 的工单。
- USER 创建人重新打开后，检查 `tickets.status` 为 `IN_PROGRESS`，`assignee_id` 与变更前完全一致。
- 检查 `ticket_histories` 只新增一条对应的 `STATUS_CHANGE`，且 `old_value`、`new_value` 正确。
- 非创建人 USER 和 AGENT 请求重新打开后，确认工单状态及历史记录均未改变。
- 令历史插入或事务提交失败，确认工单状态没有单独提交，历史记录也没有残留。
- 两个并发状态请求竞争同一工单时，确认服务使用 `SELECT ... FOR UPDATE`，在锁内重新读取并校验当前状态；不能基于过期状态重复执行同一转换。

## 6. 前端人工验收

1. 使用创建人 USER 登录，打开自己处于 `RESOLVED` 的工单，应显示“重新打开工单”。
2. 点击后应出现二次确认；取消操作不调用接口。
3. 确认后请求状态接口，成功时详情状态显示“处理中”，操作历史出现“已解决 → 处理中”。
4. 使用非创建人 USER 登录，不应显示重新打开入口；即使直接调用 API，后端也必须返回 `403`。
5. 使用当前负责人 AGENT 登录，不应显示重新打开入口；直接调用 API 仍应返回 `403`。
6. 使用 ADMIN 登录，可对有效 `RESOLVED` 工单重新打开。
7. 对 `CLOSED` 工单不显示重新打开入口；直接调用 API 应返回 `409`。
8. 重新打开后原负责人保持不变，原 AGENT 可以继续处理并再次标记为 `RESOLVED`。

## 7. 验收通过标准

- [ ] 专项服务单元测试全部通过。
- [ ] API 正向、越权、非法状态和已删除工单测试通过。
- [ ] 重新打开后原 `assignee_id` 不变。
- [ ] `STATUS_CHANGE` 历史值准确，且与工单状态在同一事务提交。
- [ ] 提交失败时状态与历史整体回滚。
- [ ] MySQL 并发状态竞争测试通过。
- [ ] USER、AGENT、ADMIN 三种角色的前端展示与后端权限一致。
- [ ] `CLOSED` 始终为终态。

只有保存了实际命令输出、API 响应或测试报告后，才能勾选对应验收项。源码中存在实现不等于测试已通过。

## 8. 本次代码快照验证记录

在本次审查环境中，基于上传的 FlowDesk 源码快照执行：

```powershell
pytest tests/test_ticket_status_transitions.py -q
# 7 passed

pytest tests/test_ticket_status_transitions.py tests/test_ticket_service.py -q
# 16 passed
```

以上结果仅证明新增服务单元测试及现有工单服务单元测试在本次隔离环境通过。它不代表用户本机环境、真实 MySQL 行锁并发、HTTP API 集成或浏览器端到端测试已通过；这些仍须按本文件第 4～6 节执行并保存证据。

## 9. 修订记录

| 版本 | 变更 |
| --- | --- |
| v1.0 | 首次建立状态流转专项测试标准；纳入已解决工单重新打开、角色权限、审计与事务一致性要求。 |
