# 第 7 课 · 生产环境配置与部署

## 1. 本节边界与原理

L06 已在 Windows / MySQL 8.4.13 实测完成：19 张表、117 行、两份附件、零孤儿，源与恢复哈希吻合。本节不修改业务数据库结构、不重置已有账号、不触碰 L05/L06 测试库及其附件。本机验收先创建独立的 `flowdeskdeploytest` 空库、独立运行账号和数据目录。不能直接把恢复库当业务库使用。

选择同源单体部署：浏览器通过一个入口访问 Vue 构建产物和 FastAPI `/api/v1`；不再依赖 Vite dev 代理，不需要跨域放行。后端仅监听 127.0.0.1，无 reload；本机演练用 HTTP，真正对其他设备提供服务须经过可信 HTTPS 反向代理，MySQL 不对外开放。可选 Caddy 模板在 `deploy/Caddyfile.example`，未绑定真实域名、未安装服务或更改防火墙。

- 开发使用原来的 backend/.env、Vite dev、原有 API 文档。生产使用明确指定的独立 dotenv 文件，不能混用当前终端的 MYSQL_*、JWT_*、SMTP_*、AI_* 等 Settings 字段。默认值不变。
- 生产预检核对目标库名、实际连接库、UTC 会话时区、运行账户直接 DML 授权（只允许该库 SELECT/INSERT/UPDATE/DELETE；拒绝额外库、全局权限、角色和授权选项）、业务结构、dist 和附件目录可写。生产库名使用字母数字，规避 MySQL 数据库授权通配语义。预检不初始化数据库或更改权限，不对 SMTP/AI 发请求。
- 生产 JWT 要求至少 48 字符，拒绝明显重复/占位值，建议独立生成随机密钥；访问令牌有效期最多 60 分钟。强度启发式不是熵证明。生产关闭 Swagger/OpenAPI/ReDoc，检查 Host，保持同源且无 CORS 通配；请求校验响应不回显原始输入，错误/SQL 日志减少敏感内容。没有改变 JWT 的 sessionStorage 策略或提供全面 XSS、渗透测试证明。
- API 的 `/health` 表示进程存活；`/health/db` 仅报告可连接（生产隐藏库名/时区）；`/health/ready` 检查数据库连接与生产静态/附件目录存在性，失败 503；并不代表每个业务功能都可用，结构及写入检查在启动预检完成。
- 只暴露构建后的 assets、favicon 和明确登记的 Vue 页面；如以后新增页面路由须同步 `app/core/deployment.py` 的 SPA 路由表。未知 API、文件、文档路径均返回 404，不被 index.html 覆盖。
- 邮件及 SLA 为单次任务，不能让它们随每个 API worker 自动启动。生产启动器用 MySQL 命名锁协调同库同名的定时任务；旧开发脚本和 API 手动 SLA 扫描未使用该调度锁，生产期间不要同时运行旧脚本/手动扫描；SMTP 网络故障或连接中断时，邮件不提供严格 exactly-once 保证。

## 2. 应用补丁与测试

在项目根目录（下面均为 PowerShell）：

```powershell
cd E:\FlowDesk
git -c core.whitespace=cr-at-eol apply --check --ignore-space-change .\FlowDesk-L07.patch
git -c core.whitespace=cr-at-eol apply --ignore-space-change .\FlowDesk-L07.patch
```

只有检查成功才执行第二条。如果已经应用成功不要重复 apply。无需新增 Python/Node 依赖或数据库迁移，保留本机 .env。项目实际验收为 Python 3.12、Node 24（README 版本范围）、MySQL 8.4.13。不将 .env、真实凭据、附件、备份或依赖目录提交 Git/发聊天；安装使用现有 requirements.txt 和 package-lock.json。

使用原开发配置、全新终端，不能保留 L06 针对恢复库的环境变量：

```powershell
cd E:\FlowDesk\backend
.\.venv\Scripts\python.exe -m pytest -q -rs tests/test_production.py tests/test_main.py tests/test_backup_restore.py
```

