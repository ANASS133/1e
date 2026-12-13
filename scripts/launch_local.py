"""Windows double-click launcher. Keep the first console open to control the server."""

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.client import HTTPConnection, HTTPException
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"


def ready(port):
    conn = HTTPConnection(HOST, port, timeout=2)
    try:
        conn.request("GET", "/api/public")
        response = conn.getresponse()
        if response.status != 200 or not {"donations", "contributors", "checkout", "updates"} <= (
            json.loads(response.read(1_048_576)).keys()
        ):
            return False
        conn.request("GET", "/")
        page = conn.getresponse()
        return page.status == 200 and "The €1 Project".encode() in page.read(8192)
    except (OSError, HTTPException, ValueError, AttributeError):
        return False
    finally:
        conn.close()


def open_page(url):
    if "--no-browser" not in sys.argv:
        try:
            os.startfile(url)
        except OSError:
            print("Open this address in your browser:", url)


def main():
    os.chdir(ROOT)
    python = sys.executable
    try:
        for requirement in Path("requirements.txt").read_text().splitlines():
            if requirement.strip() and not requirement.startswith("#"):
                version(requirement.partition("==")[0].partition("[")[0])
        version("psycopg-binary")
        version("redis")
    except PackageNotFoundError:
        if sys.prefix == sys.base_prefix:
            raise SystemExit("Use Run The Euro Project.bat to set up the local environment.")
        subprocess.run([python, "-m", "pip", "install", "-r", "requirements.txt"], check=True)

    if not Path(".env").exists():
        if Path("data/project.db").exists():
            raise SystemExit("Restore your original .env to keep access to your existing database.")
        subprocess.run([python, "scripts/setup.py"], check=True)

    from app.core import cfg, check_config

    url = cfg.public_url
    target = urlsplit(url)
    if cfg.production or target.hostname not in {HOST, "localhost"} or target.scheme != "http":
        raise SystemExit(
            "The local launcher needs PUBLIC_URL=http://127.0.0.1:8000 and PRODUCTION=false."
        )
    port = target.port or 80
    print(f"Website: {url}/\nAdministration: {url}/admin", flush=True)
    with socket.socket() as probe:
        probe.settimeout(1)
        listening = probe.connect_ex((HOST, port)) == 0
    if listening:
        if not ready(port):
            raise SystemExit(f"Port {port} is busy. Check the original server window and retry.")
        print("The project is already running.")
        open_page(url)
        return

    check_config()
    if not all(
        (ROOT / "connectors" / "node_modules" / name / "package.json").exists()
        for name in ("@crawlee/basic", "mailpop", "cheerio")
    ):
        npm = shutil.which("npm.cmd")
        if npm:
            subprocess.run(
                [npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
                cwd="connectors",
                check=True,
            )
        else:
            print("Node.js 24 is required for Crawlee JavaScript and Mailpop.")
    if not Path("web/dist/index.html").is_file():
        npm = shutil.which("npm.cmd")
        if not npm:
            raise SystemExit("Install Node.js 24 with npm, then double-click the launcher again.")
        subprocess.run([npm, "ci"], cwd="web", check=True)
        subprocess.run([npm, "run", "build"], cwd="web", check=True)

    import uvicorn
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config("alembic.ini"), "head")

    def on_ready():
        for _ in range(90):
            if ready(port):
                open_page(url)
                return
            time.sleep(0.4)
        print("Still starting. Check the server messages and open", url)

    print("Keep this window open. Press Ctrl+C here to stop the project.", flush=True)
    threading.Thread(target=on_ready, daemon=True).start()
    uvicorn.run("app.main:app", host=HOST, port=port, access_log=False)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode) from error
