"""Building the worker from settings, and the polling loop."""

import asyncio
import logging
from pathlib import Path
from typing import Any

import pytest

from fieldwise.core.settings import Settings
from fieldwise.jobs.runtime import build_gateway
from fieldwise.jobs.worker import WorkerContext, run_forever
from fieldwise.pipeline.ocr import NoOcr
from fieldwise.store.files import LocalFileStore
from tests.fakes import ScriptedModel, gateway


async def test_with_an_api_key_the_gateway_calls_gemini() -> None:
    _, gemini = build_gateway(Settings(_env_file=None, gemini_api_key="test-key"))
    assert gemini is not None
    await gemini.aclose()


def test_without_an_api_key_the_gateway_has_no_adapter() -> None:
    _, gemini = build_gateway(Settings(_env_file=None, gemini_api_key=None))
    assert gemini is None


async def test_the_loop_survives_a_failing_iteration_and_stops_when_asked(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    def broken_sessions() -> Any:
        raise RuntimeError("database went away")

    context = WorkerContext(
        sessionmaker=broken_sessions,  # type: ignore[arg-type]
        files=LocalFileStore(tmp_path),
        gateway=gateway(ScriptedModel("{}")),
        ocr=NoOcr(),
        sender=None,  # type: ignore[arg-type]
    )
    stop = asyncio.Event()
    with caplog.at_level(logging.ERROR):
        loop = asyncio.create_task(run_forever(context, 0.01, stop))
        await asyncio.sleep(0.05)
        stop.set()
        await asyncio.wait_for(loop, timeout=1)
    assert "worker_iteration_failed" in caplog.messages
