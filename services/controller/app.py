"""Connect the rollout operator API, browser dashboard and elected worker."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from threading import Event
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import Engine, select
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from services.controller.api import router
from services.controller.config import ControllerSettings
from services.controller.dashboard import router as dashboard_router
from services.controller.schemas import read_policy
from services.controller.worker import run_worker
from services.registry.database import make_session_factory
from services.registry.logging import configure_logging
from services.registry.models import Rollout

LOGGER = logging.getLogger(__name__)


def create_app(
    settings: ControllerSettings | None = None, *, start_worker: bool = True
) -> FastAPI:
    settings = settings or ControllerSettings()
    factory = make_session_factory(settings)
    engine = factory.kw["bind"]
    assert isinstance(engine, Engine)
    policy = read_policy(settings.controller_policy_path)
    interval = settings.controller_tick_seconds

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        stop = Event()
        worker = (
            asyncio.create_task(asyncio.to_thread(run_worker, engine, stop, interval))
            if start_worker
            else None
        )
        try:
            yield
        finally:
            if worker is not None:
                stop.set()
                await worker
            engine.dispose()

    application = FastAPI(
        title="inGen Rollout Controller", version="0.6.0", lifespan=lifespan
    )
    application.state.settings = settings
    application.state.policy = policy
    application.state.session_factory = factory
    application.include_router(router)
    application.include_router(dashboard_router)

    @application.exception_handler(HTTPException)
    async def http_error(_request: Request, exc: HTTPException) -> JSONResponse:
        request_id = str(uuid4())
        fields = (
            exc.detail
            if isinstance(exc.detail, dict)
            else {"code": "http_error", "message": str(exc.detail)}
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {**fields, "request_id": request_id},
            },
            headers={"X-Request-ID": request_id, **(exc.headers or {})},
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error(
        _request: Request, _exc: RequestValidationError
    ) -> JSONResponse:
        request_id = str(uuid4())
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "Invalid request",
                    "request_id": request_id,
                },
            },
            headers={"X-Request-ID": request_id},
        )

    @application.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/readyz")
    def ready(request: Request) -> JSONResponse:
        try:
            with request.app.state.session_factory() as db:
                db.execute(select(Rollout.id).limit(1))
        except SQLAlchemyError:
            LOGGER.warning("Rollout controller database is unavailable")
            return JSONResponse(status_code=503, content={"status": "not_ready"})
        return JSONResponse(content={"status": "ready"})

    return application


def app_factory() -> FastAPI:
    configure_logging()
    return create_app()
