"""Same-origin production assets and lightweight readiness checks."""
from pathlib import Path
import re

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import BACKEND_DIR

FRONTEND_DIST = BACKEND_DIR.parent / "frontend" / "dist"
# Explicit Vue history entry points; never turn missing APIs/assets into HTML.
SPA_ROUTES = frozenset({
    "", "login", "register", "ticket-report", "tickets", "tickets/create",
    "my-tickets", "settings/sla", "agent-performance", "my-performance",
    "satisfaction", "my-satisfaction", "users", "audit-logs", "ai-agent",
    "ai-management", "settings/automation", "knowledge", "notifications", "settings/email",
})


def dist_available(dist: Path) -> bool:
    index, assets = dist / "index.html", dist / "assets"
    return (not dist.is_symlink() and not index.is_symlink() and not assets.is_symlink()
            and index.is_file() and assets.is_dir())


def install_frontend(app: FastAPI, dist: Path) -> None:
    if not dist_available(dist):
        raise RuntimeError("Production frontend missing; run npm ci and npm run build")
    # Only the generated assets and two explicit public entry points are exposed.
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="frontend-assets")

    @app.api_route("/favicon.ico", methods=["GET", "HEAD"], include_in_schema=False)
    def favicon():
        path = dist / "favicon.ico"
        if not path.is_file() or path.is_symlink():
            raise HTTPException(status_code=404, detail="Not Found")
        return FileResponse(path)

    @app.api_route("/{spa_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def frontend(spa_path: str):
        route = spa_path.rstrip("/")
        if route not in SPA_ROUTES and not re.fullmatch(r"tickets/[0-9]+", route):
            raise HTTPException(status_code=404, detail="Not Found")
        return FileResponse(dist / "index.html", media_type="text/html",
                            headers={"Cache-Control": "no-store"})
