# FlowDesk 工单管理系统 · V1.0.0

FlowDesk 是一套面向团队 IT 服务管理场景的工单系统，提供工单受理、分派、处理、SLA 监控、通知、Agent 绩效、客户满意度与操作审计等功能。

## 本轮更新与课程

最新：[L08 最终验收报告](docs/FlowDesk-L08.md)（V1.0.0 候选封存）。本地生产验收及核心业务已有测试依据；最新 L08-09 真实恢复 19 张表、468 行、3 份附件，脚本一致性校验通过，四项收尾待确认。P0-22 UTC 序列化、真实 SMTP/远程 AI、外部 HTTPS 等仍有遗留项，见 [风险清单](docs/known-issues.md)。本次更新不涉及数据库迁移。已有项目请按 [增量更新与封存指南](docs/release-guide.md) 操作。

首次生产部署先阅读 L07 的完整步骤；不要将开发启动命令、root 或 L06 恢复账号用于生产。

从 [第 1 课 · 从空库到关单](docs/FlowDesk-L01.md) 查看测试结果、改动范围、复习题和下一步。已有完整数据库的项目本轮不需要新增表或重跑 SQL。保留本机配置和附件，先在独立分支核对补丁。已有管理员时跳过首次初始化。

## 功能模块

- **UI 2.12 AI 驾驶舱** 在 AI 管理中查看工单建议采纳、知识沉淀、智能分流与模型用量，并导出汇总 CSV。参见 [数据库迁移与验收](docs/ai-cockpit.md)。
- **UI 2.11 智能分流** 在自动化规则中试算新工单的分类、风险和分派。参见 [配置及验收](docs/smart-routing.md)。

- **账号与权限**：登录、注册、管理员用户管理，以及 ADMIN、AGENT、USER 角色权限控制。
- **工单管理**：创建工单、分类与优先级、负责人分派、状态流转、评论、附件和操作历史。
- **数据仪表盘**：工单总览、状态与优先级分布、趋势、解决效率和待处理积压。
- **SLA 管理**：按优先级配置首次响应与首次解决目标，查看 SLA 预警。
- **消息通知**：站内通知、未读状态和手动 SLA 扫描。
- **邮件通知**：个人通知邮箱、SMTP 状态、测试邮件和邮件队列。
- **Agent 绩效**：团队与个人绩效、工作量、SLA 表现和综合评分。
- **客户满意度**：工单完成后的星级评价、汇总统计和记录导出。
- **操作审计**：记录重要业务操作，支持筛选和 CSV 导出。
- **知识库**：按分类及关键词检索文章；管理员维护草稿、发布与归档，普通用户创建工单时可直接查找已发布的解决方案。
- **智能工单助手**：辅助推荐工单分类、优先级、关键词、排查步骤及相关知识库文章；默认使用本地规则分析，可选接入 DeepSeek API（OpenAI-compatible Chat Completions）。详见 `docs/ai-assistant.md`。
- **AI 智能知识沉淀 UI 2.10** 从已解决或已关闭工单整理知识草稿，在知识库审核发布、核查来源和查看采纳率。升级前先阅读 [知识沉淀迁移与验收](docs/ai-cockpit.md)。
- **AI 处理建议 UI 2.9** 在详情页提供解决方案、相似案例、可编辑的回复草稿和分类优先级采纳。详见 [升级与验收](docs/ticket-guidance.md)。
- **AI 工单助手 UI 2.8** 支持连续筛选、引用列表序号、切换会话和可选模型问答，工单变更需预览并确认。升级与验收见 [多轮对话与上下文记忆](docs/ai-conversation.md)。
- **AI 管理中心**：管理员查看远程模型调用次数、Token、缓存命中、费用估算、调用成功率、最近调用记录及 DeepSeek 账户余额。详见 `docs/ai-management.md`。

## 技术栈

| 层级 | 技术 |
| --- | --- |
| 前端 | Vue 3、TypeScript、Vite、Vue Router、Pinia、Axios |
| 后端 | Python、FastAPI、SQLAlchemy、Pydantic Settings |
| 数据库 | MySQL 8.0.16+ |
| 认证 | JWT |
| 邮件 | SMTP |

## 项目结构

