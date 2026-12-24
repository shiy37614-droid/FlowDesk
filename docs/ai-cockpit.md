# FlowDesk AI 驾驶舱与建议明细

## 已有数据库先检查

从 UI 2.11 升级、只装过 UI 2.12 汇总表或不确定本机进度时，先检查当前状态。全新安装直接按项目根目录 README 的顺序操作即可。

在已配置本地环境的 backend 目录执行以下只读命令。

```powershell
.\.venv\Scripts\python.exe -m scripts.check_schema
```

退出码 0 表示 ORM 所需表和列名齐全，建议表主键及两个索引符合预期。1 表示结构有差异，2 表示检查未完成。工具不核对所有字段类型、默认值、外键或数据内容。连接失败时先检查配置与读取权限，不要据此补表。

在 MySQL 客户端中选中与本机后端相同的数据库。以下只读查询可以确认目标库和迁移进度。

```sql
SELECT DATABASE();
SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT, COLUMN_KEY
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME IN ('knowledge_sources', 'ai_guidance_proposals')
ORDER BY TABLE_NAME, ORDINAL_POSITION;
SELECT INDEX_NAME, COLUMN_NAME, NON_UNIQUE
FROM information_schema.STATISTICS
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'ai_guidance_proposals'
ORDER BY INDEX_NAME, SEQ_IN_INDEX;
```

若第一行结果为空或库名不对，先选对库。确认账号拥有查看表结构的权限。执行任何变更前先备份数据库，暂停相关写入，在测试库验证。已有库不要重跑 schema.sql 或 seed.sql。

## 按表结构选择操作

先确认已有 tickets、users、knowledge_articles、audit_logs 和 ai_usage_records 等旧版依赖表。若缺少 knowledge_sources，执行下面的 K。若已存在，检查 ticket_id 为主键、article_id 唯一，且有 submitted_by、engine、draft_digest、revision、submitted_at 和 published_at。

| ai_guidance_proposals 当前状态 | 操作 |
| --- | --- |
| 确认表不存在 | 先执行 A，确认基础结构后再执行 B 一次 |
| 只有基础 3 列，主键和时间索引正确 | 仅执行 B 一次 |
| 9 列、主键和两个索引齐全，类型符合下述定义 | 跳过 A 和 B |
| 明细字段只存在一部分，或类型、主键、索引异常 | 暂停迁移，使用 SHOW CREATE TABLE ai_guidance_proposals 核对差异。保留现有记录，切勿删表重建或直接重跑 B |

基础表的 proposal_digest 为 VARCHAR(64) 主键，created_at 为 DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP，adopted_at 为可空 DATETIME。索引 idx_ai_guidance_proposals_created 对应 created_at。

B 为 6 个可空明细字段添加存储空间。ticket_id、generated_by_id、adopted_by_id 为 BIGINT UNSIGNED，previous_values 和 suggested_changes 为 JSON，expires_at 为 DATETIME。索引 idx_ai_guidance_proposals_ticket 对应 ticket_id。历史记录保留生成和采纳时间，新增字段为 NULL。

### K · 仅在缺少知识来源表时执行

以下 SOURCE 命令适用于 MySQL 命令行客户端。按本机路径替换 E:/FlowDesk。

```sql
SOURCE E:/FlowDesk/backend/sql/20261218_create_knowledge_sources.sql;
```

### A · 仅在缺少建议表时执行

```sql
SOURCE E:/FlowDesk/backend/sql/20261218_create_ai_guidance_proposals.sql;
SHOW CREATE TABLE ai_guidance_proposals;
```

### B · 仅在确认是基础 3 列时执行一次

```sql
SOURCE E:/FlowDesk/backend/sql/20261219_add_ai_guidance_proposal_details.sql;
SHOW CREATE TABLE ai_guidance_proposals;
```

完成后重跑只读检查。确认通过后再启动应用。若脚本报错，先核对已有结构，避免重复执行 ALTER。保留现有的 .env、运行附件和本机依赖。

## 使用与验收

1. 以 ADMIN 或负责该工单的 AGENT 登录，打开一张已解决或已关闭的工单。在「知识沉淀」生成草稿，展开来源检查脱敏结果，并核查同分类文章。可以直接编辑本地草稿。使用远程模型前需确认发送脱敏材料，远程失败后可继续使用本地草稿。
2. 勾选核查确认并提交。每张工单对应一篇知识草稿。ADMIN 在「知识库」勾选「工单来源」，或从已提交的工单打开该文章。核对来源，编辑正文并补全待补充内容，选择发布并勾选审核确认。其他登录角色可阅读已发布正文，工单来源和审核版本只对管理员显示。
3. ADMIN 打开「AI 管理 → 驾驶舱」，切换今天、本周或本月，检查指标。点击「导出 CSV 报告」后用表格软件打开。导出时重新读取所选周期的汇总，数据在加载后发生变化时，报告以导出时间为准。
4. 在测试库中以普通用户创建一张低优先级工单，标题用“紧急 登录密码锁定”。以管理员打开这张工单，使用本地处理建议。先核对驾驶舱中“未采纳”明细，再回到详情页确认采纳。刷新驾驶舱后，该建议应出现在“已采纳”中，原优先级和建议值可见，生成总数不变。仅生成建议而没有可采纳的变动时不会产生记录。
5. 切回「用量与费用」，检查模型服务、账户余额、统计趋势和调用记录。未启用远程模型时，工单建议、知识草稿及智能分流依然能生成本地数据。

## 统计口径

统计周期使用 UTC，周一为一周的起点。报表内只有统计区间和汇总数字。

| 指标 | 计算方式 |
| --- | --- |
| 工单建议采纳率 | 所选周期已生成的可采纳建议中，截至统计时已确认采纳的比例。相同签名只计一条，统计从本次升级启用后开始。 |
| 知识沉淀 | 生成量按周期内有生成记录的工单去重。发布采纳率以周期内提交的草稿为分母，以其中曾发布的草稿为分子。归档保留首次发布记录。待审核按这批草稿的当前草稿状态统计。 |
| 智能分流 | 使用周期内的智能分流审计记录，区分执行自动分类、自动分派、高风险转人工及其他人工处理。规则试算无需写入审计，因此不计入。 |
| 模型用量 | 统计周期内的远程调用记录，费用按币种汇总，为已返回用量的调用所产生的估算。 |

分母为零时，界面显示短横线，CSV 的比例单元格留空。系统不会用历史操作审计反推升级前的工单建议数量。
