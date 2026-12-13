"""Bounded snapshots. Discovery adapters emit websites, never contacts."""

import csv
import io
import ipaddress
import json
import re
import socket
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser
from zipfile import ZipFile

import httpx
import ijson
import openpyxl
from email_validator import EmailNotValidError
from redis import Redis
from scrapy.http import HtmlResponse
from scrapy.linkextractors import LinkExtractor
from sqlalchemy.dialects import postgresql, sqlite

from . import integrations
from .core import cfg, now
from .integrations import SourceError
from .messaging import add_contact
from .models import Site

SOURCES = {
    "file": "CSV, XLSX, JSON, TXT",
    "commoncrawl": "Common Crawl",
    "wikidata": "Wikidata",
    "osm": "OpenStreetMap",
    "geofabrik": "Geofabrik",
    "tranco": "Tranco",
    "github": "Public GitHub dataset",
    "government": "Government open data",
    "nonprofit": "Public nonprofit directory",
    "directory": "Authorized organization directory",
    "gosom_file": "gosom export",
    "omkarcloud_file": "OmkarCloud export",
    **{k: integrations.NAMES[k] for k in sorted(integrations.REMOTES)},
}
FORMATS = {"csv", "xlsx", "json", "jsonl", "txt", "html", "pbf", "zip"}
HOSTS = {
    "geofabrik": {"download.geofabrik.de"},
    "github": {"raw.githubusercontent.com"},
    "tranco": {"tranco-list.eu", "tranco-list.s3.amazonaws.com"},
}
FIELDS = ("country", "region", "category", "language")

_rates = Redis.from_url(cfg.redis_url, socket_timeout=3) if cfg.redis_url else None
_last_call = {}
_rate_lock = threading.Lock()


def throttle(host, delay=5):
    """Coordinate remote request spacing across production workers."""
    if delay > 300:
        raise SourceError("Crawl delay exceeds worker lease. Use an approved snapshot.")
    if _rates:
        deadline = time.monotonic() + 300
        while not _rates.set(f"source:{host}", 1, ex=delay, nx=True):
            if time.monotonic() >= deadline:
                raise TimeoutError("Provider busy")
            time.sleep(1)
    else:
        with _rate_lock:
            remaining = _last_call.get(host, 0) + delay - time.monotonic()
            if remaining > 0:
                time.sleep(remaining)
            _last_call[host] = time.monotonic()


def public_host(value):
    if not isinstance(value, str) or not value.strip() or "@" in value or "\\" in value:
        return
    try:
        u = urlsplit(value.strip() if "://" in value else "https://" + value.strip())
        hostname = (u.hostname or "").encode("idna").decode().lower().rstrip(".")
        if u.scheme not in ("http", "https") or u.port not in (None, 80, 443):
            return
        if (
            len(hostname) > 253
            or "." not in hostname
            or not all(
                re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", s)
                for s in hostname.split(".")
            )
        ):
            return
        if hostname.split(".")[-1].isdigit() or hostname.endswith(
            (".internal", ".local", ".localhost")
        ):
            return
        return hostname.removeprefix("www."), urlunsplit(
            (u.scheme, hostname, u.path[:1000], "", "")
        )
    except (ValueError, UnicodeError):
        return


def request_params(a):
    source = a["source"]
    locator = a["locator"].strip()
    if source == "commoncrawl":
        # Locator identifies a bounded index and a domain, e.g. CC-MAIN-2025-30 example.org
        parts = locator.split()
        if (
            len(parts) != 2
            or not re.fullmatch(r"CC-MAIN-\d{4}-\d{2}", parts[0])
            or not public_host(parts[1])
        ):
            raise SourceError("Expected CC-MAIN-YYYY-NN domain.tld")
        return (
            f"https://index.commoncrawl.org/{parts[0]}-index",
            dict(
                url=parts[1],
                matchType="domain",
                output="json",
                page=0,
                collapse="urlkey",
            ),
            "jsonl",
        )
    if source == "wikidata":
        if not re.fullmatch("Q[1-9][0-9]{0,11}", locator):
            raise SourceError("Enter a Wikidata type QID")
        query = (
            "SELECT ?website WHERE { ?item wdt:P31 wd:"
            + locator
            + " ; wdt:P856 ?website . } LIMIT 500"
        )
        return (
            "https://query.wikidata.org/sparql",
            dict(query=query, format="json"),
            "json",
        )
    if source == "osm":
        if not re.fullmatch(r"[A-Z]{2}", locator):
            raise SourceError("Use an uppercase country code")
        query = (
            '[out:json][timeout:30];area["ISO3166-1"="'
            + locator
            + '"][admin_level=2]->.a;nwr["website"](area.a);out tags 500;'
        )
        return "https://overpass-api.de/api/interpreter", dict(data=query), "json"
    u = urlsplit(locator)
    allowed = HOSTS.get(source, set()) | {
        s.strip().lower() for s in cfg.data_hosts.split(",") if s.strip()
    }
    if (
        u.scheme != "https"
        or u.hostname not in allowed
        or u.username
        or u.password
        or u.port not in (None, 443)
        or "\\" in locator
    ):
        raise SourceError("HTTPS host is not approved in DATA_HOSTS")
    return locator, {}, a["format"]


