# V1.0 本地更新与封存指南

本包为 V1.0.0 候选源码，不包含真实环境配置、运行数据、Git 历史、依赖或构建产物。**优先使用增量更新包，勿删除或整体替换 E:\FlowDesk。** 更新仅涉及文档、版本元数据、测试和忽略规则；无需迁移数据库、重新安装依赖或恢复数据。

## 1. 一次更新

将增量更新包解压到项目外任意目录，在解压后的目录运行 `powershell -NoProfile -ExecutionPolicy Bypass -File .\Apply-FlowDesk-V1.ps1 -ProjectRoot E:\FlowDesk`。脚本先核对原文件 SHA256、备份即将替换的文件，再复制更新并校验；如原文件自上传后改变则停止，不覆盖。脚本不执行 Git 提交、SQL、删除或服务重启。

## 2. 本机生效与版本确认

API 版本改为 1.0.0；已运行进程仍可能显示旧版本，需在维护窗口按 [L07](FlowDesk-L07.md) 原方式重启后查看 `/health`、`/health/db`、`/health/ready`。已有 dist 的业务功能不变；若需要重新生成构建产物，在 `frontend` 使用现有依赖运行 `npm run build`。不要对已初始化库重复执行 SQL。保留 `E:\FlowDesk-deploy`、`E:\FlowDesk-backups`、`E:\FlowDesk-restore`。

## 3. Git 封存（项目负责人决定）

在 `E:\FlowDesk` 检查 `git status --short`、`git diff --stat`、`git ls-files`；确认未跟踪的业务源码与文档也纳入提交，确认没有 `.env`、`.env.production`、附件、备份、日志或其他秘密。历史补丁和临时文件保留在本机但不纳入本次提交。核对已有暂存内容；在确认范围后可执行：

```powershell
cd E:\FlowDesk
git add -A
git diff --cached --stat
git diff --cached --name-only
# 仅在确认无敏感文件、无意外删除，且接受已知遗留项后：
git commit -m "release: archive FlowDesk v1.0.0"
git tag -a v1.0.0 -m "FlowDesk V1.0.0 local baseline; known limitations documented"
```

如标签已存在，停止核对，不强制覆盖。不要自动推送；本包不包含 Git 历史，无法证明历史从未包含凭据。正式封存应记录提交哈希、标签、备份路径及遗留项确认。外部生产发布前完成风险清单中对应的门槛。

## 4. 回滚

更新脚本输出项目外备份目录；若需回滚，只恢复其中原文件，新增文件按清单人工核对后处理。不要用源码包覆盖运行时配置、数据库、附件或 `.git`。
