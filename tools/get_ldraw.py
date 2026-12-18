"""Download the LDraw parts library into ./ldraw (about 140 MB to download, 620 MB unpacked).

It is needed for part pictures, booklets and new designs.

Usage:  python tools/get_ldraw.py
"""
import sys
import urllib.request
import zipfile
from pathlib import Path

URL = "https://library.ldraw.org/library/updates/complete.zip"
ROOT = Path(__file__).resolve().parent.parent
ZIP = ROOT / "ldraw_complete.zip"

if (ROOT / "ldraw" / "parts").is_dir():
    print("The LDraw library is already in", ROOT / "ldraw")
    sys.exit(0)

print("Downloading LDraw (about 140 MB)...")
# library.ldraw.org refuses Python's default user agent (HTTP 403).
request = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0 (brickbin get_ldraw.py)"})
with urllib.request.urlopen(request) as response, open(ZIP, "wb") as out:
    total = int(response.headers.get("Content-Length") or 0)
    done = 0
    while chunk := response.read(1 << 20):
        out.write(chunk)
        done += len(chunk)
        if total:
            print(f"\r  {done / 1e6:6.1f} / {total / 1e6:.1f} MB", end="", flush=True)
print("\nUnpacking...")
with zipfile.ZipFile(ZIP) as z:
    z.extractall(ROOT)
ZIP.unlink()
if not (ROOT / "ldraw" / "parts").is_dir():
    sys.exit("ldraw/parts was not found after unpacking.")
print("Done. .env.example already points LDRAW_LIBRARY_PATH to ./ldraw.")
