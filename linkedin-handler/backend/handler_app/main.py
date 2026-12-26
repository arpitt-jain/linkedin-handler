"""FastAPI entry point for the LinkedIn Handler local desktop backend."""

from __future__ import annotations

import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from handler_app.api.routes import protected_router, public_router
from handler_app.config import get_desktop_settings
from handler_app.db import init_db
from handler_app.pilot_reuse import configure_logging, register_exception_handlers
from handler_app.services.llama_runtime import llama_runtime_manager
from handler_app.services.model_catalog import find_any_ready_model
from handler_app.services.scheduler_service import DesktopScheduler


def create_desktop_app(
    *, enable_scheduler: bool = True, init_db_on_startup: bool = True
) -> FastAPI:
    configure_logging()
    settings = get_desktop_settings()
    scheduler = DesktopScheduler(poll_interval_seconds=10.0)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if init_db_on_startup:
            init_db()
        if enable_scheduler:
            scheduler.start()
            if settings.ai_provider != "ollama":
                def _boot_embedded_ai() -> None:
                    ready = find_any_ready_model(settings.models_dir)
                    if ready is not None:
                        try:
                            llama_runtime_manager.ensure_started(
                                models_dir=settings.models_dir,
                                preferred_model_id=ready.model_id,
                                run_startup_test=True,
                            )
                        except Exception:
                            pass

                threading.Thread(
                    target=_boot_embedded_ai,
                    daemon=True,
                    name="llamacpp-autoboot",
                ).start()
        try:
            yield
        finally:
            if enable_scheduler:
                await scheduler.stop()
            llama_runtime_manager.stop()

    app = FastAPI(
        title=settings.app_name,
        version="1.1.0-beta.1",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-Desktop-Token"],
    )

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        return response

    register_exception_handlers(app)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "linkedin-handler-backend"}

    app.include_router(public_router)
    app.include_router(protected_router)
    return app


app = create_desktop_app()
