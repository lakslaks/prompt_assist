"""Prompt Engine — FastAPI application entry point.

Routing:
  /v1/   — versioned API surface, callable from external frameworks
  /ui/   — HTMX workbench (no auth required)
  /static/ — static assets

Auth:
  All /v1/ routes require X-API-Key when any key is configured.
  If no keys exist (dev / first-run), auth is skipped.

Rate limiting:
  Per-key sliding window, configured in config.yaml.
"""

from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.openapi.utils import get_openapi
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from engine.api import classes, execute, pipelines
from engine.api.auth import (
    AuthDisabled,
    generate_key,
    reload_keys,
    require_api_key,
)
from engine.api.rate_limit import rate_limit_dependency
from engine.ui.routes_classes import router as ui_classes_router
from engine.ui.routes_pipelines import router as ui_pipelines_router
from engine.utils.config_loader import config

_STATIC_DIR = Path(__file__).parent.parent / "ui" / "static"
_KEYS_FILE = Path(__file__).parent.parent.parent / "api_keys.yaml"

app = FastAPI(
    title=config.engine.name,
    version=config.engine.version,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    description=(
        "Prompt composition engine. "
        "Authenticate with `X-API-Key` header on all `/v1/` routes."
    ),
)


# ---------------------------------------------------------------------------
# Rate-limit middleware — applies to all /v1/ requests
# ---------------------------------------------------------------------------

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request as StarletteRequest
from starlette.responses import JSONResponse

class RateLimitMiddleware(BaseHTTPMiddleware):
    """Sliding-window rate limiter for /v1/ routes."""

    async def dispatch(self, request: StarletteRequest, call_next):
        if not request.url.path.startswith("/v1/"):
            return await call_next(request)

        key = request.headers.get("X-API-Key") or (
            request.client.host if request.client else "unknown"
        )
        try:
            from engine.api.rate_limit import check_rate_limit
            check_rate_limit(key)
        except Exception as exc:
            from fastapi import HTTPException
            if hasattr(exc, "status_code") and exc.status_code == 429:
                return JSONResponse(
                    status_code=429,
                    content={"detail": exc.detail},
                    headers=exc.headers or {},
                )
            raise
        return await call_next(request)

app.add_middleware(RateLimitMiddleware)


app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")


# ---------------------------------------------------------------------------
# Auth + rate-limit dependency bundle for all /v1/ routers
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# /v1/ API routers
# ---------------------------------------------------------------------------

app.include_router(
    classes.router,
    prefix="/v1/classes",
    tags=["Prompt Classes"],
    dependencies=[Depends(require_api_key)],
)
app.include_router(
    pipelines.router,
    prefix="/v1/pipelines",
    tags=["Pipelines"],
    dependencies=[Depends(require_api_key)],
)
app.include_router(
    execute.router,
    prefix="/v1/execute",
    tags=["Execute"],
    dependencies=[Depends(require_api_key)],
)

# ---------------------------------------------------------------------------
# UI routers — no auth, served only from localhost in production
# ---------------------------------------------------------------------------

app.include_router(ui_classes_router,   prefix="/ui/classes",   tags=["UI — Library"])
app.include_router(ui_pipelines_router, prefix="/ui/pipelines", tags=["UI — Pipelines"])


# ---------------------------------------------------------------------------
# Key management endpoints
# ---------------------------------------------------------------------------

@app.get("/v1/keys/generate", tags=["Auth"], include_in_schema=True)
def generate_api_key() -> dict:
    """Generate a new API key string.

    The key is NOT saved automatically — copy it into api_keys.yaml
    and call /v1/keys/reload to activate it.
    """
    return {"key": generate_key()}


@app.post("/v1/keys/reload", tags=["Auth"], include_in_schema=True)
def reload_api_keys() -> dict:
    """Reload api_keys.yaml without restarting the server."""
    reload_keys()
    return {"reloaded": True}


# ---------------------------------------------------------------------------
# Health + root
# ---------------------------------------------------------------------------

@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse(url="/ui/classes")


@app.get("/health", tags=["System"])
def health() -> dict:
    """Health check — no auth required."""
    return {
        "status": "ok",
        "version": config.engine.version,
        "auth": "enabled" if _KEYS_FILE.exists() else "dev-mode",
    }


@app.get("/api/spec", tags=["System"], include_in_schema=False)
def openapi_spec() -> dict:
    """Return the raw OpenAPI spec as JSON — for plugin consumers."""
    return get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )
