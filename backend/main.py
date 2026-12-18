import json
import logging
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException

from backend.api.demo_voice import PrepareRequest, router as demo_voice_router
from backend.api.routes import router
from backend.config import database_url, service_timezone
from backend.domain.demo_auth import DemoAuth
from backend.domain.errors import InvalidActionArguments, Problem, validation_issues
from backend.persistence.database import make_engine

logger = logging.getLogger("uvicorn.error")


def create_app(bind_principal=None, *, demo_auth: DemoAuth | None = None, agent_only: bool = False,
               verify_confirmation=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        url = database_url()
        engine = make_engine(url) if url else None
        app.state.engine = engine
        app.state.service_timezone = service_timezone()
        try:
            yield
        finally:
            if engine is not None:
                engine.dispose()

    app = FastAPI(
        title="AutoCare AI", version="1", lifespan=lifespan,
        openapi_url=None if agent_only else "/openapi.json",
        redirect_slashes=not agent_only,
    )
    app.state.bind_principal = bind_principal
    app.state.demo_auth = demo_auth if demo_auth is not None else DemoAuth.from_environment()
    app.state.verify_confirmation = verify_confirmation
    if not agent_only:
        app.include_router(router)
    app.include_router(demo_voice_router)

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        route = request.scope.get("route")
        if agent_only or (route and route.path.startswith("/agent/v1/")):
            response.headers["Cache-Control"] = "no-store"
        logger.info(json.dumps({
            "event": "http_request", "request_id": request.state.request_id,
            "method": request.method, "route": getattr(route, "path", None),
            "status": response.status_code,
        }))
        return response

    def error(request: Request, status: int, code: str, message: str, headers=None):
        return JSONResponse(
            status_code=status, headers=headers,
            content={"code": code, "message": message, "request_id": request.state.request_id},
        )

    def log_prepare_validation(request: Request, issues: list[dict[str, str]]):
        logger.info(json.dumps({
            "event": "request_validation_failed", "request_id": request.state.request_id,
            "route": "/agent/v1/prepare", "issues": issues,
        }))

    @app.exception_handler(Problem)
    async def domain_error(request: Request, exc: Problem):
        if isinstance(exc, InvalidActionArguments) and request.scope["route"].path == "/agent/v1/prepare":
            log_prepare_validation(request, exc.issues)
        headers = {"WWW-Authenticate": "Bearer"} if exc.status == 401 else None
        return error(request, exc.status, exc.code, exc.message, headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        if getattr(request.scope.get("route"), "path", None) == "/agent/v1/prepare":
            known_fields = {"body", *PrepareRequest.model_fields}
            log_prepare_validation(request, validation_issues(exc.errors(), known_fields))
        return error(request, 422, "invalid_request", "One or more request fields are invalid.")

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        code = "not_found" if exc.status_code == 404 else "http_error"
        return error(request, exc.status_code, code, "The HTTP request could not be completed.", exc.headers)

    @app.exception_handler(OperationalError)
    async def db_error(request: Request, exc: OperationalError):
        return error(request, 503, "database_unavailable", "Database unavailable.")

    if not agent_only:
        @app.get("/health", tags=["health"])
        def health(request: Request) -> dict[str, str]:
            engine = request.app.state.engine
            if engine is None:
                raise Problem(503, "database_unavailable", "Database unavailable.")
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return {"status": "ok", "database": "ok"}

    return app


app = create_app()
