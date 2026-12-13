"""Run one isolated Crawlee worker on an approved, already-downloaded HTML page."""

import asyncio
import json
import sys
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from crawlee.crawlers import BasicCrawler
from crawlee.storage_clients import MemoryStorageClient


async def run():
    spec = json.load(sys.stdin.buffer)

    async def collect(context):
        base = context.request.url
        document = BeautifulSoup(Path(spec["path"]).read_bytes(), "html.parser")
        links = set()
        for area in document.select(spec["selector"] or "a[href]"):
            anchors = [area] if area.name == "a" else area.select("a[href]")
            for anchor in anchors:
                if not anchor.has_attr("href"):
                    continue
                try:
                    link = urljoin(base, anchor["href"])
                    parsed = urlsplit(link)
                    if (
                        parsed.scheme in {"http", "https"}
                        and parsed.hostname != urlsplit(base).hostname
                    ):
                        links.add(link)
                except ValueError:
                    continue
        if links:
            await context.push_data([{"url": link} for link in sorted(links)])

    crawler = BasicCrawler(
        request_handler=collect,
        storage_client=MemoryStorageClient(),
        configure_logging=False,
        max_request_retries=0,
        abort_on_error=True,
        use_session_pool=False,
    )
    result = await crawler.run([spec["base"]])
    if result.requests_finished != 1:
        raise RuntimeError("Crawlee could not process the directory")
    await crawler.export_data("results.json")


if __name__ == "__main__":
    asyncio.run(run())