```text
FlowDesk/
├─ backend/
│  ├─ app/
│  │  ├─ api/v1/       # REST API 路由
│  │  ├─ core/         # 配置与安全
│  │  ├─ db/           # 数据库会话
│  │  ├─ jobs/         # 后台任务
│  │  ├─ models/       # SQLAlchemy 模型
│  │  ├─ schemas/      # API 数据结构
│  │  └─ services/     # 业务逻辑
│  ├─ scripts/         # 邮件与 SLA 任务脚本
│  ├─ sql/             # 增量数据库迁移
│  ├─ tests/           # 后端测试
│  ├─ .env.example     # 环境变量模板
│  └─ requirements.txt
├─ database/
│  ├─ schema.sql       # 基础表结构
│  └─ seed.sql         # 初始角色与分类
├─ docs/               # 产品、架构、数据库和流程文档
└─ frontend/
   ├─ src/
   │  ├─ api/          # API 客户端
   │  ├─ assets/       # 全局样式与资源
   │  ├─ components/   # 通用组件
   │  ├─ layouts/      # 页面布局
   │  ├─ router/       # 路由与权限守卫
   │  ├─ stores/       # Pinia 状态
   │  └─ views/        # 页面
   └─ package.json
```

## 环境要求

- Windows 10/11（以下命令以 PowerShell 为例）
- Python 3.11 或更高版本
- Node.js 22.18+ 或 24.12+
- MySQL 8.0.16 或更高版本

## 首次初始化

以下以全新的开发库 `flowdesk` 为例，数据库名称要与后端配置一致。请为应用配置该库的专用账号。仅当库为空时执行本节。已有数据库请先按 [AI 建议明细升级说明](docs/ai-cockpit.md) 检查结构，避免重跑初始化。

### 1. 创建数据库

在 MySQL 中创建项目数据库：

```sql
CREATE DATABASE flowdesk
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;
```

在同一 MySQL 客户端中选中刚创建的库，再按顺序执行基础结构和初始数据：

```sql
USE flowdesk;
SOURCE E:/FlowDesk/database/schema.sql;
SOURCE E:/FlowDesk/database/seed.sql;
```

### 2. 应用功能表迁移

基础表创建完成后，根据当前数据库实际结构，依次检查并应用以下迁移：

```text
backend/sql/20261216_create_sla_policies.sql
backend/sql/20261216_create_notifications.sql
backend/sql/20261216_add_user_management.sql
backend/sql/20261216_add_email_notifications.sql
backend/sql/20261216_create_ticket_satisfactions.sql
backend/sql/20261217_create_audit_logs.sql
backend/sql/20261217_create_knowledge_articles.sql
backend/sql/20261217_create_automation_rules.sql
backend/sql/20261217_create_ai_usage_records.sql
backend/sql/20261218_create_knowledge_sources.sql
backend/sql/20261218_create_ai_guidance_proposals.sql
backend/sql/20261219_add_ai_guidance_proposal_details.sql
```

最后两步分别创建 AI 建议基础表、添加 6 个明细字段及工单索引。最后的 ALTER 只能执行一次。执行前请确认所选库和备份。

### 3. 全新安装时检查附件表

基础 schema 不包含附件表。新建数据库时，安装后端依赖并配置好数据库连接后，先执行 `SHOW TABLES LIKE 'ticket_attachments';`。只有缺少此表且尚未应用该迁移时，才在 backend 目录执行 `.\.venv\Scripts\python.exe -m alembic upgrade 04361f1587f7`。已有附件表的项目跳过此步骤。UI 2.9 本身不需要数据库迁移。

## 知识库升级（已有 UI 2.1 项目）

已有数据库仅需备份后执行新增 SQL，不要重新运行基础 schema 或之前的迁移。

PowerShell 中进入 MySQL 客户端：

```powershell
mysql -u root -p
```

在 MySQL 客户端中选择 backend/.env 的 MYSQL_DATABASE 对应数据库后执行：

```sql
USE flowdesk;
SOURCE E:/FlowDesk/backend/sql/20261217_create_knowledge_articles.sql;
SHOW TABLES LIKE 'knowledge_articles';
```

