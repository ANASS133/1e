"""Start the pinned Windows gosom web API on loopback without submitting a job."""

import hashlib
import platform
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

VERSION = "1.30.1"
SHA256 = "6d99f69cb8d38a35cba7addd5b791fd16585d938ffb8f4fe44c1ec79feb3e773"
ROOT = Path(__file__).resolve().parents[1]
URL = (
    "https://github.com/gosom/google-maps-scraper/releases/download/"
    f"v{VERSION}/google_maps_scraper-{VERSION}-windows-amd64.exe"
)


def main():
    if sys.platform != "win32" or platform.machine().lower() not in {"amd64", "x86_64"}:
        raise SystemExit("Use a compatible external gosom server and set GOSOM_URL.")
    binary = ROOT / ".local" / f"gosom-{VERSION}.exe"
    folder = ROOT / "data" / "gosom"
    folder.mkdir(parents=True, exist_ok=True)
    if not binary.exists():
        print("Downloading the gosom release from GitHub for the first run...", flush=True)
        with urlopen(URL, timeout=120) as response:
            data = response.read(90_000_000)
        if hashlib.sha256(data).hexdigest() != SHA256:
            raise SystemExit("The release checksum does not match. Download stopped.")
        binary.parent.mkdir(exist_ok=True)
        with binary.open("xb") as out:
            out.write(data)
    with binary.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA256:
            raise SystemExit("The installed binary does not match the pinned release.")
    print("Starting gosom on http://127.0.0.1:8080. Press Ctrl+C to stop.", flush=True)
    try:
        subprocess.run(
            [str(binary), "-web", "-addr", "127.0.0.1:8080", "-data-folder", str(folder)],
            cwd=folder,
            check=True,
        )
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
