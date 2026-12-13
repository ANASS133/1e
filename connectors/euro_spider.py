"""A local Scrapyd project that only reads operator-provided directory snapshots."""

from pathlib import Path

import scrapy
from scrapy.http import HtmlResponse
from scrapy.linkextractors import LinkExtractor

BOT_NAME = "euro"
SPIDER_MODULES = ["euro_spider"]
ROBOTSTXT_OBEY = True
TELNETCONSOLE_ENABLED = False
FEED_EXPORT_ENCODING = "utf-8"
INBOX = Path(__file__).resolve().parents[1] / "data" / "scrapyd" / "inbox"


class DirectorySpider(scrapy.Spider):
    name = "directory"

    async def start(self):
        extractor = LinkExtractor(unique=True)
        for path in sorted(INBOX.glob("*.html")):
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 5 * 1024 * 1024:
                continue
            page = HtmlResponse(
                url="https://snapshot.invalid/", body=path.read_bytes(), encoding="utf8"
            )
            for link in extractor.extract_links(page):
                if not link.url.startswith("https://snapshot.invalid/"):
                    yield {"url": link.url}
