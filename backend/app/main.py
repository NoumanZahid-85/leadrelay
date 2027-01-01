import json
import time
from collections import deque
from contextlib import asynccontextmanager
from threading import Lock

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from app import service
from app.config import Settings
from app.db import connect
from app.dispatch import dispatch_pending
from app.models import InternalReceipt
from app.schemas import Callback, DemoAction, DemoEvent, JobRequest, Reconcile
from app.security import digest, verify


class BodyLimit:
    """Enforce the actual streamed body length, including chunked requests."""

    def __init__(self, app, limit=4096):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        chunks, size = [], 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            size += len(message.get("body", b""))
            if size > self.limit:
                return await JSONResponse({"detail": "Body exceeds 4 KiB"}, 413)(
                    scope, receive, send
                )
            chunks.append(message)
            if not message.get("more_body", False):
                break
        position = 0

        async def replay():
            nonlocal position
            if position < len(chunks):
                message = chunks[position]
                position += 1
                return message
            return await receive()

        await self.app(scope, replay, send)


def create_app(settings=None, *, intake_key=None):
    settings = settings or Settings()
    if intake_key is None and settings.business_id != "demo":
        raise ValueError("Business intake requires authentication")
    if intake_key is not None and (
        len(intake_key) < 32
        or intake_key in (settings.internal_signing_key, settings.n8n_signing_key)
    ):
        raise ValueError("Use a separate intake key")

    async def authenticate(request: Request):
        raw = await request.body()
        event = verify(intake_key, request.url.path, request.headers, raw)
        body = await request.json()
        if not isinstance(body, dict) or body.get("event_id") != event:
            raise HTTPException(401, "Event mismatch")

    event_dependencies = [Depends(authenticate)] if intake_key else []
    engine, sessions = connect(settings.database_url, business_id=settings.business_id)

    @asynccontextmanager
    async def lifespan(app):
        yield
        engine.dispose()

    app = FastAPI(title="LeadRelay synthetic demo", lifespan=lifespan)
    app.state.sessions = sessions
    app.state.engine = engine
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.allowed_origin],
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.add_middleware(BodyLimit)
    recent, burst_lock = deque(), Lock()

    @app.exception_handler(SQLAlchemyError)
    async def storage_unavailable(request, exc):
        # Neither connection strings nor SQL parameter values enter responses.
        return JSONResponse({"detail": "Storage unavailable; acceptance not confirmed"}, 503)

    @app.exception_handler(ValidationError)
    async def invalid_body(request, exc):
        return JSONResponse({"detail": "Invalid request body"}, 422)

    @app.exception_handler(json.JSONDecodeError)
    async def invalid_json(request, exc):
        return JSONResponse({"detail": "Invalid JSON"}, 422)

    def writable():
        if not settings.demo_enabled:
            raise HTTPException(503, "Demo writes are disabled")
        with burst_lock:
            stamp = time.monotonic()
            while recent and recent[0] < stamp - 60:
                recent.popleft()
            if len(recent) >= 30:
                raise HTTPException(429, "Demo is busy; try again later")
            recent.append(stamp)

    def token(request):
        auth = request.headers.get("authorization", "")
        if not auth.startswith("Bearer ") or len(auth) > 200:
            raise HTTPException(401, "Demo session required")
        return auth[7:]

    @app.get("/health")
    def health():
        return {"status": "ok", "synthetic": True}

    @app.post("/demo/events", status_code=202, dependencies=event_dependencies)
    def events(event: DemoEvent, background: BackgroundTasks):
        writable()
        try:
            with sessions.begin() as db:
                result = service.accept(db, event, settings)
        except IntegrityError:
            # Concurrent identical receipts meet at the unique index. The failed
            # transaction (including quota increment) rolls back before rereading.
            with sessions.begin() as db:
                result = service.accept(db, event, settings)
        background.add_task(dispatch_receipts)
        return result

    def dispatch_receipts():
        try:
            dispatch_pending(sessions, settings)
        except SQLAlchemyError:
            pass  # The receipt is committed; dispatch recovery remains possible.

    @app.get("/demo/status")
    def demo_status(request: Request):
        with sessions.begin() as db:
            return service.status(db, service.authorize(db, token(request)))

    @app.post("/demo/actions")
    def actions(action: DemoAction, request: Request):
        writable()
        with sessions.begin() as db:
            lead = service.authorize(db, token(request))
            if lead.actions >= 10:
                raise HTTPException(429, "Session action limit reached")
            lead.actions += 1
            if action.action == "duplicate":
                service.audit(db, lead.id, "duplicate")
                return {"receipt_id": lead.id, "duplicate": True}
            return service.suppress(db, lead, action.action)

    def internal_work(path, event_id, raw, body):
        schema = {
            "/internal/route": JobRequest,
            "/internal/deliver": JobRequest,
            "/internal/callback": Callback,
            "/internal/reconcile": Reconcile,
        }[path]
        parsed = schema.model_validate(body)
        fingerprint = digest(path.encode() + b"\n" + raw)
        with sessions.begin() as db:
            # Insert the event claim first: concurrent replays wait on the unique
            # key, and all resulting effects commit in this same transaction.
            tenant = db.info["business"]
            previous = db.get(InternalReceipt, (tenant, event_id))
            if previous:
                if previous.payload_hash != fingerprint:
                    raise HTTPException(409, "Internal event ID conflict")
                return previous.response
            receipt = InternalReceipt(
                tenant=tenant, event_id=event_id, payload_hash=fingerprint, response={}
            )
            db.add(receipt)
            db.flush()
            if path == "/internal/route":
                result = service.route(db, str(parsed.job_id))
            elif path == "/internal/deliver":
                result = service.deliver(db, str(parsed.job_id))
            elif path == "/internal/callback":
                result = service.suppress(
                    db, service.lock_lead(db, str(parsed.lead_id)), parsed.action
                )
            else:
                result = service.reconcile(db, parsed)
            receipt.response = result
        return result

    async def internal(request: Request):
        raw = await request.body()
        event_id = verify(settings.internal_signing_key, request.url.path, request.headers, raw)
        if not settings.demo_enabled:
            raise HTTPException(503, "Demo writes are disabled")
        body = json.loads(raw)
        try:
            result = await run_in_threadpool(internal_work, request.url.path, event_id, raw, body)
        except IntegrityError:
            result = await run_in_threadpool(internal_work, request.url.path, event_id, raw, body)
        if request.url.path == "/internal/reconcile" and body.get("actor") == "owner":
            await run_in_threadpool(dispatch_pending, sessions, settings)
        return result

    for path in ("route", "deliver", "callback", "reconcile"):
        app.add_api_route(f"/internal/{path}", internal, methods=["POST"])
    return app


def application():
    return create_app()
