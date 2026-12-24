# FlowDesk 智能工单助手（UI 2.5 · DeepSeek 接入）

## 功能范围

- 根据工单标题、描述和数据库分类推荐分类；
- 推荐 LOW、NORMAL 或 HIGH 优先级；
- 提取关键词、生成摘要和初步排查步骤；
- 从已发布知识库文章中推荐相关内容；
- 推荐结果需由用户或 Agent 确认，不会自动创建、分派或修改工单。

## 默认隐私模式

默认 `AI_ENABLED=false`，系统只运行本地规则分析。工单文本不会发送到外部 AI 服务，也不需要 API Key。

## DeepSeek API 配置

在 `backend/.env` 中配置（不要把真实 API Key 提交到 Git 或发到聊天中）：

```dotenv
AI_ENABLED=true
AI_API_BASE_URL=https://api.deepseek.com
AI_API_KEY=replace_with_your_deepseek_api_key
AI_MODEL=deepseek-flash
AI_TIMEOUT_SECONDS=45
```

FlowDesk 会请求：`https://api.deepseek.com/chat/completions`。`AI_API_BASE_URL` 应填写根地址，不要在末尾添加 `/chat/completions`。DeepSeek 当前官方模型标识为 `deepseek-flash`，其服务指向 DeepSeek-V4.1-Flash-1214。

远程调用会发送工单标题、描述以及可用分类的 ID、名称和说明。不会发送 API Key 到浏览器。请遵守组织的数据处理要求，并避免在工单内容中填写密码、访问令牌、个人敏感信息等不必要内容。

请求使用 JSON Output，要求模型返回结构化字段；分类 ID 会与数据库分类进行校验，优先级只接受 LOW、NORMAL、HIGH。分类和优先级建议仍需人工确认。远程服务超时、连接失败、HTTP 错误或响应无法解析时，会自动回退到本地规则分析，并在结果中给出安全的排查提示。

## API

- `POST /api/v1/ai/assist/ticket`
- 要求登录；所有已登录角色均可调用。
- 请求字段：`title`、`description`、可选 `current_category_id`。
- 该接口只生成建议，不写入工单或审计数据。

## 验收步骤

1. 在 `backend/.env` 设置 DeepSeek 配置并保存；
2. 重启后端，让进程重新加载 `.env`；
3. 在 `backend` 目录运行 `python scripts/check_ai_provider.py`，确认 API Key、网络和模型标识可用；
4. 登录 FlowDesk，进入「创建工单」，填写标题和描述，点击「开始分析」；
5. 结果应显示「AI 模型分析」，而不是「本地规则分析」或「本地规则兜底」；
6. 检查推荐分类、优先级、关键词和排查步骤；
7. 确认点击「采纳分类与优先级」只回填表单，不会自动提交工单；
8. 暂时关闭网络或配置无效的模型地址，确认仍能回退到本地分析。
