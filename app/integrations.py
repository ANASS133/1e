"""Adapters for authorized snapshots, crawler services and place data.

The application chooses all executable paths and service origins. Upstream
credentials, job arguments and raw records never go to the dashboard.
"""

import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from .core import cfg

ROOT = Path(__file__).resolve().parents[1] / "connectors"
REMOTES = {"scrapyd", "gerapy", "gosom", "omkarcloud"}
MANAGERS = REMOTES - {"omkarcloud"}
EXPORTS = {"gosom_file", "omkarcloud_file"}
MAX_PAGE = 5 * 1024 * 1024
NAMES = {
    "scrapy": "Scrapy",
    "crawlee_python": "Crawlee Python",
    "crawlee_js": "Crawlee JavaScript",
    "scrapyd": "Scrapyd",
    "gerapy": "Gerapy",
    "gosom": "Google Maps Scraper · gosom",
    "omkarcloud": "Google Maps Scraper · OmkarCloud",
    "mailpop": "Mailpop",
}


class SourceError(ValueError):
    pass


def catalog():
    node = bool(shutil.which("node"))
    modules = ROOT / "node_modules"
    from importlib.util import find_spec

    requirements = {
        "scrapy": [],
        "crawlee_python": []
        if find_spec("crawlee") and find_spec("bs4")
        else ["pip install -r requirements.txt"],
        "crawlee_js": []
        if node and (modules / "@crawlee/basic").is_dir()
        else ["Node 24 and npm ci in connectors"],
        "mailpop": []
        if node and (modules / "mailpop/dist/extractor.js").is_file()
        else ["Node 24 and npm ci in connectors"],
        "scrapyd": [
            k for k in ("scrapyd_url", "spider_project", "spider_name") if not getattr(cfg, k)
        ],
        "gerapy": [
            k
            for k in (
                "gerapy_url",
                "gerapy_token",
                "gerapy_client_id",
                "spider_project",
                "spider_name",
            )
            if not getattr(cfg, k)
        ],
        "gosom": [] if cfg.gosom_url else ["gosom_url"],
        "omkarcloud": [] if cfg.omkarcloud_key else ["omkarcloud_key"],
    }
    return {
        k: {
            "name": name,
            "configured": not requirements[k],
            "needs": [key.upper() if " " not in key else key for key in requirements[k]],
            "managed": k in MANAGERS,
            "can_import": k != "gerapy" or bool(cfg.scrapyd_url),
            "spider": cfg.spider_name if k in {"scrapyd", "gerapy"} else "",
        }
        for k, name in NAMES.items()
    }


def local_records(engine, path, base, selector=""):
    if path.stat().st_size > MAX_PAGE:
        raise SourceError("HTML pages must be 5 MiB or smaller")
    if (
        engine not in {"crawlee_python", "crawlee_js", "mailpop"}
        or not catalog()[engine]["configured"]
    ):
        raise SourceError("Install the selected engine before using it")
    script = {
        "crawlee_python": "directory.py",
        "crawlee_js": "directory.mjs",
        "mailpop": "mailpop.mjs",
    }[engine]
    exe = sys.executable if engine == "crawlee_python" else shutil.which("node")
    spec = {"path": str(path.resolve()), "base": base, "selector": selector}
    # Isolate scratch storage, service credentials and the parent .env from Node and Crawlee.
    allowed = {
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "TEMP",
        "TMP",
        "TMPDIR",
        "LANG",
        "LC_ALL",
        "COMSPEC",
        "PATHEXT",
    }
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    with tempfile.TemporaryDirectory() as folder:
        env.update(HOME=folder, USERPROFILE=folder, PYTHONUTF8="1")
        result = subprocess.run(
            [exe, str(ROOT / script)],
            cwd=folder,
            env=env,
            input=json.dumps(spec).encode(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=100,
            check=False,
        )
        output = Path(folder) / "results.json"
        if result.returncode or not output.exists():
            raise SourceError(
                f"{NAMES[engine]} failed. Check input, selector and runtime installation."
            )
        return json.loads(output.read_bytes())


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,119}", value):
        raise SourceError("Invalid job, project or spider identifier")
    return value


