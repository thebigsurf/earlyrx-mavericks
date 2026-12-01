"""FastAPI application: /api routes, request ids, structured logs, consistent errors,
and the built frontend served at / with a single-page-app fallback."""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__
from .api import router
from .counter_api import router as counter_router
from .public_alerts import router as public_router
from .patient_qa import router as patient_router
from .config import Settings
from .context import AppContext, build_context
from .errors import AppError
from .store import Store

log = logging.getLogger("earlyrx")
MAX_REQUEST_BYTES = 25 * 1024 * 1024  # 20 MB of media plus form overhead

# Origins the app really uses: Google Fonts (css + font files) and OpenStreetMap tiles. The inline script in
# index.html (theme bootstrap) and Leaflet's inline styles need 'unsafe-inline'.
CSP = ("default-src 'self'; "
       "script-src 'self' 'unsafe-inline'; "
       "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src 'self' data: https://fonts.gstatic.com; "
       "img-src 'self' data: blob: https://tile.openstreetmap.org https://*.tile.openstreetmap.org; "
       "media-src 'self' blob:; "
       "connect-src 'self'; "
       "object-src 'none'; base-uri 'self'; frame-ancestors 'none'")
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Strict-Transport-Security": "max-age=31536000",
}
_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")  # Swagger UI loads scripts from a CDN, so no CSP there


class JsonFormatter(logging.Formatter):
    """One JSON object per log line, with the request id when there is one."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {"ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"), "level": record.levelname,
                   "logger": record.name, "msg": record.getMessage()}
        for key in ("request_id", "method", "path", "status", "ms"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> None:
    root = logging.getLogger()
    if any(isinstance(h.formatter, JsonFormatter) for h in root.handlers):
        return
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root.handlers = [handler]
    root.setLevel(logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # request URLs can carry the API key


def _error(status: int, code: str, message: str, request: Request) -> JSONResponse:
    rid = getattr(request.state, "request_id", "")
    return JSONResponse({"error": {"code": code, "message": message, "request_id": rid}}, status_code=status,
                        headers={"X-Request-ID": rid})


def create_app(settings: Settings | None = None, store: Store | None = None) -> FastAPI:
    configure_logging()
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.ctx = build_context(settings, store)
        c: AppContext = app.state.ctx
        log.info("started version=%s offline=%s storage=%s", __version__, c.gemini.offline, settings.storage)
        yield

    app = FastAPI(title="EarlyRx API", version=__version__, lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["*"],
                       allow_headers=["*"], expose_headers=["X-Request-ID"])

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        request.state.request_id = rid
        started = time.perf_counter()
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > MAX_REQUEST_BYTES and request.url.path.startswith("/api"):
            return _error(413, "too_large", "That upload is too large (limit 25 MB).", request)
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        if request.url.path.startswith("/api"):
            log.info("request", extra={"request_id": rid, "method": request.method, "path": request.url.path,
                                       "status": response.status_code, "ms": int((time.perf_counter() - started) * 1000)})
        return response

    @app.middleware("http")
    async def security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        for key, value in SECURITY_HEADERS.items():
            response.headers[key] = value
        if not request.url.path.startswith(_DOCS_PATHS):
            response.headers["Content-Security-Policy"] = CSP
        else:
            response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
        return response

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError) -> JSONResponse:
        response = _error(exc.status_code, exc.code, exc.message, request)
        retry_after = getattr(exc, "retry_after_s", None)
        if retry_after:
            response.headers["Retry-After"] = str(retry_after)
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", []) if p != "body")
        return _error(422, "validation_error",
                      f"Invalid input{' at ' + where if where else ''}: {first.get('msg', '')}", request)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return _error(exc.status_code, "http_error", str(exc.detail), request)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error", extra={"request_id": getattr(request.state, "request_id", "")})
        return _error(500, "internal_error", "Something went wrong on our side. Please try again.", request)

    @app.get("/api/status", tags=["reference"])
    def status(request: Request) -> dict[str, object]:
        """Plain-words provider status for the header chips. Never includes the key itself."""
        return provider_status(request.app.state.ctx.settings)

    app.include_router(router)
    app.include_router(counter_router)
    app.include_router(public_router)
    app.include_router(patient_router)
    _mount_frontend(app, settings.frontend_dist)
    return app


def provider_status(settings: Settings) -> dict[str, object]:
    """Each voice/AI provider as 'active', 'key not set' or 'offline mode', with what the app does instead.

    The app always works without a key: the browser hears the chemist (Web Speech API), rules and labelled
    sample answers stand in for Gemini, and the browser's own voice reads orders back."""
    if settings.gemini_api_key and not settings.demo_offline:
        state = "active"
    elif settings.gemini_api_key:
        state = "offline mode"
    else:
        state = "key not set"
    live = state == "active"
    providers = [
        {"name": "Speech-to-text", "state": "active",
         "detail": "Your browser turns speech into text. "
                   + ("Recordings from other browsers are transcribed by Gemini." if live
                      else "Browsers without speech support can type instead.")},
        {"name": "Understanding", "state": state,
         "detail": "Gemini reads the order and finds unclear lines." if live
         else "Built-in rules and saved sample answers read the order."},
        {"name": "Voice reply", "state": state,
         "detail": "Gemini speaks the read-back." if live else "Your browser's own voice speaks the read-back."},
    ]
    return {"mode": "live" if live else "offline", "ready": True, "version": __version__, "providers": providers}


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    """Serve the built single-page app; unknown non-API paths fall back to index.html."""
    index = dist / "index.html"
    if not index.is_file():
        @app.get("/", include_in_schema=False)
        def no_frontend() -> dict[str, str]:
            return {"service": "EarlyRx API", "note": "The frontend has not been built yet. API docs are at /docs.",
                    "docs": "/docs", "health": "/api/health"}
        return

    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def spa(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise StarletteHTTPException(404, "No such API route.")
        candidate = (dist / full_path).resolve()
        if full_path and candidate.is_file() and dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index)


app = create_app()
