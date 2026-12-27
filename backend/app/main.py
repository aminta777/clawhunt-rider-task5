"""FastAPI app entrypoint — ClawHunt task 5/5 (data security & compliance)."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .database import init_db
from .routers import audit, candidates, consent, dashboard, health, redact, retention, vault

app = FastAPI(
    title="ClawHunt MVP — Data Security & Compliance API (task 5/5)",
    version="0.1.0",
    description=(
        "Personal-information vault (field-level AES-256-GCM), "
        "desensitization SDK, RBAC + data scope, hash-chained audit log, "
        "retention & deletion, consent & rights requests. "
        "Shared interface contract v1."
    ),
)

# CORS open for local dev.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(HTTPException)
@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    code = {
        400: "bad_request",
        401: "unauthorized",
        403: "forbidden",
        404: "not_found",
    }.get(exc.status_code, "internal")
    message = exc.detail if isinstance(exc.detail, str) else code
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": code, "message": message},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=400,
        content={"code": "bad_request", "message": "invalid request parameters"},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"code": "internal", "message": "internal server error"},
    )


@app.on_event("startup")
def _startup() -> None:
    init_db()


app.include_router(health.router)
app.include_router(vault.router)
app.include_router(redact.router)
app.include_router(candidates.router)
app.include_router(audit.router)
app.include_router(retention.router)
app.include_router(consent.router)
app.include_router(dashboard.router)