此前 Windows 权限导致的符号链接测试可正常跳过。其他失败请先核对并发/配置，不要在业务库运行带写入的测试。可选广泛回归（排除真实 MySQL 项）：

```powershell
.\.venv\Scripts\python.exe -m pytest -q --ignore=tests/test_db.py --ignore=tests/test_db_api.py --ignore=tests/test_user_service.py --deselect=tests/test_schema_check.py::test_mysql_schema_matches_application
```

构建前端（已有 node_modules 也按 lockfile 安装可复现依赖）：

```powershell
cd E:\FlowDesk\frontend
npm ci
npm run test:unit -- --run
npm run build
```

生产产物位于 frontend/dist。无论开发 VITE_API_BASE_URL 如何设置，生产构建使用同源 /api/v1。正式更新代码时先停止服务，保留上一版构建产物或打包整版程序，再构建；不要在线覆盖 dist。

## 3. 独立部署验收数据库（全新安装）

**只对新的验收库操作。** 在 MySQL 管理终端使用 root 管理账号初始化，不将 root 用作运行账号。若任一查询返回记录，停止，选择未使用的字母数字库名及账号，并对应修改后面的所有命令。检查真实实例的端口，示例沿用 3306。只用本机回环连接。

```powershell
$mysqlBin = "C:\Program Files\MySQL\MySQL Server 8.4\bin"
& "$mysqlBin\mysql.exe" -u root -p
```

```sql
SELECT SCHEMA_NAME FROM information_schema.SCHEMATA
WHERE SCHEMA_NAME = 'flowdeskdeploytest';
SELECT User, Host FROM mysql.user WHERE User = 'flowdeskdeployapp';
```

两者为空才执行：

```sql
CREATE DATABASE flowdeskdeploytest CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE flowdeskdeploytest;
SELECT DATABASE();
```

核对数据库名是 flowdeskdeploytest 后，按顺序逐条执行。任何错误先停下，不重复 ALTER 或删除半成品。

```sql
SOURCE E:/FlowDesk/database/schema.sql;
SOURCE E:/FlowDesk/database/seed.sql;
SOURCE E:/FlowDesk/backend/sql/20261216_create_sla_policies.sql;
SOURCE E:/FlowDesk/backend/sql/20261216_create_notifications.sql;
SOURCE E:/FlowDesk/backend/sql/20261216_add_user_management.sql;
SOURCE E:/FlowDesk/backend/sql/20261216_add_email_notifications.sql;
SOURCE E:/FlowDesk/backend/sql/20261216_create_ticket_satisfactions.sql;
SOURCE E:/FlowDesk/backend/sql/20261217_create_audit_logs.sql;
SOURCE E:/FlowDesk/backend/sql/20261217_create_knowledge_articles.sql;
SOURCE E:/FlowDesk/backend/sql/20261217_create_automation_rules.sql;
SOURCE E:/FlowDesk/backend/sql/20261217_create_ai_usage_records.sql;
SOURCE E:/FlowDesk/backend/sql/20261218_create_knowledge_sources.sql;
SOURCE E:/FlowDesk/backend/sql/20261218_create_ai_guidance_proposals.sql;
SOURCE E:/FlowDesk/backend/sql/20261219_add_ai_guidance_proposal_details.sql;
```

初始化后创建独立运行账号，随机密码仅在本机安全保存，不截图或发送。

```sql
CREATE USER 'flowdeskdeployapp'@'127.0.0.1' IDENTIFIED BY RANDOM PASSWORD;
GRANT SELECT, INSERT, UPDATE, DELETE ON flowdeskdeploytest.* TO 'flowdeskdeployapp'@'127.0.0.1';
SHOW GRANTS FOR 'flowdeskdeployapp'@'127.0.0.1';
exit;
```

剩余两张表需要 DDL 维护权限。在另一个临时 PowerShell 终端使用 init 的管理连接，只针对新库。确认当前 .env 是原开发配置（并未修改）；不选生产文件，不设置持久环境变量。按密码提示输入 root 密码。

