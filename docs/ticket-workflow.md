# FlowDesk 工单业务流程设计

版本：V1.0 / 2026-12-24。状态与角色约束见 [PRD](PRD.md)、[角色权限](roles-permissions.md)。

## 1. 状态机

```mermaid
stateDiagram-v2
  [*] --> OPEN: USER 创建
  OPEN --> ASSIGNED: ADMIN 分配
  ASSIGNED --> IN_PROGRESS: 当前 AGENT / ADMIN
  IN_PROGRESS --> RESOLVED: 当前 AGENT / ADMIN
  RESOLVED --> IN_PROGRESS: 创建人 / ADMIN 重新打开
  RESOLVED --> CLOSED: 创建人 / ADMIN 确认关闭
  CLOSED --> [*]
```

OPEN 无负责人；其余状态须有负责人。重新打开保留负责人，开始处理与重新打开前验证其仍为启用 AGENT；不可用时由管理员处理账号，已解决工单仍可确认关闭。CLOSED 终态；转派只改变 ASSIGNED/IN_PROGRESS 的负责人，不改变状态。归档是独立的 deleted_at 标记而非第六个状态，ADMIN 可逻辑删除，重复删除返回成功且不重写时间或重复写历史/审计。

## 2. 业务操作与数据

| 操作 | 关键规则 / 结果 |
|---|---|
| 创建 | 分类有效；FD-UTC日期-五位流水；唯一约束与命名锁；删除编号不复用 |
| 编辑 | USER 本人 OPEN；ADMIN 非关闭有效单；字段白名单；expected 原值冲突 409 |
| 分配 / 转派 / 状态 | 锁定工单与相关账号；校验 expected 状态/负责人/workflow_revision；相关历史、审计、通知等按操作事务提交 |
| 评论 | 可见有效工单且非关闭；历史按 created_at/id 排序 |
| 催办 | USER 本人 OPEN/ASSIGNED/IN_PROGRESS；30 分钟冷却，转派不重置；通知当前启用负责人，否则通知启用 ADMIN |
| 内部协作 | ADMIN 或当前 AGENT；活动状态可写；正文不进入公共记录 |
| SLA | 依据策略与 UTC 计算首响/解决时限；预警、超时、升级通知去重；邮件启用后由 Outbox 处理 |
| 满意度 | 创建人对 RESOLVED/CLOSED 单次评价，重复拒绝 |
| AI / 自动化 | 建议与规则按权限及业务状态执行；AI 管理变更需显式确认；不绕过状态机 |

## 3. 附件与归档

上传允许 PNG/JPG/JPEG/PDF/TXT，最大 10 MiB，空文件拒绝；先校验并写临时文件，原子移动后记录元数据。独立删除先标记并提交数据库，再尽力清理磁盘；清理失败记日志，不重新显示。归档工单保留附件文件与元数据、评论及历史，普通附件访问返回不可访问；管理员归档视图只读。禁止物理删除工单或恢复归档。关闭状态的独立附件删除例外见 [权限设计](roles-permissions.md)。

## 4. 历史、并发与验证

CREATE、UPDATE、ASSIGN、STATUS_CHANGE、URGE、TICKET_DELETED 等事件记录业务变化；TICKET_DELETED 写入 UTC 秒精度时间，历史与审计一致。详情页提交工作流版本，避免状态/负责人绕回原值的过期确认；兼容旧客户端可省略快照但无相同保护。数据库异常时回滚业务与事务内记录，文件系统清理单独处理。

验收：L08-03 MySQL 并发 10 项、L08-04 三角色 API 174 项、L08-05 SLA/催办/满意度，及 [L08 最终报告](FlowDesk-L08.md)。
