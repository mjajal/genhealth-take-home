"""Order CRUD and PDF upload. Every query is scoped to the current user; anyone else's order is a 404."""

import contextlib
import hashlib
import io
import logging
import threading
import time
import uuid
from datetime import datetime
from datetime import time as dtime
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from pypdf import PdfReader
from sqlmodel import Session, func, select, text

from app import config
from app.auth import CurrentUser
from app.db import get_session
from app.extractor import Extractor, get_extractor
from app.models import Order, OrderIn, OrderOut, UploadAttempt, utcnow
from app.validation import FIELDS, InvalidValue, accept, clean_manual, compute_issues, status_for

router = APIRouter(prefix="/orders", tags=["orders"])
log = logging.getLogger("orders")
SessionDep = Annotated[Session, Depends(get_session)]


def _fail(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message, "retryable": False})


def _refresh(order: Order) -> None:
    values = {f: getattr(order, f) for f in FIELDS}
    order.issues = compute_issues(values, order.field_origins, order.extraction)
    order.status = status_for(values, order.issues)
    order.updated_at = utcnow()


def _apply(order: Order, body: OrderIn) -> None:
    """Only the keys the client sent: omitted = unchanged, null = emptied, a value = set by a person."""
    origins = dict(order.field_origins)
    for f in body.model_fields_set:
        try:
            value = clean_manual(f, getattr(body, f))
        except InvalidValue as e:
            raise HTTPException(422, {"code": e.code, "field": e.field, "message": str(e)}) from None
        setattr(order, f, value)
        origins[f] = "manual" if value is not None else None
    order.field_origins = origins


def _owned(session: Session, user, order_id: uuid.UUID, lock: bool = False) -> Order:
    q = select(Order).where(Order.id == order_id, Order.owner_id == user.id)
    # lock: row lock (SELECT ... FOR UPDATE on Postgres) so concurrent edits are applied one after the other and
    # issues/origins are recomputed from the latest values. SQLite ignores it; SQLite is only for local runs.
    order = session.exec(q.with_for_update() if lock else q).first()
    if not order:
        raise HTTPException(404, "Order not found")
    return order


@router.post("", status_code=201, response_model=OrderOut)
def create_order(body: OrderIn, user: CurrentUser, session: SessionDep):
    order = Order(owner_id=user.id)
    _apply(order, body)
    _refresh(order)
    session.add(order)
    session.commit()
    log.info("order created order_id=%s user_id=%s status=%s", order.id, user.id, order.status)
    return order


@router.get("", response_model=list[OrderOut])
def list_orders(user: CurrentUser, session: SessionDep, status: str | None = None,
                limit: Annotated[int, Query(ge=1, le=100)] = 50, offset: Annotated[int, Query(ge=0)] = 0):
    q = select(Order).where(Order.owner_id == user.id)
    if status:
        q = q.where(Order.status == status)
    return session.exec(q.order_by(Order.created_at.desc()).offset(offset).limit(limit)).all()


@router.get("/{order_id}", response_model=OrderOut)
def get_order(order_id: uuid.UUID, user: CurrentUser, session: SessionDep):
    return _owned(session, user, order_id)


@router.patch("/{order_id}", response_model=OrderOut)
def update_order(order_id: uuid.UUID, body: OrderIn, user: CurrentUser, session: SessionDep):
    order = _owned(session, user, order_id, lock=True)
    _apply(order, body)
    _refresh(order)
    session.add(order)
    session.commit()
    log.info("order updated order_id=%s user_id=%s status=%s", order.id, user.id, order.status)
    return order


@router.delete("/{order_id}", status_code=204)
def delete_order(order_id: uuid.UUID, user: CurrentUser, session: SessionDep):
    session.delete(_owned(session, user, order_id))
    session.commit()
    log.info("order deleted order_id=%s user_id=%s", order_id, user.id)
    return Response(status_code=204)