迁移只新增文章表，保留全部已有工单。启动后以 ADMIN 登录，进入「知识库」，创建并发布一篇文章；AGENT、USER 只可读取已发布文章，不能修改。草稿和归档文章不公开，管理员仍可编辑并重新发布。正文按纯文本显示，支持换行，不解析 HTML。文章列表、详情和写入均要求登录，写入仅限 ADMIN；创建和更新记录进入操作审计（沿用已有审计的尽力写入机制）。首次升级后知识库为空，不会自动添加示例文章。

普通用户在创建工单时可通过「查找相关方案」按标题及已选分类查找文章，不会清空正在填写的表单。知识库使用关键词包含匹配，不是 AI 语义检索。

## 后端启动

在 `E:\FlowDesk\backend` 下执行：

```powershell
# 创建并启用虚拟环境（首次部署）
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 安装依赖
python -m pip install -r requirements.txt

# 创建本地配置文件（首次部署）
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

编辑 `backend/.env`，至少配置：

- `MYSQL_HOST`、`MYSQL_PORT`、`MYSQL_USER`、`MYSQL_PASSWORD`、`MYSQL_DATABASE`
- `JWT_SECRET_KEY`：使用随机且足够长的密钥，不要使用示例值
- SMTP 暂时不使用时保持 `SMTP_ENABLED=false`；启用邮件通知时再填写 SMTP 主机、端口、邮箱账号和邮箱授权码。

生成 JWT 密钥示例：

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

完成上面的 SQL 和附件表迁移后，确认数据库和备份，在 backend 目录添加[内部协作](docs/ticket-staff.md)表。新装或从上一节升级都需要此步骤，已存在时只核对结构。

```powershell
python -m scripts.install_staff_notes
```

然后在 backend 目录执行只读检查。它会核对 ORM 要求的表和列名，以及 AI 建议表的主键和索引。通过后再启动 API。

```powershell
python -m scripts.check_schema
```

### 首次创建管理员

仅在新系统缺少管理员时执行。在 backend 目录核对上一步检查的数据库，使用本机虚拟环境运行下列命令。请把示例登录名换成自己的，按提示输入两遍密码。用户名会转为小写，限 3～50 位英文字母、数字或下划线。密码长度为 12～128 个字符，不允许全空白。

```powershell
python -m scripts.bootstrap_admin --username desk_admin --display-name "系统管理员"
```

初始化与审计写入同一事务。若库中已有任意管理员，包括停用的管理员，脚本不做更改。用户名被其他角色占用时会拒绝创建。此命令不负责找回密码。旧的 reset_admin_password 脚本只适用于它指定的历史账号。

非交互部署可通过进程环境注入 `FLOWDESK_ADMIN_USERNAME`、`FLOWDESK_ADMIN_PASSWORD`，运行 `python -m scripts.bootstrap_admin`。用完移除变量，不要把初始密码写入代码、命令行参数或项目配置文件。

### 启动 API


```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

常用检查地址：

- API 文档：`http://127.0.0.1:8000/docs`
- 服务健康检查：`http://127.0.0.1:8000/health`
- 数据库健康检查：`http://127.0.0.1:8000/health/db`

## 前端启动

打开新的 PowerShell 窗口：

```powershell
cd E:\FlowDesk\frontend

# 首次部署或依赖有变化时执行
npm ci

# 启动开发服务器
npm run dev
```

前端默认开发地址通常为 `http://127.0.0.1:5173`。默认通过 Vite 代理访问 `/api/v1`。需要覆盖时可参照 `frontend/.env.example` 在本地配置 `VITE_API_BASE_URL`。

## 构建与测试

前端类型检查和生产构建：

```powershell
cd E:\FlowDesk\frontend
npm run type-check
npm run build
```

前端单元测试：

```powershell
npm run test:unit -- --run
```

下列首次安装专项回归使用内存 SQLite，仍需有效的后端配置；不要使用真实业务库或附件路径。

```powershell
cd E:\FlowDesk\backend
python -m pytest -q tests/test_first_run.py
```

后端常规全量测试使用独立 MySQL 库 `flowdesk_init_test`。先按首次初始化中的同一顺序给该测试库建表并写入种子，核对连接账号和目标库。用户服务测试在外层事务中回滚数据，仍可能消耗自增 ID。下面的命令请在单独的测试终端执行，结束后关闭该终端。

