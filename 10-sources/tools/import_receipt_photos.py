#!/usr/bin/env python3
"""One-time: file photographed receipts as compressed, EXIF-bearing copies with a metadata table.

For every JPEG in the input folder it reads the EXIF (exiftool), writes a copy auto-oriented,
at most 2000 px on the long side, JPEG quality 80, EXIF kept (ImageMagick), named
<local date taken>__<original stem>.jpg in the output folder, and appends one row to
photos.csv: file, taken (local time), offset, latitude, longitude, device, width, height,
original_bytes, bytes, original_sha1. The copy is what the project keeps and reads; the
originals are not stored (decision 2026-10-14: a receipt needs to be legible, and the copy
is). The table carries the original's SHA-1 so a copy can always be traced to its source.

Every photo is read and checked first (EXIF date present, not already in photos.csv, not a
duplicate within the batch, target name free); nothing is written until all pass, so a
stop leaves no half-filled folder. Needs exiftool and
ImageMagick (`brew install exiftool imagemagick`).

Usage: python3 10-sources/tools/import_receipt_photos.py <input folder>
"""

import csv
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

SOURCES_DIR = Path(__file__).resolve().parent.parent
PHOTOS_DIR = SOURCES_DIR / "shared" / "receipts" / "photos"
TABLE_FILE = SOURCES_DIR / "shared" / "receipts" / "photos.csv"
COLUMNS = ["file", "taken", "offset", "latitude", "longitude", "device", "width", "height",
           "original_bytes", "bytes", "original_sha1"]
MAX_SIDE, QUALITY = 2000, 80


class ToolError(Exception):
    pass


def exif(path):
    out = subprocess.run(["exiftool", "-json", "-n", "-DateTimeOriginal", "-OffsetTimeOriginal", "-GPSLatitude",
                          "-GPSLongitude", "-Model", str(path)], capture_output=True, text=True, check=True).stdout
    data = json.loads(out)[0]
    if "DateTimeOriginal" not in data:
        raise ToolError(f"{path.name}: no EXIF date; file it by hand")
    return data


def main(argv):
    if len(argv) != 2:
        raise ToolError(__doc__.strip().splitlines()[-1])
    for tool in ("exiftool", "magick"):
        if not shutil.which(tool):
            raise ToolError(f"{tool} not found; brew install exiftool imagemagick")
    source = Path(argv[1])
    if not source.is_dir():
        raise ToolError(f"{source} is not a folder")
    photos = sorted(p for p in source.iterdir() if p.suffix.lower() in (".jpg", ".jpeg"))
    if not photos:
        raise ToolError(f"no JPEG files in {source}")
    PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
    existing = []
    if TABLE_FILE.exists():
        with open(TABLE_FILE, newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            if reader.fieldnames != COLUMNS:
                raise ToolError(f"{TABLE_FILE.name}: columns must be {COLUMNS}")
            existing = list(reader)
    known = {r["original_sha1"] for r in existing}
    planned = []                                     # pass 1: read and check everything, write nothing
    for photo in photos:
        data = exif(photo)
        original = photo.read_bytes()
        digest = hashlib.sha1(original).hexdigest()
        if digest in known:
            raise ToolError(f"{photo.name}: already imported ({digest[:12]})")
        known.add(digest)
        taken = data["DateTimeOriginal"]            # local time as the camera recorded it
        name = f"{taken[:10].replace(':', '-')}__{photo.stem}.jpg"
        target = PHOTOS_DIR / name
        if target.exists() or any(t == target for _, _, _, _, t in planned):
            raise ToolError(f"{target.relative_to(SOURCES_DIR.parent)} exists or is named twice in this batch")
        planned.append((photo, data, original, digest, target))
    rows = []
    for photo, data, original, digest, target in planned:  # pass 2: write
        taken, name = data["DateTimeOriginal"], target.name
        subprocess.run(["magick", str(photo), "-auto-orient", "-resize", f"{MAX_SIDE}x{MAX_SIDE}>",
                        "-quality", str(QUALITY), str(target)], check=True)
        size = subprocess.run(["magick", "identify", "-format", "%w %h", str(target)], capture_output=True, text=True, check=True).stdout.split()
        rows.append({"file": name, "taken": taken.replace(":", "-", 2).replace(" ", "T"), "offset": data.get("OffsetTimeOriginal", ""),
                     "latitude": data.get("GPSLatitude", ""), "longitude": data.get("GPSLongitude", ""), "device": data.get("Model", ""),
                     "width": size[0], "height": size[1], "original_bytes": len(original), "bytes": target.stat().st_size,
                     "original_sha1": digest})
        print(f"{name:34} {len(original) // 1024:5}K -> {target.stat().st_size // 1024:4}K  {rows[-1]['taken']} {rows[-1]['offset']}")
    with open(TABLE_FILE, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(sorted(existing + rows, key=lambda r: (r["taken"], r["file"])))
    print(f"{len(rows)} photos filed under {PHOTOS_DIR.relative_to(SOURCES_DIR.parent)}, "
          f"{sum(int(r['original_bytes']) for r in rows) // 2**20} MB -> {sum(int(r['bytes']) for r in rows) // 2**20} MB; "
          f"table {TABLE_FILE.relative_to(SOURCES_DIR.parent)} has {len(existing) + len(rows)} rows")


if __name__ == "__main__":
    try:
        main(sys.argv)
    except ToolError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
