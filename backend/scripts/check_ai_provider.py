"""Check configured OpenAI-compatible AI provider without exposing credentials."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx

from app.core.config import settings


def main() -> int:
    if not settings.ai_enabled:
        print("AI_ENABLED=false：远程 AI 未启用。")
        return 2

    api_key = settings.ai_api_key.get_secret_value().strip() if settings.ai_api_key else ""
    if not api_key:
        print("未配置 AI_API_KEY。请在 backend/.env 中设置 API Key。")
        return 2

    base_url = settings.ai_api_base_url.rstrip("/")
    models_url = f"{base_url}/models"
    headers = {"Authorization": f"Bearer {api_key}"}

    try:
        response = httpx.get(models_url, headers=headers, timeout=settings.ai_timeout_seconds)
        response.raise_for_status()
        payload = response.json()
        model_ids = {
            item.get("id")
            for item in payload.get("data", [])
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }
    except httpx.HTTPStatusError as exc:
        print(f"AI 服务返回 HTTP {exc.response.status_code}。请检查 API Key、账户额度和 API 权限。")
        return 1
    except (httpx.RequestError, ValueError) as exc:
        print(f"无法连接或解析 AI 服务响应（{type(exc).__name__}）。请检查 AI_API_BASE_URL 和网络。")
        return 1

    print("AI 服务连接成功。")
    if settings.ai_model in model_ids:
        print(f"模型可用：{settings.ai_model}")
        return 0

    print(f"连接成功，但模型列表中未找到配置模型：{settings.ai_model}")
    if model_ids:
        print("服务端可用模型：" + ", ".join(sorted(model_ids)))
    return 1


if __name__ == "__main__":
    sys.exit(main())
