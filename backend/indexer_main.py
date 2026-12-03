"""Standalone chain indexer process: `uv run python indexer_main.py [--once]`."""
import argparse
import asyncio
import logging
import signal

import models_registry  # noqa: F401
from audit.indexer import Indexer
from chain import get_chain
from core.migrations import ensure_schema
from core.settings import get_settings
from database import AsyncSessionLocal, engine


async def main(once: bool) -> None:
    settings = get_settings()
    await ensure_schema()
    indexer = Indexer(get_chain(), AsyncSessionLocal, settings)
    if once:
        n = await indexer.catch_up()
        print(f"Indexed {n} new events; status: {await indexer.status()}")
    else:
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)
        await indexer.run_forever(stop)
    await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="TokenEstate chain event indexer")
    parser.add_argument("--once", action="store_true", help="catch up to the chain head and exit")
    asyncio.run(main(parser.parse_args().once))
