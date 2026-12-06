"""Application factory: wires the API, SOAP service, web pages, error handlers and security headers."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__, api, services, soap, web
from .config import settings
from .db import Base, SessionLocal, engine
from .errors import AppError, Unauthorized
from .jobs import CreditCheckScheduler
from .schemas import field_messages
from .seed import seed_if_empty

log = logging.getLogger("loanpath")

CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "img-src 'self' data:",
        "style-src 'self'",
        "script-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)
API_PREFIXES = ("/api/", "/health", "/soap/", "/openapi.json")
DESCRIPTION = """
LoanPath is a small lending app built as a **system under test** for the LoanPath QA framework.

* Customers register, apply, upload a PAN card and submit.
* A background credit check (mock bureau, also exposed over SOAP) routes or auto-rejects the application.
* Maker-checker review: a loan officer recommends, a branch manager approves.
* Approval creates a reducing-balance EMI schedule.

Sign in with `POST /api/auth/login`, then use the token with the **Authorize** button.
"""


class SecurityHeadersMiddleware:
    """Pure ASGI middleware (does not buffer or break streaming responses)."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope["path"]

        async def send_with_headers(message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "same-origin"
                if not path.startswith(("/docs", "/redoc")):  # Swagger UI needs its CDN scripts
                    headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
                if path.startswith("/api/"):
                    headers["Cache-Control"] = "no-store"
            await send(message)

        await self.app(scope, receive, send_with_headers)


def _is_api(request: Request) -> bool:
    return request.url.path.startswith(API_PREFIXES)


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        Base.metadata.create_all(engine)
        with SessionLocal() as session:
            if seed_if_empty(session):
                log.info("Seeded demo users and loans")
        scheduler = CreditCheckScheduler(services.run_credit_check, settings.credit_check_delay)
        scheduler.start()
        app.state.credit_checks = scheduler
        if settings.bugs:
            log.warning("Bug flags ON: %s", ", ".join(sorted(settings.bugs)))
        try:
            yield
        finally:
            scheduler.stop()

    app = FastAPI(
        title="LoanPath API",
        version=__version__,
        description=DESCRIPTION,
        lifespan=lifespan,
        openapi_tags=[
            {"name": "auth", "description": "Accounts and tokens"},
            {"name": "calculator", "description": "Products and EMI quotes (no sign-in needed)"},
            {"name": "loans", "description": "Loan applications"},
            {"name": "documents", "description": "KYC documents"},
            {"name": "workflow", "description": "Submit, review, approve; schedule and audit trail"},
            {"name": "notifications", "description": "Customer notifications"},
            {"name": "reports", "description": "Manager dashboard and CSV export"},
            {"name": "health", "description": "Liveness"},
        ],
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
    app.include_router(api.router)
    app.include_router(api.health_router)
    app.include_router(soap.router)
    app.include_router(web.router)

    @app.exception_handler(AppError)
    def handle_app_error(request: Request, exc: AppError) -> Response:
        if _is_api(request):
            headers = {"WWW-Authenticate": "Bearer"} if exc.status == 401 else None
            return JSONResponse(exc.body(), status_code=exc.status, headers=headers)
        if isinstance(exc, Unauthorized):
            return web.login_redirect(request)
        return web.error_page(request, exc.status, exc.message)

    @app.exception_handler(web.LoginRequired)
    def handle_login_required(request: Request, exc: web.LoginRequired) -> Response:
        return web.login_redirect(request)

    @app.exception_handler(StarletteHTTPException)
    def handle_http_error(request: Request, exc: StarletteHTTPException) -> Response:
        if _is_api(request):
            code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(exc.status_code, "HTTP_ERROR")
            return JSONResponse(
                {"error": {"code": code, "message": str(exc.detail)}},
                status_code=exc.status_code,
                headers=getattr(exc, "headers", None),
            )
        message = "We couldn't find that page." if exc.status_code == 404 else str(exc.detail)
        return web.error_page(request, exc.status_code, message)

    @app.exception_handler(RequestValidationError)
    def handle_validation_error(request: Request, exc: RequestValidationError) -> Response:
        if _is_api(request):
            fields = [
                {"field": field, "message": message}
                for field, message in field_messages(list(exc.errors()), skip=1).items()
            ]
            body = {"error": {"code": "VALIDATION_ERROR", "message": "The request is not valid", "fields": fields}}
            return JSONResponse(body, status_code=422)
        return web.error_page(request, 404, "We couldn't find that page.")

    @app.exception_handler(Exception)
    def handle_unexpected(request: Request, exc: Exception) -> Response:
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        if _is_api(request):
            body = {"error": {"code": "INTERNAL_ERROR", "message": "Something went wrong on our side"}}
            return JSONResponse(body, status_code=500)
        return web.error_page(request, 500, "Something went wrong on our side. Please try again.")

    return app


app = create_app()