```powershell
cd E:\FlowDesk\backend
$env:MYSQL_DATABASE = "flowdeskdeploytest"
$env:MYSQL_HOST = "127.0.0.1"
$env:MYSQL_USER = "root"
$env:FLOWDESK_ENVIRONMENT = "development"
$env:SMTP_ENABLED = "false"
$env:AI_ENABLED = "false"
$secret = Read-Host "MySQL 管理账号密码" -AsSecureString
$env:MYSQL_PASSWORD = [System.Net.NetworkCredential]::new("", $secret).Password
Remove-Variable secret
.\.venv\Scripts\python.exe -m alembic upgrade 04361f1587f7
.\.venv\Scripts\python.exe -m scripts.install_staff_notes
.\.venv\Scripts\python.exe -m scripts.check_schema
```

确认检查 18 张业务表通过并**关闭 DDL 维护终端**。如果 root 不能通过 TCP 登录，使用你已有明确具有该库 DDL 权限的维护账号，不改全局授权，不将管理账号保存进生产文件。

## 4. 生产配置文件（独立试运行）

在全新终端内，两个数据目录应不存在或已确认属于本次空白部署。不要使用 L06 源目录或恢复附件目录。创建目录，并在 Windows 文件权限中限制为实际运行账号/管理员可访问，不共享。

```powershell
cd E:\FlowDesk\backend
New-Item -ItemType Directory -Path "E:\FlowDesk-deploy\attachments","E:\FlowDesk-deploy\logs"
if (!(Test-Path .env.production)) {
    Copy-Item .env.production.example .env.production
}
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
notepad .env.production
```

检查 .env.production 中 MYSQL_DATABASE 为 flowdeskdeploytest、MYSQL_USER 为 flowdeskdeployapp；填写随机数据库密码和新生成的 JWT_SECRET_KEY，其他仍按模板（SMTP/AI=false，FRONTEND_BASE_URL=http://127.0.0.1:8080）。密码中有 # 或特殊字符时按 dotenv 规范正确引用；不要把例子值当真实密码。原 .env 不变。禁止提交这个文件：

```powershell
git check-ignore .env.production
```

预检（提示不存在文件时不要强行创建已有正式目录）：

```powershell
.\.venv\Scripts\python.exe -m scripts.production check --env-file .env.production --expect-database flowdeskdeploytest --log-dir "E:\FlowDesk-deploy\logs"
```

预期通过目标库、UTC、DML、业务结构、构建和附件可写检查。任何错误不继续；先排查实际库、账号、密码、端口、目录、授权。如果提示残留环境变量，使用全新终端而不是把测试账号授权扩大。

首次部署还没有 ADMIN。仅在预检通过且验收库没有 ADMIN 时，在同一全新终端暂时选择这个文件创建首位管理员（手动输入新测试密码两次）：

```powershell
$env:FLOWDESK_ENV_FILE = (Resolve-Path .env.production).Path
.\.venv\Scripts\python.exe -m scripts.bootstrap_admin --username deploy_admin --display-name "部署演练管理员"
Remove-Item Env:FLOWDESK_ENV_FILE
```

已有 ADMIN 时脚本幂等跳过。不要复用正式管理员密码。

## 5. 启动、检查、关闭

前台服务在一个专用终端运行：

```powershell
cd E:\FlowDesk\backend
.\.venv\Scripts\python.exe -m scripts.production serve --env-file .env.production --expect-database flowdeskdeploytest --port 8080 --log-dir "E:\FlowDesk-deploy\logs"
```

在另一个终端执行：

```powershell
Invoke-RestMethod http://127.0.0.1:8080/health
Invoke-RestMethod http://127.0.0.1:8080/health/db
Invoke-RestMethod http://127.0.0.1:8080/health/ready
curl.exe -I http://127.0.0.1:8080/login
curl.exe -i http://127.0.0.1:8080/docs
curl.exe -i http://127.0.0.1:8080/api/v1/not-a-real-route
```

