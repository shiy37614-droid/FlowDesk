# FlowDesk 第 6 课 · 数据库与附件备份恢复

L05 已在用户的 Windows/MySQL 环境完成验收：从空库初始化安装 18 张业务表，真实多会话测试 **10 passed in 3.96s**。本节完成 M03 的脚本和演练流程；等待真实 Windows/MySQL 备份、导入、文件恢复通过后才勾选 M03。

## 1. 备份边界

数据库记录和附件二进制是两套存储，必须配成一份备份。工单逻辑删除会保留未被单独删除的附件；附件逻辑删除后允许物理文件不存在。孤儿文件保留并报告，不自动清理。备份期间须在停写窗口完成；停止所有使用源库/源目录的后端、邮件工作器、SLA 工作器及其他写入，保持 MySQL 运行，不暂停或修改其他独立业务库。禁止备份时同时执行表结构迁移。

本节不做增量和时间点恢复，不备份 MySQL 系统库、服务器级账号授权、二进制日志或 .env、JWT/SMTP/AI 密钥。真实备份包含业务数据、密码哈希、审计和附件，须存放在访问受限且按需加密的位置，不上传、不提交 Git。部署配置及密钥另行安全保存。

工具使用 MySQL 自带的 mysqldump 和 mysql 原生客户端。mysqldump 使用 --single-transaction、--quick 和 --result-file（Windows 避免重定向编码问题），不含 GTID 全局写入、跨库创建或 DROP TABLE；mysql 以二进制模式从文件导入、禁止 LOCAL INFILE、不忽略错误。仅接受当前 FlowDesk 普通 InnoDB 表及可选 alembic_version；发现视图、跨库外键、可见的自定义触发器、事件或存储过程拒绝继续。若部署添加上述对象，须扩展备份清单并另做演练。

官方参考：https://dev.mysql.com/doc/refman/8.4/en/mysqldump.html
及 https://dev.mysql.com/doc/refman/8.4/en/mysql-command-options.html

## 2. 备份包及保护

```text
L06-demo-01/
  database.sql
  manifest.json
  attachments/
    <32位小写十六进制 storage_key>
```

- 每张表记录行数、按主键排序的完整行内容 SHA-256 和 SHOW CREATE TABLE 哈希（不比较动态 AUTO_INCREMENT 计数，SQL dump 自身保留表定义）；数据库前后快照一致才发布备份。
- SQL 文件及所有合法附件文件计算 SHA-256、大小和列表，验证未删除附件记录的 key、字节大小与文件匹配；未删除的归档工单附件也必须保留。
- 备份前后扫描源附件目录，内容变化、缺失、大小不符、符号链接、非法路径或未结束上传临时文件一律中止，不发布完整备份。
- verify 子命令是离线完整性检查，不连接数据库。清单是本地完整性证据，不是数字签名；只恢复自己生成且可信的备份包，不能用清单和 SQL 被共同替换的未知包。
- restore 仅读取可信备份，校验原件及隔离暂存副本；目标库必须是预先创建的全新空库，目标目录必须不存在。恢复成功并核对逐表哈希及附件后才发布恢复目录。恢复账号只能有目标库授权，不能有全局权限、其他库授权或角色，拒绝 root。仅允许名称 flowdeskrestoretest 或最多 12 位数字/小写字母后缀；刻意不用下划线避免 MySQL 数据库授权里的通配字符歧义。
- MySQL DDL 非事务性。失败时不自动删除测试库、不覆盖、不重试导入半成品；单独核查后选另一个全新恢复库和专用账号/目录再演练。暂存目录不对正常业务开放。不宣称数据库和文件系统能原子恢复。
- 可配置 ATTACHMENT_STORAGE_DIR，未设置保持原目录；相对路径以 backend 为基准。演练仅使用独立显式目录，不修改正常服务配置。

## 3. 本机应用和基础测试

补丁基于 L05 用户成功验收版，不需要 SQL 迁移或新 Python/前端依赖。从 E:\FlowDesk 根目录先单独检查，成功后应用：

