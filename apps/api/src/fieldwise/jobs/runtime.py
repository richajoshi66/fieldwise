"""Build a worker from settings: database, storage, model gateway, OCR, webhook sender."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fieldwise.ai.adapters.gemini import GeminiAdapter
from fieldwise.ai.catalog import ModelCatalog
from fieldwise.ai.gateway import ModelGateway
from fieldwise.ai.port import StructuredModel
from fieldwise.core.db import create_engine, make_sessionmaker
from fieldwise.core.settings import Settings
from fieldwise.integrations.webhooks import WebhookSender
from fieldwise.jobs.worker import WorkerContext
from fieldwise.pipeline.ocr import make_ocr_engine
from fieldwise.store.files import make_file_store


def build_gateway(settings: Settings) -> tuple[ModelGateway, GeminiAdapter | None]:
    """The production gateway. Without an API key it has no adapter, so a job fails
    with a configuration error instead of the worker refusing to start."""
    catalog = ModelCatalog.from_file(settings.model_catalog_path)
    adapters: dict[str, StructuredModel] = {}
    gemini = None
    if settings.gemini_api_key is not None:
        gemini = GeminiAdapter(settings.gemini_api_key.get_secret_value())
        adapters["gemini"] = gemini
    return ModelGateway(catalog, adapters), gemini


@asynccontextmanager
async def worker_context(settings: Settings) -> AsyncIterator[WorkerContext]:  # pragma: no cover
    engine = create_engine(settings)
    if engine is None:
        raise SystemExit("FIELDWISE_DATABASE_URL is not set")
    gateway, gemini = build_gateway(settings)
    sender = WebhookSender()
    try:
        sessions = make_sessionmaker(engine)
        yield WorkerContext(
            sessionmaker=sessions,
            files=make_file_store(settings, sessions),
            gateway=gateway,
            ocr=make_ocr_engine(settings.ocr_engine),
            sender=sender,
        )
    finally:
        await sender.aclose()
        if gemini is not None:
            await gemini.aclose()
        await engine.dispose()