预期前三项依次 status=ok、ok（不含库名）、ready，/login 200，/docs 和不存在 API 均 404。浏览器访问 http://127.0.0.1:8080 ，不启动 npm run dev；登录、刷新深层页面、三角色权限、创建/分派/处理/关单、附件上传下载和审计记录需人工复核。浏览器只能向同源 /api/v1 请求，不应出现 Vite 热更新/跨域失败。使用独立测试用户、模拟内容，不配置真实邮箱和远程 AI。

前台按 Ctrl+C 优雅停止，不结束 MySQL 服务。重新执行同一启动命令即可；启动前检查 8080 没有其他服务。不要在相同库并行启动两套版本。

日志在独立目录，按 `check.log`、`serve.log`、`email.log`、`sla.log` 分开，每文件约 5 MiB 轮转并保留 5 份历史副本。无 Uvicorn 请求 URL 访问日志，保留启动/退出、错误类型和任务计数。仍应限权并按运维制度清理，不能承诺所有第三方错误日志或业务日志都不含敏感信息。不要直接公开日志。

## 6. 后台单次任务与 Windows 任务计划

保持 SMTP/AI 禁用，在另一个终端分别试跑并查看汇总：

```powershell
cd E:\FlowDesk\backend
.\.venv\Scripts\python.exe -m scripts.production email --env-file .env.production --expect-database flowdeskdeploytest --log-dir "E:\FlowDesk-deploy\logs"
.\.venv\Scripts\python.exe -m scripts.production sla --env-file .env.production --expect-database flowdeskdeploytest --log-dir "E:\FlowDesk-deploy\logs"
```

邮件预期 smtp_configured=False、sent=0；SLA 将按独立库现状扫描并产生需要的站内通知。它是主动写入操作，不应对生产业务库盲目试跑。

正式运行时由授权的低权限 Windows 服务账号配置任务计划程序（以下为建议，验收期间先手动运行，未自动注册/开启任何任务）：

| 任务 | 触发器 | 程序 | 参数 |
|---|---|---|---|
| API | 开机/需要时，按运维制度自动重启 | E:\FlowDesk\backend\.venv\Scripts\python.exe | -m scripts.production serve --env-file E:\FlowDesk\backend\.env.production --expect-database flowdeskdeploytest --port 8080 --log-dir E:\FlowDesk-deploy\logs |
| 邮件 | 每 1 分钟（SMTP 获批并启用后） | 同上 | -m scripts.production email --env-file E:\FlowDesk\backend\.env.production --expect-database flowdeskdeploytest --log-dir E:\FlowDesk-deploy\logs |
| SLA | 每 5 分钟（按实际 SLA 调整） | 同上 | -m scripts.production sla --env-file E:\FlowDesk\backend\.env.production --expect-database flowdeskdeploytest --log-dir E:\FlowDesk-deploy\logs |

所有任务的“起始于”均为 E:\FlowDesk\backend。设置“如果任务已在运行，不启动新实例”，检查任务历史及退出代码。API 为持续进程，不设置短时强制终止；启用后台重启前先完成手动验收。旧 PS1 任务改为这些入口，不能并行执行旧任务。正式使用时替换路径与真实库名。停止/备份前禁用触发器，确认任务已退出，不用强杀不相关的 Python 进程；同一日志文件不要由多个并发进程轮转。

## 7. HTTPS、备份和发布边界

本机 127.0.0.1 演练不需要域名。对其他电脑开放之前，在同机配置受信的 HTTPS 反代（如 Caddy 或组织现有代理），更改 FRONTEND_BASE_URL 为实际 https:// 域名，保持后端 127.0.0.1:8080，不开放 8080/3306 到网络，不随意信任所有转发头。可选示例 deploy/Caddyfile.example：替换保留示例域名，核对组织 DNS、证书信任、访问控制与防火墙后再由运维执行 Caddy；必要时使用企业 PKI，而不是绕过证书校验。Caddy 安装/域名/证书与外部访问尚未实测。生产是否采用 Caddy 由部署环境决定。