def _check_pdf(data: bytes, content_type: str | None) -> int:
    """Upload checks that run before any model call. Returns the page count."""
    if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise _fail(413, "file_too_large", f"PDF is larger than {config.MAX_UPLOAD_MB} MB")
    if content_type not in ("application/pdf", "application/octet-stream") or not data.startswith(b"%PDF-"):
        raise _fail(415, "not_a_pdf", "Upload a PDF file")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise _fail(422, "password_protected", "The PDF is password-protected")
        pages = len(reader.pages)
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001  untrusted file: pypdf raises many error types on malformed input
        raise _fail(422, "unreadable_pdf", "The PDF could not be read") from None
    if pages > config.MAX_PAGES:
        raise _fail(413, "too_many_pages", f"PDF has more than {config.MAX_PAGES} pages")
    return pages


QUOTA_LOCK_KEY = 7_284_635_190  # any fixed 64-bit number; names the advisory lock for upload reservations
_local_quota_lock = threading.Lock()  # SQLite (local runs, tests) has no advisory locks


def _count_today(session: Session, user_id=None) -> int:
    since = datetime.combine(utcnow().date(), dtime.min)  # UTC day
    q = select(func.count()).select_from(UploadAttempt).where(UploadAttempt.created_at >= since)
    if user_id is not None:
        q = q.where(UploadAttempt.user_id == user_id)
    return session.exec(q).one()


def _reserve_quota(session: Session, user) -> None:
    """Reserve one model call against both daily caps, atomically, and commit before the model is called.

    Postgres: pg_advisory_xact_lock serializes every reservation (count + insert) across all workers and
    instances; the lock is released by the commit. So concurrent uploads can never take more than the cap.
    A reservation is a model call: it counts even if the call then fails or times out. Uploads rejected
    before this point (not a PDF, too big, password-protected...) never get here, so they use nothing."""
    postgres = session.get_bind().dialect.name == "postgresql"
    lock = contextlib.nullcontext() if postgres else _local_quota_lock
    with lock:
        if postgres:
            session.exec(text("SELECT pg_advisory_xact_lock(:k)").bindparams(k=QUOTA_LOCK_KEY))
        if _count_today(session, user.id) >= config.USER_DAILY_UPLOADS:
            session.rollback()  # ends the transaction, releasing the lock
            raise HTTPException(429, {"code": "user_quota", "retryable": True,
                                      "message": f"Daily limit of {config.USER_DAILY_UPLOADS} extractions reached"})
        if _count_today(session) >= config.GLOBAL_DAILY_UPLOADS:
            session.rollback()
            raise HTTPException(429, {"code": "global_quota", "retryable": True,
                                      "message": "The service's daily extraction limit is reached; try tomorrow"})
        session.add(UploadAttempt(user_id=user.id))
        session.commit()  # reservation is durable before the model call; releases the advisory lock


@router.post("/upload", status_code=201, response_model=OrderOut)
def upload_order(file: Annotated[UploadFile, File(description="Order PDF (scanned fax is fine)")],
                 user: CurrentUser, session: SessionDep,
                 extractor: Annotated[Extractor, Depends(get_extractor)]):
    # A plain def: FastAPI runs it in a worker thread, so the blocking model call doesn't stall the event loop.
    started = time.monotonic()
    data = file.file.read(config.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    pages = _check_pdf(data, file.content_type)
    _reserve_quota(session, user)
    extraction = extractor.extract(data)  # ExtractionFailed → error response, no order (see main.py)
    values, record = accept(extraction, pages)
    order = Order(owner_id=user.id, extraction=record, source_filename=(file.filename or "")[:255] or None,
                  source_sha256=hashlib.sha256(data).hexdigest(), source_pages=pages,
                  field_origins={f: "extracted" if v is not None else None for f, v in values.items()}, **values)
    _refresh(order)
    session.add(order)
    session.commit()
    log.info("order uploaded order_id=%s user_id=%s status=%s pages=%d seconds=%.1f",
             order.id, user.id, order.status, pages, time.monotonic() - started)
    return order