```powershell
git apply --check --ignore-space-change .\FlowDesk-L06.patch
git apply --ignore-space-change .\FlowDesk-L06.patch
cd backend
.\.venv\Scripts\python.exe -m pytest -q tests/test_backup_restore.py
```

项目使用 MySQL 8.4 验收。需要客户端 mysqldump、mysql 在 PATH：

```powershell
Get-Command mysqldump,mysql
```

如果未找到，将实际安装的 MySQL bin 目录通过 backup/restore 的 --mysql-bin "实际目录" 参数传入。两个子进程会在交互式终端提示输入相应 MySQL 密码，不在命令行放密码。

## 4. 真实样本与备份演练（用户本机）

复用 L05 独立测试库 flowdesk_concurrency_test，不使用业务库和真实附件。新开 PowerShell 终端，进入 backend，执行：

```powershell
$env:MYSQL_DATABASE = "flowdesk_concurrency_test"
$env:SMTP_ENABLED = "false"
$env:AI_ENABLED = "false"
$env:FLOWDESK_RUN_BACKUP_DRILL = "1"
.\.venv\Scripts\python.exe -m scripts.check_schema
```

结构检查成功后，确认没有服务使用测试库，准备独立目录的样本（只接受 L05 验收账号、无邮箱、无启用规则；新增有效工单/归档工单、两份文件及已删除附件元数据；不清理之前数据，不触碰正式附件）：

```powershell
.\.venv\Scripts\python.exe -m scripts.backup_restore prepare-drill --attachments "E:\FlowDesk-backups\L06-source-attachments" --confirm
```

成功后冷备份整个测试库（含 L05 验收数据）及该测试附件目录；示例输出目录必须不存在：

```powershell
.\.venv\Scripts\python.exe -m scripts.backup_restore backup --expect-database flowdesk_concurrency_test --attachments "E:\FlowDesk-backups\L06-source-attachments" --output "E:\FlowDesk-backups\L06-demo-01" --confirm-quiesced
```

等待 mysqldump 提示密码，输入对应 MySQL 密码，不回显。成功后执行离线校验（不需要 DB 连接和密码）：

```powershell
.\.venv\Scripts\python.exe -m scripts.backup_restore verify --bundle "E:\FlowDesk-backups\L06-demo-01"
```

预期两份必需文件通过以及数据库 18 张业务表和 Alembic 版本表的清单。首次生成后无需重复 prepare-drill；如需新备份，用全新输出目录。关闭源测试终端。

## 5. 创建恢复环境（真实恢复）

**在 MySQL 管理客户端中，先确认下列库和账号都不存在。** 若已存在，不能 DROP 或覆盖，改用新的安全后缀（例如 flowdeskrestoretest2）和一个新专用账号，确保授权只对应新的目标库。CREATE USER ... IDENTIFIED BY RANDOM PASSWORD 的返回结果含密码，仅本机安全保存，不截图、不发聊天。

```sql
CREATE DATABASE flowdeskrestoretest CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER 'flowdeskrestore'@'127.0.0.1' IDENTIFIED BY RANDOM PASSWORD;
GRANT ALL PRIVILEGES ON flowdeskrestoretest.* TO 'flowdeskrestore'@'127.0.0.1';
SHOW GRANTS FOR 'flowdeskrestore'@'127.0.0.1';
```

以上仅授权独立目标库（不含 WITH GRANT OPTION）。不要为恢复账号授予其他库或全局权限，不要提前执行 schema、种子或 Alembic，不要创建恢复目录。停用所有访问这个恢复库的服务。

在新的 PowerShell 终端进入 backend，临时配置专用账号；本示例 MySQL 通过 127.0.0.1 TCP 连接，端口沿用本地配置：

