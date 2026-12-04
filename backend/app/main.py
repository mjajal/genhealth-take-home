"""DME order-intake API. See README.md and docs/03-plan.md."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session, text

from app import auth, config, orders
from app.db import get_session, init_db
from app.extractor import ExtractionFailed

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("orders")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="GenHealth DME Order Intake",
    version="0.1.0",
    description="Upload a faxed DME order PDF; Claude extracts the patient and ordering provider, deterministic "
    "checks decide what is saved, and anything uncertain is left empty and flagged for review. "
    "Register, then use **Authorize** with your email and password.",
    lifespan=lifespan,
)
app.include_router(auth.router)
app.include_router(orders.router)

SessionDep = Annotated[Session, Depends(get_session)]
UPLOAD_PATH = "/orders/upload"


@app.middleware("http")
async def limit_upload_size(request: Request, call_next):
    """Reject oversized uploads from the header, before the body is read or spooled."""
    if request.method == "POST" and request.url.path == UPLOAD_PATH:
        length = request.headers.get("content-length")
        detail = None
        if length is None:
            status, detail = 411, {"code": "length_required", "message": "Content-Length header required"}
        elif not length.isdigit() or int(length) > (config.MAX_UPLOAD_MB + 1) * 1024 * 1024:  # +1 MB multipart
            status, detail = 413, {"code": "file_too_large", "message": f"PDF is larger than {config.MAX_UPLOAD_MB} MB"}
        if detail:
            return JSONResponse(status_code=status, content={"detail": detail | {"retryable": False}})
    return await call_next(request)


@app.exception_handler(ExtractionFailed)
async def extraction_failed(_: Request, e: ExtractionFailed):
    status = {"extraction_refused": 422, "extraction_unavailable": 503}.get(e.code, 502)
    log.warning("extraction failed code=%s", e.code)  # no document content in e
    return JSONResponse(status_code=status,
                        content={"detail": {"code": e.code, "message": e.message, "retryable": e.retryable}})


@app.get("/health", tags=["health"])
def health(session: SessionDep):
    try:
        session.exec(text("SELECT 1"))
    except Exception:
        log.exception("health: database check failed")
        return JSONResponse(status_code=503, content={"ok": False, "database": "down"})
    return {"ok": True, "database": "up", "version": config.VERSION}


def mount_frontend(application: FastAPI, directory: Path) -> bool:
    """Serve the built frontend at / when it exists (it does in the Docker image). Mounted last, so every API
    route above, /docs and /health keep their behaviour. Without the folder (tests, native run) nothing changes."""
    if not (directory / "index.html").is_file():
        return False
    application.mount("/", StaticFiles(directory=directory, html=True), name="frontend")
    return True


mount_frontend(app, Path(__file__).resolve().parent.parent / "static")
