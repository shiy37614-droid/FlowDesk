# FlowDesk UI 2.6.1 · AI 管理中心

## Windows 更新

本次补丁适用于已运行 UI 2.6 的项目。停止后端和前端，备份原项目目录，将补丁解压到临时目录，再把其中 FlowDesk 内的文件按相对路径合并到原项目。保留原有 backend/.env、frontend/.env.development、虚拟环境和用户附件。完整源码包适合另存备份。若全新部署，先依照 README 安装依赖并配置环境。

UI 2.6 的 ai_usage_records 表无需修改。先在 PowerShell 中执行只读检查。

```powershell
Set-Location E:\FlowDesk\backend
.\.venv\Scripts\python.exe scripts\check_ai_usage.py
```

脚本读取与后端相同的配置，输出数据库名、表字段检查结果、全部和本周调用数、最新一次记录的编号与状态。它不发请求给模型服务，也不测试写入权限。输出数据库名与预期不符时，请核对项目路径、环境变量和正在运行的后端。

仅当脚本提示缺表时，先备份数据库，进入 MySQL 客户端并选中与 backend/.env 一致的数据库。确认 SELECT DATABASE() 返回正确库名后，才运行下列 SOURCE 命令。缺列时请先核对表结构，CREATE TABLE IF NOT EXISTS 不会修复旧表。

```sql
SELECT DATABASE();
SOURCE E:/FlowDesk/backend/sql/20261217_create_ai_usage_records.sql;
SHOW COLUMNS FROM ai_usage_records;
```

## 启动和验证

第一个 PowerShell 窗口执行以下命令。AI 专项测试使用隔离的 SQLite 和模拟请求。

```powershell
Set-Location E:\FlowDesk\backend
.\.venv\Scripts\python.exe -m pytest -q tests/test_ai_assistant.py tests/test_ai_management.py tests/test_ai_routes.py
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

第二个窗口中，保留原有前端配置。若首次部署且没有配置文件，先按项目说明从 .env.example 创建 .env.development，API 地址应包含 /api/v1。

```powershell
Set-Location E:\FlowDesk\frontend
npm run test:unit -- --run
npm run build
npm run dev
```

## 怎样核对一笔调用

1. 管理员登录「AI 管理」，核对周期、已选状态和统计截止时间。勾选「全部日期」可查看早期明细，顶部统计仍按所选周期汇总。今天、本周和本月均按 UTC 计算，本周从周一开始。
2. 余额来自服务商账户。查余额、查看历史结果和纯本地规则分析都不会新增模型调用。未启用统计前的请求不会自动补录。暂无调用时成功率显示为横线。
3. 如需验证真实请求，可使用不含敏感内容的测试工单。管理员打开「工单管理」中的工单详情，点击一次「开始分析」。这会向配置的服务商发送标题、描述和分类选项，可能产生费用。详情页的分析不会修改工单。
4. 结果显示「远程调用已记录 #编号」后，回到「AI 管理」，选择全部状态并刷新数据，核对编号、时间、模型和用量。只有管理员能看到编号和全局统计。普通用户可从创建工单页面发起分析。
5. 如果页面仍为空，运行只读脚本。数据库已有记录时，核对日期、前端连接的 API 和后端所用数据库。如果未收到回执或连接超时，先核对记录与服务商账单，避免重复调用。

## 统计口径

- AI 分析接口成功提交事务后才返回回执。发起远程分析前会检查用量表是否可以查询。运行中写入或提交失败时，服务商仍可能已处理请求。
- 用量表仅记调用元数据、操作人、时间、价格快照、Token 和错误码，不保存工单正文、提示词和密钥。HTTP 请求成功但模型内容无法解析时，调用成功并标记本地降级。网络故障、超时和 HTTP 错误写入失败记录。
- 每百万 Token 单价沿用 backend/.env 的 AI_INPUT_PRICE_PER_MILLION、AI_CACHED_INPUT_PRICE_PER_MILLION 和 AI_OUTPUT_PRICE_PER_MILLION。估算金额等于未缓存输入、缓存输入和输出分别乘以单价后相加，再除以一百万。缓存命中属于输入。未返回用量的请求无法准确估价。以实际账单为准。请保持同一统计库的 AI_PRICE_CURRENCY 币种一致，汇总不会做汇率换算。
- 管理员接口为 GET /api/v1/ai/admin/overview、GET /api/v1/ai/admin/records 和 GET /api/v1/ai/admin/balance。工单分析使用 POST /api/v1/ai/assist/ticket。
- 本次也修复了新建工单时自动化规则重复执行、优先级更新可能在刷新时丢失的问题。回退时还原备份的源码并重启服务即可，无需删除记录或数据表。
