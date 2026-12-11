"""FastAPI application entry point: ``uvicorn app.main:app``."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import db as dbmod
from .api import auth, catalog, releases, runs
from .config import settings
from .core.evaluators import suite_version
from .core.policy_engine import DEFAULT_POLICY
from .db import Base
from .security import ensure_user
from .services import catalog_service

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("controllab")


def bootstrap() -> None:
    """Create tables (MVP; use Alembic migrations for schema changes), the admin user and the default policy."""
    Base.metadata.create_all(bind=dbmod.engine)
    with dbmod.SessionLocal() as db:
        ensure_user(db, settings.admin_username, settings.admin_password, "admin")
        if catalog_service.latest_policy(db, "default") is None:
            catalog_service.save_policy(db, "default", DEFAULT_POLICY,
                                        "Starting policy from the proposal. Tune thresholds to your task and risk.",
                                        "system")
            db.commit()
    if settings.secret_key == "dev-only-change-me":
        log.warning("SECRET_KEY is the development default. Set SECRET_KEY before sharing this instance.")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    bootstrap()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="GenAI ControlLab", version="0.1.0", lifespan=lifespan,
                  description="Testing, debugging and release intelligence for GenAI applications.")
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])
    for r in (auth.router, catalog.router, runs.router, releases.router):
        app.include_router(r)

    @app.get("/api/health", tags=["meta"])
    def health():
        return {"status": "ok", "execution_mode": settings.execution_mode,
                "evaluator_suite_version": suite_version(), "judge_configured": settings.judge_configured}

    return app


app = create_app()