def validate_source(provider, locator):
    info = catalog()[provider]
    if not info["configured"]:
        raise SourceError("Configure " + ", ".join(info["needs"]))
    if not info["can_import"]:
        raise SourceError(
            "Set SCRAPYD_URL to the same node as the Gerapy client for item downloads"
        )
    if provider == "omkarcloud":
        if not 2 <= len(locator) <= 200:
            raise SourceError("Provide a search query between 2 and 200 characters")
    else:
        identifier(locator)


def request(provider, route, method="GET", **kwargs):
    headers = {"User-Agent": cfg.source_user_agent}
    auth = None
    if provider == "omkarcloud":
        base = "https://google-maps-scraper.omkar.cloud"
        headers["API-Key"] = cfg.omkarcloud_key
    elif provider == "scrapyd":
        base = cfg.scrapyd_url
        if cfg.scrapyd_username:
            auth = (cfg.scrapyd_username, cfg.scrapyd_password)
    elif provider == "gerapy":
        base = cfg.gerapy_url
        headers["Authorization"] = "Token " + cfg.gerapy_token
    elif provider == "gosom":
        base = cfg.gosom_url
        if cfg.gosom_token:
            headers["Authorization"] = "Bearer " + cfg.gosom_token
    else:
        raise SourceError("Unknown service")
    parsed = urlsplit(base)
    if (
        not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.scheme not in {"http", "https"}
        or "\\" in base
    ):
        raise SourceError("Check the service URL")
    if parsed.scheme == "http" and parsed.hostname not in {
        "127.0.0.1",
        "localhost",
        "::1",
        "scrapyd",
        "gerapy",
        "gosom",
    }:
        raise SourceError("Use HTTPS for remote services")
    with httpx.Client(
        timeout=30, headers=headers, auth=auth, trust_env=False, follow_redirects=False
    ) as client:
        with client.stream(method, base.rstrip("/") + route, **kwargs) as response:
            if (
                response.status_code < 500
                and response.status_code != 429
                and not response.is_success
            ):
                raise SourceError(
                    f"{NAMES[provider]} returned HTTP {response.status_code}. Check configuration and permissions."
                )
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_bytes(65536):
                data.extend(chunk)
                if len(data) > min(32, cfg.max_data_mb) * 1048576:
                    raise SourceError("Remote response too large. Import a smaller export.")
            return bytes(data)


def fetch_json(provider, route, **kwargs):
    try:
        data = json.loads(request(provider, route, **kwargs))
    except (ValueError, UnicodeError) as e:
        if isinstance(e, SourceError):
            raise
        raise SourceError("Invalid service response") from e
    if isinstance(data, dict) and (data.get("status") == "error" or data.get("error")):
        raise SourceError(f"{NAMES[provider]} rejected the request")
    return data


def gerapy_path():
    return f"/api/client/{int(cfg.gerapy_client_id)}/project/{identifier(cfg.spider_project)}"


def jobs(provider):
    if provider not in MANAGERS or not catalog()[provider]["configured"]:
        raise SourceError("Configure this service first")
    if provider == "scrapyd":
        obj = fetch_json(
            provider, "/listjobs.json", params={"project": identifier(cfg.spider_project)}
        )
        if not isinstance(obj, dict) or "finished" not in obj:
            raise SourceError("Unexpected Scrapyd response")
        rows = [
            dict(row, status=state)
            for state in ("pending", "running", "finished")
            for row in obj.get(state, [])
            if isinstance(row, dict)
        ]
    elif provider == "gerapy":
        rows = fetch_json(provider, gerapy_path() + "/jobs")
    else:
        rows = fetch_json(provider, "/api/v1/jobs")
        # gosom 1.30.1 returns JSON null on a fresh server.
        if rows is None:
            return []
    if not isinstance(rows, list):
        raise SourceError("Unexpected job list")
    result = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        row = {k.lower(): v for k, v in row.items()}
        if provider != "gosom" and row.get("spider") != cfg.spider_name:
            continue
        if not row.get("id"):
            continue
        state = str(row.get("status", "")).lower()
        result.append(
            {
                "id": identifier(str(row["id"])),
                "name": str(row.get("spider") or row.get("name") or "")[:120],
                "status": state[:30],
                "finished": state in {"finished", "ok", "completed", "success"},
            }
        )
    return result


