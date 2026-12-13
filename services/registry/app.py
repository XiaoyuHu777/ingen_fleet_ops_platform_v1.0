"""Compose the fleet and artifact registry API with dependency readiness probes."""

import asyncio
import logging
import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException
from starlette.middleware.base import RequestResponseEndpoint

from services.registry.api_v1 import router
from services.registry.artifact_api import router as artifact_router
from services.registry.artifact_store import ArtifactStore, MinioArtifactStore
from services.registry.azure_store import AzureArtifactStore
from services.registry.checks import (
    DependencyChecks,
    LiveDependencyChecks,
    minio_client,
)
from services.registry.config import Settings
from services.registry.database import make_session_factory
from services.registry.logging import configure_logging, request_id
from services.registry.metrics import router as metrics_router
from services.registry.probes import ProbeRunner

logger = logging.getLogger(__name__)
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def create_app(
    settings: Settings | None = None,
    checks: DependencyChecks | None = None,
    artifact_store: ArtifactStore | None = None,
) -> FastAPI:
    settings = settings or Settings()
    azure_store = None
    if settings.artifact_store_backend == "azure" and (
        artifact_store is None or checks is None
    ):
        azure_store = AzureArtifactStore.from_settings(settings)
    probes = checks or LiveDependencyChecks(
        settings, azure_store.probe if azure_store is not None else None
    )
    runner = ProbeRunner()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            runner.close()

    application = FastAPI(
        title="InGen Fleet Registry Foundation", version="0.1.0", lifespan=lifespan
    )

    application.state.settings = settings
    token_file = settings.registry_metrics_token_file
    application.state.metrics_token = (
        token_file.read_bytes().strip() if token_file is not None else b""
    )
    application.state.session_factory = make_session_factory(settings)
    application.state.artifact_store = (
        artifact_store
        or azure_store
        or MinioArtifactStore(minio_client(settings), settings.artifact_bucket)
    )
    application.include_router(router)
    application.include_router(artifact_router)
    application.include_router(metrics_router)

    @application.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        detail = (
            exc.detail
            if isinstance(exc.detail, dict)
            else {"code": "http_error", "message": str(exc.detail)}
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {**detail, "request_id": request_id.get()}},
            headers=exc.headers,
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "Invalid request",
                    "request_id": request_id.get(),
                }
            },
        )

    @application.middleware("http")
    async def correlate_request(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        supplied = request.headers.get("X-Request-ID", "")
        correlation = (
            supplied if REQUEST_ID_PATTERN.fullmatch(supplied) else str(uuid4())
        )
        token = request_id.set(correlation)
        started = perf_counter()
        try:
            artifact_upload = (
                request.method == "POST"
                and request.url.path.rstrip("/") == "/v1/artifacts"
            )
            if request.url.path.startswith("/v1/") and not artifact_upload:
                limit = 2048 if request.url.path.endswith("/heartbeat") else 65536
                chunks = []
                size = 0
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > limit:
                        return JSONResponse(
                            status_code=413,
                            content={
                                "error": {
                                    "code": "body_too_large",
                                    "message": "Request body exceeds limit",
                                    "request_id": correlation,
                                }
                            },
                            headers={"X-Request-ID": correlation},
                        )
                    chunks.append(chunk)
                request._body = b"".join(chunks)
            response = await call_next(request)
            response.headers["X-Request-ID"] = correlation
            duration_ms = round((perf_counter() - started) * 1000, 2)
            logger.info(
                "%s %s status=%s duration_ms=%.2f",
                request.method,
                request.url.path,
                response.status_code,
                duration_ms,
                extra={
                    "request_id": correlation,
                    "robot_id": getattr(request.state, "robot_id", "-"),
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": duration_ms,
                },
            )
            return response
        except Exception:
            logger.exception(
                "Request failed",
                extra={
                    "request_id": correlation,
                    "robot_id": getattr(request.state, "robot_id", "-"),
                    "method": request.method,
                    "path": request.url.path,
                    "status": 500,
                    "duration_ms": round((perf_counter() - started) * 1000, 2),
                },
            )
            return JSONResponse(
                status_code=500,
                content={
                    "error": {
                        "code": "internal_error",
                        "message": "Internal server error",
                        "request_id": correlation,
                    }
                },
                headers={"X-Request-ID": correlation},
            )
        finally:
            request_id.reset(token)

    @application.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/readyz")
    async def ready() -> JSONResponse:
        dependencies: dict[str, str] = {}

        async def check(name: str, probe: Callable[[], None]) -> None:
            try:
                await runner.run(probe)
                dependencies[name] = "ok"
            except Exception:
                # Never log raw connection errors, which can contain credentials.
                dependencies[name] = "unavailable"
                logger.warning("Readiness dependency unavailable: %s", name)

        checks = (
            ("database", probes.database),
            ("object_store", probes.object_store),
        )
        try:
            await asyncio.wait_for(
                asyncio.gather(*(check(name, probe) for name, probe in checks)),
                timeout=settings.readiness_deadline_seconds,
            )
        except TimeoutError:
            for name, _ in checks:
                dependencies.setdefault(name, "timeout")
            logger.warning("Readiness overall deadline exceeded")
        is_ready = all(value == "ok" for value in dependencies.values())
        return JSONResponse(
            status_code=200 if is_ready else 503,
            content={
                "status": "ready" if is_ready else "not_ready",
                "dependencies": dependencies,
            },
        )

    return application


def app_factory() -> FastAPI:
    configure_logging()
    return create_app()