```powershell
$env:MYSQL_DATABASE = "flowdeskrestoretest"
$env:MYSQL_HOST = "127.0.0.1"
$env:MYSQL_USER = "flowdeskrestore"
$secret = Read-Host "请输入独立恢复账号密码" -AsSecureString
$env:MYSQL_PASSWORD = [System.Net.NetworkCredential]::new("", $secret).Password
Remove-Variable secret
$env:SMTP_ENABLED = "false"
$env:AI_ENABLED = "false"
$env:FLOWDESK_RUN_BACKUP_DRILL = "1"
```

恢复完整 SQL 到空库并将附件复制到独立新目录：

```powershell
.\.venv\Scripts\python.exe -m scripts.backup_restore restore --expect-database flowdeskrestoretest --bundle "E:\FlowDesk-backups\L06-demo-01" --attachments "E:\FlowDesk-backups\L06-restored-attachments" --confirm-empty-target
```

mysql 客户端会再次提示输入同一专用账号密码，不在命令中写明。恢复成功应显示逐表结构、行内容哈希、附件哈希吻合。随后仍在该终端执行：

```powershell
.\.venv\Scripts\python.exe -m scripts.check_schema
Get-ChildItem E:\FlowDesk-backups\L06-restored-attachments
```

关闭该测试终端，避免环境变量被用于正常后台服务。恢复库和文件供验收留存，不启动正常服务指向它们，不运行邮件/SLA 任务。恢复演练不包含针对正常数据的覆盖导入；若生产事故，先保留现状并制定单独切换方案。今后如在隔离库启动 API 检查附件，需另设 ATTACHMENT_STORAGE_DIR 为恢复目录（新终端），并使用明确的测试账号、端口和独立 JWT 密钥，远程 AI 和 SMTP 保持关闭。

## 6. 日常业务备份（通过演练后才使用）

选择实际的业务库和正式附件目录（默认按配置自动取目录），停止该业务库/目录的所有写入，关停相应服务及工作器。MySQL 不停止。保存到项目外的新目录。例如如果实际业务库名为 flowdesk：

```powershell
# 务必在新的终端核对实际业务库名及业务账号，以下只是示例
$env:MYSQL_DATABASE = "flowdesk"
.\.venv\Scripts\python.exe -m scripts.backup_restore backup --expect-database flowdesk --output "E:\FlowDesk-backups\flowdesk-manual-01" --confirm-quiesced
.\.venv\Scripts\python.exe -m scripts.backup_restore verify --bundle "E:\FlowDesk-backups\flowdesk-manual-01"
```

仅当备份和校验成功后，方可将此包视为可用备份，按维护窗口恢复正常服务。备份目录不要放到 Git、同步公开文件夹或同一台机器唯一磁盘上；生产计划需确定加密的异机副本、保留周期、恢复时间目标与允许的数据损失窗口。人工停写及快照前后核对能降低不一致风险，但检测不到写入后又恢复到相同值的所有理论竞争，因此不承诺不停机一致备份。

## 7. 当前验收证据

- L05：用户本机真实 MySQL 10 passed in 3.96s；L05 的普通测试和人工验收通过。
- L06：31 项专项测试通过，包括文件与清单损坏、活跃/归档附件必需性、孤儿保留、复制错误、源变化、native 子进程失败、恢复账号权限过大、目录重叠、目标非空及恢复失败不发布目录等。
- 广泛后端回归：566 passed、1 deselected、2 warnings；另排除 test_db.py、test_db_api.py、test_user_service.py 的真实 MySQL 连线测试。原有 Starlette/FastAPI 弃用警告。
- 本节没有前端改动。当前辅助执行环境没有 MySQL 原生客户端或服务；测试使用真实文件操作、SQLite 结果流与模拟原生 MySQL/权限检查，不等价于实际备份导入。用户本机已按第 4、5 节完成演练：MySQL 8.4.13，专项测试 30 passed、1 skipped（账户无符号链接权限）；备份、离线校验及真实恢复均为 19 张表、117 行、2 份附件、0 孤儿；表结构、数据行哈希、附件校验全部吻合，恢复库 18 张业务表检查通过。M03 开发和实测任务均已验收。

随后进入 L07：部署配置、安全审查、启动/健康检查和完整交付验收。