def download(a, path):
    url, params, fmt = request_params(a)
    host = urlsplit(url).hostname
    for addr in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(addr[4][0]).is_global:
            raise SourceError("Non-public host")
    with httpx.Client(
        headers={"User-Agent": cfg.source_user_agent}, timeout=60, trust_env=False
    ) as client:
        throttle(host)
        if fmt == "html":
            delay = 5
            robot = client.get(f"https://{host}/robots.txt")
            if robot.status_code != 404:
                robot.raise_for_status()
                parser = RobotFileParser()
                parser.parse(robot.text.splitlines())
                if not parser.can_fetch(cfg.source_user_agent, url):
                    raise SourceError("Disallowed by robots.txt")
                delay = max(5, parser.crawl_delay(cfg.source_user_agent) or 0)
            throttle(host, delay)
        with client.stream("GET", url, params=params) as response:
            response.raise_for_status()
            tmp = path.with_suffix(".part")
            with tmp.open("wb") as handle:
                for chunk in response.iter_bytes(65536):
                    handle.write(chunk)
                    if handle.tell() > cfg.max_data_mb * 1048576 or (
                        fmt == "html" and handle.tell() > integrations.MAX_PAGE
                    ):
                        raise SourceError("Snapshot exceeds size limit")
            tmp.replace(path)
    return fmt


def archive_check(path):
    with ZipFile(path) as z:
        if sum(f.file_size for f in z.infolist()) > cfg.max_data_mb * 1048576 * 6:
            raise SourceError("Archive too large")


def osm_row(tags):
    return dict(
        url=tags.get("website") or tags.get("contact:website"),
        country=tags.get("addr:country"),
        region=tags.get("addr:state"),
        category=tags.get("amenity") or tags.get("shop"),
        language=tags.get("language"),
    )


