# FlowDesk 系统架构设计

版本：V1.0 / 2026-12-24；依据当前源码与 PRD v1.8。本文描述实际架构，不表示公网生产环境已验收。

## 1. 总体架构

```mermaid
flowchart LR
  U[USER / AGENT / ADMIN] --> V[Vue 3 + Pinia + Vue Router]
  V -->|REST /api/v1 + Bearer JWT| A[FastAPI 路由与依赖]
  A --> S[业务 Service]
  S --> D[(MySQL / InnoDB)]
  S --> F[私有附件目录]
  S --> Q[站内通知 / 邮件 Outbox]
  J[SLA Monitor / Email Worker] --> D
  J -->|启用时| M[SMTP]
  S -->|启用时| AI[兼容 AI 服务]
```

单体部署：开发模式 Vite 与 FastAPI 分开启动；生产模式由 FastAPI 提供 `frontend/dist` 静态资源及 SPA 路由，浏览器使用同源 `/api/v1`。外部 HTTPS 代理仅提供 `deploy/Caddyfile.example` 示例，实际公网证书、域名及服务监督待验收。当前不依赖 Redis、独立消息中间件或微服务。

## 2. 模块与职责

| 层 | 目录 | 职责 |
|---|---|---|
| 前端 | `frontend/src/{views,components,router,stores,api}` | 页面、导航守卫、认证状态、请求及业务交互；不作为最终权限边界 |
| API | `backend/app/api/v1`、`api/deps.py` | REST 路由、认证、角色检查、请求参数与响应 |
| Service | `backend/app/services` | 工单、归档、转派、催办、附件、内部协作、通知、SLA、知识库、AI、报表及事务 |
| Schema | `backend/app/schemas` | Pydantic 请求校验、响应白名单 |
| ORM | `backend/app/models`、`db` | 18 张业务表、会话及锁连接池 |
| 配置与部署 | `backend/app/core`、`scripts/production.py` | 环境配置、JWT、生产预检、静态资源、健康检查、任务与日志 |
| 数据维护 | `database/`、`backend/sql/`、`alembic/`、`scripts/backup_restore.py` | 基础结构、增量 SQL、附件迁移、独立备份恢复 |

## 3. 数据与一致性

7 张核心业务表：roles、users、categories、tickets、ticket_comments、ticket_histories、ticket_attachments。11 张扩展业务表：sla_policies、notifications、email_outbox、ticket_satisfactions、audit_logs、automation_rules、knowledge_articles、ai_usage_records、knowledge_sources、ai_guidance_proposals、ticket_staff_notes。另有 `alembic_version`，备份演练合计 19 张表。详见 [数据库设计](database-design.md)。

每次请求使用独立 SQLAlchemy Session；MySQL 会话时区设为 +00:00。编号使用单独有界连接池的命名锁与唯一约束；工单修改、状态、转派、删除等使用锁定读及事务；历史、审计、相关通知/邮件队列按具体操作在同一事务中写入。前端提交原值/工作流版本以检测过期确认，兼容旧请求不提供同等冲突保护。

附件内容不入库，使用随机 storage_key 和私有文件目录；上传临时文件原子移动，数据库失败尽力清理；独立附件删除先提交逻辑删除再清理磁盘，清理失败记录日志，不能恢复可见状态。工单归档保留附件内容但禁止普通附件接口访问。数据库与附件备份必须在同一停写窗口。

## 4. 安全与外部依赖

Argon2id 密码哈希，HS256 JWT，登录与每次鉴权检查账号状态；角色以 roles.code 判断。生产配置独立，限制 Host，同源请求，关闭 Swagger/OpenAPI，异常响应脱敏，安全响应头及 API 禁止缓存。附件类型/大小/内容校验与服务端权限检查；内部备注正文不进入公共历史。AI 建议与 Agent 操作必须遵守角色及显式确认规则；SMTP/远程 AI 默认可关闭。

## 5. 运行与运维

- `/health`：进程和版本；`/health/db`：数据库；`/health/ready`：生产资源及数据库就绪。
- Windows 本地部署流程、专用运行账号、任务计划与日志见 [L07](FlowDesk-L07.md)。SLA 与邮件任务按配置单次运行，不将任务计划等同于无人值守生产服务。
- [L06](FlowDesk-L06.md) 说明备份、清单、恢复目标保护；[L08](FlowDesk-L08.md) 记录最终演练证据与未关闭事项。
- 现有 V1.0 候选包仅调整版本元数据、文档及测试，不改变业务表或迁移。UTC 响应统一、外部 HTTPS、远程 AI/SMTP 等见 [遗留风险](known-issues.md)。
