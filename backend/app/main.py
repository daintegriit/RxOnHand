from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    alerts,
    assistant,
    auth,
    catalog,
    customers,
    fills,
    intelligence,
    public,
    purchasing,
    stock,
    stores,
)
from app.core.config import settings
from app.core.db import ensure_schema


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Refuse to serve against a schema the code doesn't match. A missing column
    # should stop the deploy, not surface as a 500 on an unrelated endpoint.
    ensure_schema()
    yield


app = FastAPI(
    title=f"{settings.app_name} API",
    version="0.1.0",
    description=(
        "Real-time pharmaceutical inventory, customer records, and the intelligence modules "
        "that run on top of them. Staff routes need a bearer token and are scoped to one store; "
        "/api/public/* is unauthenticated and deliberately limited. /api/ai/modules reports "
        "which modules are live and which are scaffolded."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Headers that cost nothing and close off whole categories of attack.

    No Content-Security-Policy here on purpose: this origin serves JSON plus the
    Swagger UI, which loads its own scripts and styles. The frontend is a
    separate origin and carries its own policy, set at the web server.
    """
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if settings.is_production:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response


for module in (
    auth, stores, catalog, stock, customers, fills, purchasing, alerts, intelligence,
    assistant, public,
):
    app.include_router(module.router)


@app.get("/health", tags=["ops"])
def health():
    return {"status": "ok", "environment": settings.environment}