def rows(path, fmt, a):
    if fmt == "pbf":
        import osmium

        for entity in osmium.FileProcessor(str(path)):
            if "website" in entity.tags or "contact:website" in entity.tags:
                yield osm_row(entity.tags)
        return
    if fmt == "html":
        engine = a.get("engine", "scrapy")
        if engine != "scrapy":
            yield from integrations.local_records(engine, path, a["locator"], a.get("selector", ""))
            return
        response = HtmlResponse(url=a["locator"], body=path.read_bytes(), encoding="utf8")
        extractor = LinkExtractor(restrict_css=a.get("selector") or "a[href]", unique=True)
        for link in extractor.extract_links(response):
            if urlsplit(link.url).hostname != urlsplit(a["locator"]).hostname:
                yield {"url": link.url}
        return
    if fmt == "xlsx":
        archive_check(path)
        with path.open("rb") as handle:
            book = openpyxl.load_workbook(handle, read_only=True, data_only=True, keep_links=False)
            try:
                sheet = book.active.iter_rows(values_only=True)
                keys = [str(v).lower().strip() for v in next(sheet, [])]
                for row in sheet:
                    yield dict(zip(keys, row))
            finally:
                book.close()
        return
    if fmt == "zip":
        archive_check(path)
        with ZipFile(path) as z:
            name = next((n for n in z.namelist() if n.lower().endswith(".csv")), None)
            if not name:
                raise SourceError("ZIP must contain CSV")
            with z.open(name) as stream:
                for row in csv.reader(io.TextIOWrapper(stream, encoding="utf-8-sig")):
                    if len(row) >= 2:
                        yield {"url": row[1]}
        return
    if fmt == "json":
        prefix = {"wikidata": "results.bindings.item", "osm": "elements.item"}.get(
            a["source"], a.get("prefix") or "item"
        )
        if a["source"] in integrations.EXPORTS and not a.get("prefix"):
            with path.open("rb") as head:
                if head.read(4096).lstrip().startswith(b"{"):
                    prefix = "results.item"
        with path.open("rb") as f:
            for row in ijson.items(f, prefix):
                if a["source"] == "wikidata":
                    yield {"url": row["website"]["value"]}
                elif a["source"] == "osm":
                    parsed = osm_row(row["tags"])
                    parsed["country"] = parsed["country"] or a.get("locator", "")
                    yield parsed
                else:
                    yield row if isinstance(row, dict) else {"url": row, "email": row}
        return
    with path.open(encoding="utf-8-sig", newline="") as f:
        if fmt == "csv":
            if a["source"] == "tranco":
                for row in csv.reader(f):
                    if len(row) >= 2:
                        yield {"url": row[1]}
            else:
                yield from csv.DictReader(f)
        elif fmt == "jsonl":
            for line in f:
                if line.strip():
                    yield json.loads(line)
        elif fmt == "txt":
            for line in f:
                yield {"url": line.strip(), "email": line.strip()}
        else:
            raise SourceError("Unsupported format")


def process_import(db, job):
    a = job.args
    fmt = a["format"]
    path = cfg.data_dir / a["file"]
    if a["source"] in integrations.REMOTES:
        fmt = "jsonl"
        if not path.exists():
            throttle("service-" + a["source"])
            integrations.snapshot(a["source"], a["locator"], path)
    elif a["source"] not in {"file", *integrations.EXPORTS}:
        fmt = request_params(a)[2]
        if not path.exists():
            download(a, path)
    if a["source"] in integrations.EXPORTS:
        load_rows(db, job, (integrations.place(row) for row in rows(path, fmt, a)))
    elif a["contacts"]:
        import tempfile

        from .core import reveal

        # Uploaded contact lists are encrypted at rest and removed after completion.
        with tempfile.TemporaryDirectory() as d:
            plain = Path(d) / ("list." + fmt)
            import base64

            plain.write_bytes(base64.b64decode(reveal(path.read_text())))
            load_rows(db, job, rows(plain, fmt, a))
    else:
        load_rows(db, job, rows(path, fmt, a))


def load_rows(db, job, stream):
    a = job.args
    buffer = {}

    def flush():
        if buffer:
            insert = postgresql.insert if db.bind.dialect.name == "postgresql" else sqlite.insert
            stmt = (
                insert(Site)
                .values(list(buffer.values()))
                .on_conflict_do_nothing(index_elements=["host"])
                .returning(Site.id)
            )
            job.accepted += len(db.execute(stmt).all())
            buffer.clear()
        job.due = now() + 600
        db.commit()

    for n, raw in enumerate(stream, 1):
        if n <= job.position:
            continue
        job.position = n
        if isinstance(raw, dict):
            row = {str(k).strip().lower(): str(v or "").strip() for k, v in raw.items()}
            fields = {k: (row.get(k) or a.get("defaults", {}).get(k, ""))[:80] for k in FIELDS}
            matches = all(not a.get(k) or fields[k].casefold() == a[k].casefold() for k in FIELDS)
            if matches and a["contacts"]:
                try:
                    lang = fields["language"].lower()
                    c = add_contact(
                        db,
                        row.get("email", ""),
                        fields["category"] or "Authorized list",
                        a["permission"],
                        lang if lang in ("fr", "ar", "de", "en") else "en",
                    )
                    job.accepted += int(bool(c))
                except EmailNotValidError:
                    pass
            elif matches:
                site = public_host(
                    row.get((a.get("column") or "url").lower())
                    or row.get("website")
                    or row.get("domain")
                )
                if site:
                    host, url = site
                    buffer.setdefault(
                        host, dict(host=host, url=url, source=a["source"], job_id=job.id, **fields)
                    )
        if n % 500 == 0:
            flush()
    flush()
