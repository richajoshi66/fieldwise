"""Run the worker as its own process.

From ``apps/api``, with ``FIELDWISE_DATABASE_URL`` and ``FIELDWISE_GEMINI_API_KEY`` set::

    uv run --group ocr python -m fieldwise.jobs           # until interrupted
    uv run --group ocr python -m fieldwise.jobs --once    # what is due now, then exit
"""

import argparse
import asyncio
import contextlib
import sys
from collections.abc import Sequence

from fieldwise.core.logs import configure_logging
from fieldwise.core.settings import get_settings
from fieldwise.jobs.runtime import worker_context
from fieldwise.jobs.worker import run_forever, run_once


async def _main(once: bool) -> None:  # pragma: no cover - process entry point
    settings = get_settings()
    configure_logging(settings.log_level)
    async with worker_context(settings) as context:
        if once:
            print(f"{await run_once(context, batch=100)} items done", file=sys.stderr)
            return
        await run_forever(context, settings.worker_poll_seconds, asyncio.Event())


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - process entry point
    parser = argparse.ArgumentParser(description="Fieldwise worker")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args(argv)
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(_main(args.once))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
