import logging
import threading
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.api import account, auth, chat, documents, graph, insights, memories, search
from app.core import ratelimit
from app.core.config import ROOT, configure_logging, get_settings
from app.core.db import session_factory
from app.core.security import client_ip

configure_logging()


@asynccontextmanager
async def lifespan(_: FastAPI):
    stop, thread = threading.Event(), None
    if get_settings().inline_worker:
        from sqlalchemy import update

        from app.models import ProcessingJob
        from app.services import worker
        if get_settings().is_sqlite:  # one process: anything still 'running' was cut off by a restart
            with session_factory()() as db:
                db.execute(update(ProcessingJob).where(ProcessingJob.status == "running").values(status="queued"))
                db.commit()
        thread = threading.Thread(target=worker.loop, args=(stop,), daemon=True, name="recallx-worker")
        thread.start()
    yield
    stop.set()
    if thread:
        thread.join(timeout=5)
    from app.embeddings import store
    if store.client.cache_info().currsize:
        store.client().close()
        store.client.cache_clear()
        store.collection.cache_clear()


settings = get_settings()
production = settings.environment == "production"
app = FastAPI(title="RecallX AI", version="1.0.0", lifespan=lifespan, docs_url=None if production else "/api/docs",
              openapi_url=None if production else "/api/openapi.json", redoc_url=None)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["Authorization", "Content-Type"])


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.url.path.startswith("/api/") and request.url.path != "/api/health":
        length = request.headers.get("content-length", "0")
        if length.isdigit() and int(length) > settings.max_upload_mb * 1024 * 1024 * 10:
            return JSONResponse({"detail": "The upload is too large"}, 413)
        from starlette.concurrency import run_in_threadpool
        if not await run_in_threadpool(ratelimit.allowed, f"ip:{client_ip(request)}", settings.rate_limit_per_minute):
            return JSONResponse({"detail": "Too many requests"}, 429, headers={"Retry-After": "60"})
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


api = APIRouter(prefix="/api")
for module in (auth, documents, search, chat, memories, graph, insights, account):
    api.include_router(module.router)


@api.get("/health", tags=["health"])
def health() -> dict:
    from app.embeddings import store
    try:
        with session_factory()() as db:
            db.execute(text("SELECT 1"))
        store.client().get_collections()
    except Exception:
        logging.getLogger("recallx").exception("Health check failed")
        raise HTTPException(503, "A storage service is unavailable") from None
    return {"status": "ok"}


app.include_router(api)

# Lite mode: the built frontend is served by the API itself, so one process and one port are enough.
# With Docker Compose, Caddy serves these files instead.
DIST = ROOT / "frontend" / "dist"
CSP = ("default-src 'self'; img-src 'self' data: blob:; font-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; "
       "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        file = (DIST / path).resolve()
        found = path and file.is_relative_to(DIST.resolve()) and file.is_file()
        return FileResponse(file if found else DIST / "index.html", headers={"Content-Security-Policy": CSP, "Cache-Control": "no-cache"})