def start_job(provider, query, language):
    if provider not in MANAGERS or not catalog()[provider]["configured"]:
        raise SourceError("Configure this service first")
    if provider == "gosom":
        if not 2 <= len(query) <= 200:
            raise SourceError("Enter a search query")
        obj = fetch_json(
            provider,
            "/api/v1/jobs",
            method="POST",
            json={
                "name": query,
                "keywords": [query],
                "lang": language,
                "zoom": 15,
                "depth": 1,
                "email": False,
                "max_time": 300,
            },
        )
        key = "id"
    elif provider == "gerapy":
        obj = fetch_json(provider, gerapy_path() + "/spider/" + identifier(cfg.spider_name))
        key = "job"
    else:
        obj = fetch_json(
            provider,
            "/schedule.json",
            method="POST",
            data={"project": identifier(cfg.spider_project), "spider": identifier(cfg.spider_name)},
        )
        key = "jobid"
    if not isinstance(obj, dict):
        raise SourceError("Unexpected scheduler response")
    return identifier(obj.get(key))


def place(row):
    if not isinstance(row, dict):
        raise SourceError("Expected a place object")
    d = {str(k).strip().lower().replace(" ", "_"): v for k, v in row.items()}
    location = (
        d.get("complete_address") or d.get("detailed_address") or d.get("address_components") or {}
    )
    if isinstance(location, str) and location.strip().startswith("{"):
        try:
            location = json.loads(location)
        except ValueError:
            location = {}
    if not isinstance(location, dict):
        location = {}
    return {
        "url": d.get("website") or d.get("web_site") or d.get("website_url"),
        "country": d.get("country") or d.get("country_code") or location.get("country"),
        "region": d.get("region") or d.get("state") or location.get("state"),
        "category": d.get("main_category") or d.get("category") or d.get("type"),
        "language": d.get("language") or d.get("lang"),
    }


def remote_rows(provider, locator):
    validate_source(provider, locator)
    if provider == "omkarcloud":
        data = fetch_json(provider, "/search", params={"query": locator})
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise SourceError("Missing OmkarCloud results")
        for record in data["results"]:
            yield place(record)
        return
    if not any(j["id"] == locator and j["finished"] for j in jobs(provider)):
        raise SourceError("Select a finished job for this project and spider")
    if provider == "gosom":
        content = request(provider, "/api/v1/jobs/" + identifier(locator) + "/download")
        for row in csv.DictReader(io.StringIO(content.decode("utf-8-sig"))):
            yield place(row)
    else:
        url = (
            "/items/"
            + identifier(cfg.spider_project)
            + "/"
            + identifier(cfg.spider_name)
            + "/"
            + identifier(locator)
            + ".jl"
        )
        for line in request("scrapyd", url).splitlines():
            if line.strip():
                row = json.loads(line)
                if isinstance(row, dict):
                    yield {
                        k: row.get(k)
                        for k in (
                            "url",
                            "website",
                            "domain",
                            "category",
                            "language",
                            "country",
                            "region",
                        )
                    }


def snapshot(provider, locator, path):
    # Persist just the website fields so a retry resumes the same result set.
    temp = path.with_suffix(".part")
    try:
        with temp.open("w", encoding="utf8") as out:
            for row in remote_rows(provider, locator):
                out.write(json.dumps(row) + "\n")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