```powershell
$env:MYSQL_DATABASE = "flowdesk_init_test"
$env:SMTP_ENABLED = "false"
$env:AI_ENABLED = "false"
python -m compileall -q app scripts
python -m pytest -q
```

一次性 MySQL 并发验收使用另一个无用户的全新库，单独执行。详见[验收说明](docs/FlowDesk-L01.md)。不要在装有业务数据的库中运行验收。

## 后台任务

- SLA 监控脚本：`backend/scripts/run_sla_monitor.ps1`
- 邮件发送任务：`backend/scripts/run_email_worker.ps1`

如需定时运行，可通过 Windows 任务计划程序配置执行频率；运行前请确认后端环境变量和数据库连接正常。

## 清理旧版重复 README

如果是覆盖更新已有的 `E:\FlowDesk`，解压不会自动删除旧文件。解压完成后，在项目根目录执行：

```powershell
cd E:\FlowDesk
.\scripts\cleanup-redundant-readmes.ps1
```

脚本只清理项目根目录的旧补丁 README、前端模板 README 和 Alembic 生成的简短说明，保留唯一的根目录 `README.md`。`node_modules` 等第三方依赖内部的 README 不会被删除。

## 项目文档

[PRD](docs/PRD.md) · [系统架构](docs/architecture.md) · [数据库设计](docs/database-design.md) · [角色权限](docs/roles-permissions.md) · [工单流程](docs/ticket-workflow.md) · [状态测试计划](docs/status-transition-test-plan.md) · [L08 验收](docs/FlowDesk-L08.md) · [风险清单](docs/known-issues.md) · [封存指南](docs/release-guide.md) · [更新记录](CHANGELOG.md) · [实施路线图](FlowDesk-implementation-plan.md)。

## 安全与维护说明

- `backend/.env` 保存数据库密码、JWT 密钥和 SMTP 授权码，严禁提交到 Git 或分享给他人。
- `.env.example` 仅为配置模板，不包含真实凭据。
- 不要覆盖现有 `backend/.env` 或 `backend/.env.production`，不要对已有数据库重复执行初始化 SQL 或迁移。
- `backend/storage/attachments/` 是默认运行时附件目录，可在 `.env` 中通过 `ATTACHMENT_STORAGE_DIR` 指定其他目录。数据库与附件必须在同一停写窗口备份；使用 [备份恢复演练](docs/FlowDesk-L06.md) 的脚本校验数据和附件，不要将备份提交到 Git。
- 本项目更新包不包含 `.venv`、`node_modules`、`dist`、Git 历史、运行时附件和真实 `.env`；这些内容应保留在本机或按部署流程重新生成。


## 智能工单助手（UI 2.4）

创建工单时可调用智能助手分析标题和描述，获取分类、优先级、关键词、排查步骤及相关知识库推荐。Agent 和管理员也可在工单详情查看排查建议。普通用户采纳建议只会回填表单，不会自动提交工单。默认使用本地规则分析，不需要外部模型或额外数据库迁移。

新增接口：`POST /api/v1/ai/assist/ticket`（需要登录）。本次升级没有 SQL 迁移。

如需接入远程模型，先确认工单数据可以发送给所选服务商，再在 `backend/.env` 中配置 `AI_ENABLED=true`、`AI_API_BASE_URL`、`AI_API_KEY` 和 `AI_MODEL`。远程模式会发送工单标题、描述及分类选项；API Key 不会暴露给前端。远程调用失败时自动回退本地规则。详细说明见 `docs/ai-assistant.md`。

## 工单自动化规则（UI 2.3）

管理员可在「自动化规则」中创建规则。当前触发器为「新工单创建」，可按优先级和分类筛选，并执行「通知管理员」或「提升工单优先级」动作。规则按执行顺序（数字越小越先）运行；优先级动作只允许提升，不会降低工单优先级。暂不支持状态变更、SLA 临近等其他触发器，后续版本再扩展。

首次升级请执行 `backend/sql/20261217_create_automation_rules.sql`。自动化动作与工单创建处于同一数据库事务中。
