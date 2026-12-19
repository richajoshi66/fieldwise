"""Application factory.

Run locally from ``apps/api``::

    uv run uvicorn fieldwise.main:create_app --factory --reload
"""

from fastapi import FastAPI

from fieldwise import __version__
from fieldwise.core.correlation import CorrelationIdMiddleware
from fieldwise.core.errors import UnhandledErrorMiddleware, register_error_handlers
from fieldwise.core.logs import configure_logging
from fieldwise.core.settings import Settings, get_settings
from fieldwise.features.health import router as health_router


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the API. Tests pass their own settings; production reads the environment."""
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(title="Fieldwise API", version=__version__, redoc_url=None)
    app.state.settings = settings

    register_error_handlers(app)
    # The last middleware added is the outermost, so the correlation id is set
    # before the error boundary runs and is present on every error response.
    app.add_middleware(UnhandledErrorMiddleware)
    app.add_middleware(CorrelationIdMiddleware)

    app.include_router(health_router)
    return app