参考文档：
- https://fastapi.tiangolo.com/deployment/concepts/
- https://caddyserver.com/docs/quick-starts/reverse-proxy
- https://dev.mysql.com/doc/refman/8.4/en/show-grants.html

正式部署前单独备份业务库和附件，并在受限、加密的异机存储保留副本。按 L06 停掉 API、邮件、SLA 及所有写入来源，MySQL 继续运行，先对验收库练习。生产备份可通过明确的配置文件选择专用范围账号；先用现有 L06 backup/verify 工具验证其所需权限，不因备份失败向运行账号添加 DDL 或全局权限。如需独立备份/维护账号，单独受控配置。恢复仍在新库和新目录执行，不覆盖正式数据。示例（维护窗口、已停写的独立验收库）：

```powershell
cd E:\FlowDesk\backend
$env:FLOWDESK_ENV_FILE = (Resolve-Path .env.production).Path
.\.venv\Scripts\python.exe -m scripts.backup_restore backup --expect-database flowdeskdeploytest --output "E:\FlowDesk-backups\L07-deploy-01" --mysql-bin "C:\Program Files\MySQL\MySQL Server 8.4\bin" --confirm-quiesced
.\.venv\Scripts\python.exe -m scripts.backup_restore verify --bundle "E:\FlowDesk-backups\L07-deploy-01"
Remove-Item Env:FLOWDESK_ENV_FILE
```

日志、配置、JWT、SMTP/AI 密钥不进入业务备份，需要另行按秘密管理规则保存。回滚前停止所有写入、检查兼容性，保留实际现状和独立备份；不把恢复演练当作正式切换方案。

## 8. 自动验证证据（辅助环境）

- 广泛后端回归：**618 passed, 1 deselected, 2 warnings**；其中新增生产部署专项 52 项。排除需实际 MySQL 的 test_db.py、test_db_api.py、test_user_service.py，另 deselect test_mysql_schema_matches_application。第一次未排除后者时因辅助环境无 MySQL 连接失败，其余 566 项通过；最终完整非 MySQL 回归无失败。
- 前端：14 个测试文件、116 项通过；TypeScript 类型检查和 Vite 生产构建成功。
- 用实际 dist 构建产物检查 /login、/tickets/123（HEAD）、index 引用的 3 个资源均返回 200；不存在的 API、生产 /docs 均为 404；/health 返回 200。
- 增量补丁从本次 L06 源码原始快照重新应用并核对相同差异。未包含真实环境配置、构建缓存、依赖、附件或备份。

以上为辅助环境结果，不等于用户真实 MySQL 或 HTTPS 部署通过。

## 9. 本节验收清单

- [x] 独立生产配置和生产模式、同源静态资源、安全预检、健康接口、单任务入口、轮转日志及 HTTPS 示例已实现。
- [ ] 用户本机补丁、专项测试、前端生产构建。
- [ ] Windows/MySQL 新库全新安装、最小权限资格、真实预检。
- [ ] 生产模式启动，三个健康接口与页面/API 404 验收。
- [ ] 首位管理员、三角色关键业务、附件、手动任务及重启/日志检查。
- [ ] 真实目标环境 HTTPS、进程监督、运维、安全配置与正式发布（本机 HTTP 演练不是公网部署）。
- [ ] 完整 L08 发布及所有 P0 验收。

本节未修改现有业务表和既有功能页面，不引入 Redis、容器、额外服务依赖；没有声称完整安全审计或生产 SLA。辅助开发环境没有真实 MySQL/Windows 服务调度器，以上真实检查必须由用户本机完成。


## 10. V1.0 封存补记（2026-12-24）

L08 本机生产验收已完成核心业务、权限、部署健康检查及真实备份恢复。最新健康检查 8080 正常，SLA 任务禁用；实际公网 HTTPS、无人值守运行及 L08-09 收尾仍待确认。详细证据见 [L08 最终验收报告](FlowDesk-L08.md)；上述原始清单保留历史状态。版本更新不涉及数据库迁移，现有运行环境应使用 [增量更新指南](release-guide.md)，不要覆盖真实配置或附件。
