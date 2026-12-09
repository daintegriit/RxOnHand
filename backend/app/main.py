from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    alerts,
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
from app.core.db import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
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
    allow_origins=["http://localhost:3017", "http://127.0.0.1:3017"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for module in (
    auth, stores, catalog, stock, customers, fills, purchasing, alerts, intelligence, public,
):
    app.include_router(module.router)


@app.get("/health", tags=["ops"])
def health():
    return {"status": "ok", "environment": settings.environment}
