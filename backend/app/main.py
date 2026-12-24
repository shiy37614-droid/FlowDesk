import logging
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.v1.auth import router as auth_router
from app.api.v1.tickets import router as tickets_router
from app.api.v1.attachments import router as attachments_router
from app.api.v1.categories import router as categories_router
from app.api.v1.users import router as users_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.sla import router as sla_router
from app.api.v1.notifications import router as notifications_router
from app.api.v1.agent_performance import router as agent_performance_router
from app.api.v1.audit_logs import router as audit_logs_router
from app.api.v1.satisfaction import router as satisfaction_router
from app.api.v1.knowledge import router as knowledge_router
from app.api.v1.automation import router as automation_router
from app.api.v1.ai_assistant import router as ai_assistant_router
from app.api.v1.ai_agent import router as ai_agent_router
from app.api.v1.ai_management import router as ai_management_router
from app.db.session import get_db
from app.core.config import Settings, settings, validate_public_origin
from app.core.deployment import FRONTEND_DIST, dist_available, install_frontend
from app.services.file_storage_service import STORAGE_DIR

logger = logging.getLogger(__name__)


def create_app(config: Settings = settings, *, dist: Path = FRONTEND_DIST,
               storage_dir: Path = STORAGE_DIR) -> FastAPI:
    production = config.flowdesk_environment == "production"
    app = FastAPI(
        title="FlowDesk API",
        description="FlowDesk 工单管理系统后端 API",
        version="1.0.0",
        docs_url=None if production else "/docs",
        redoc_url=None if production else "/redoc",
        openapi_url=None if production else "/openapi.json",
    )
    for router in (
        auth_router, tickets_router, attachments_router, categories_router, users_router,
        dashboard_router, sla_router, notifications_router, agent_performance_router,
        audit_logs_router, satisfaction_router, knowledge_router, automation_router,
        ai_assistant_router, ai_agent_router, ai_management_router,
    ):
        app.include_router(router, prefix="/api/v1")

    if production:
        # No CORS middleware: the browser uses the same origin. Never allow '*'.
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=list({
            validate_public_origin(config.frontend_base_url), "127.0.0.1", "localhost",
        }), www_redirect=False)

        @app.middleware("http")
        async def production_headers(request: Request, call_next):
            try:
                response = await call_next(request)
            except Exception as exc:
                # Do not log request bodies, query strings, bind values or DBAPI messages.
                logger.error("Unhandled request failure (%s)", type(exc).__name__)
                response = JSONResponse({"detail": "Internal server error"}, status_code=500,
                                        headers={"Cache-Control": "no-store"})
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "no-referrer"
            if request.url.path.startswith(("/api/", "/health")):
                response.headers["Cache-Control"] = "no-store"
            return response

        @app.exception_handler(RequestValidationError)
        async def invalid_request(request: Request, exc: RequestValidationError):
            # Pydantic errors may include the submitted password or other private input.
            errors = [{"loc": error["loc"], "type": error["type"], "msg": "Invalid input"}
                      for error in exc.errors()]
            return JSONResponse({"detail": errors}, status_code=422)

    @app.get("/health", tags=["Health"], summary="健康检查")
    def health_check() -> dict[str, str]:
        return {"status": "ok", "service": "FlowDesk API", "version": "1.0.0"}

    @app.get("/health/db", tags=["Health"], summary="数据库连接检查")
    def database_health_check(db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
        try:
            db.execute(text("SELECT 1")).scalar_one()
            if production:
                return {"status": "ok"}
            database = db.execute(text("SELECT DATABASE()")).scalar_one()
            timezone = db.execute(text("SELECT @@session.time_zone")).scalar_one()
        except SQLAlchemyError as exc:
            raise HTTPException(status_code=503, detail="Database unavailable") from exc
        return {"status": "ok", "database": database, "timezone": timezone}

    @app.get("/health/ready", tags=["Health"], summary="服务就绪检查")
    def readiness_check(db: Annotated[Session, Depends(get_db)]):
        try:
            db.execute(text("SELECT 1")).scalar_one()
            if production and (not storage_dir.is_dir() or not dist_available(dist)):
                raise HTTPException(status_code=503, detail="Service unavailable")
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Service unavailable") from None
        return {"status": "ready"}

    if production:
        install_frontend(app, dist)
    return app


app = create_app()
