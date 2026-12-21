"""Application factory.

Run locally from ``apps/api``::

    uv run uvicorn fieldwise.main:create_app --factory --reload
"""

import asyncio
import contextlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from fieldwise import __version__
from fieldwise.core.correlation import CorrelationIdMiddleware
from fieldwise.core.db import create_engine, make_sessionmaker
from fieldwise.core.errors import UnhandledErrorMiddleware, register_error_handlers
from fieldwise.core.logs import configure_logging
from fieldwise.core.settings import Settings, get_settings
from fieldwise.features.automation import router as automation_router
from fieldwise.features.catalog import router as catalog_router
from fieldwise.features.documents import router as documents_router
from fieldwise.features.health import router as health_router
from fieldwise.features.review import router as review_router
from fieldwise.features.webhooks import router as webhooks_router
from fieldwise.jobs.runtime import worker_context
from fieldwise.jobs.worker import run_forever
from fieldwise.store.files import make_file_store


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the API. Tests pass their own settings; production reads the environment."""
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    engine = create_engine(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with contextlib.AsyncExitStack() as stack:
            if settings.worker_enabled:  # pragma: no cover - exercised by running the app
                context = await stack.enter_async_context(worker_context(settings))
                stop = asyncio.Event()
                task = asyncio.create_task(run_forever(context, settings.worker_poll_seconds, stop))
                stack.push_async_callback(lambda: task)  # awaited after stop is set
                stack.callback(stop.set)
            yield
        if engine is not None:
            await engine.dispose()

    app = FastAPI(title="Fieldwise API", version=__version__, redoc_url=None, lifespan=lifespan)
    app.state.settings = settings
    app.state.sessionmaker = make_sessionmaker(engine) if engine is not None else None
    app.state.files = make_file_store(settings, app.state.sessionmaker)

    register_error_handlers(app)
    # The last middleware added is the outermost, so the correlation id is set
    # before the error boundary runs and is present on every error response.
    app.add_middleware(UnhandledErrorMiddleware)
    app.add_middleware(CorrelationIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "If-Match", "X-Correlation-Id"],
        expose_headers=["ETag", "Location", "X-Correlation-Id"],
    )

    app.include_router(health_router)
    app.include_router(documents_router)
    app.include_router(review_router)
    app.include_router(automation_router)
    app.include_router(catalog_router)
    app.include_router(webhooks_router)
    return app
