"""Fetch only the requested public Vesuvius surface crops, with file checks."""

import argparse
import csv
import hashlib
import json
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

REF = Path(__file__).resolve().parent / "reference"
BASE = "https://huggingface.co/buckets/scrollprize/datasets/resolve/surfaces/kaggle/"
MODES = ("example", "reviewed", "real", "pilot", "test", "replication", "switch", "all")


def rows(file):
    with (REF / file).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def select(mode):
    split = json.loads((REF / "split.json").read_text())
    split["switch"] = json.loads((REF / "switch.json").read_text())
    if mode in split:
        ids = set(split[mode])
    elif mode == "example":
        ids = {"sample_00226"}
    elif mode == "real":
        ids = {r["crop"] for r in rows("cohort.csv")}
    elif mode == "reviewed":
        ids = {r["crop"] for r in rows("errata.csv")}
    elif mode == "all":
        ids = None
    else:
        raise ValueError("Unknown subset")
    items = rows("files.csv")
    if any(
        not re.fullmatch(r"(images|labels)/sample_[0-9]{5}\.tif", item["path"])
        for item in items
    ):
        raise ValueError("Invalid relative path in file manifest.")
    if ids is not None:
        items = [r for r in items if Path(r["path"]).stem in ids]
        if {Path(r["path"]).stem for r in items} != ids:
            raise ValueError("Subset absent from manifest.")
    return items


def verify(path, item):
    if path.stat().st_size != int(item["bytes"]):
        raise ValueError("Unexpected size for " + str(path))
    with path.open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != item["sha256"]:
            raise ValueError("SHA-256 mismatch for " + str(path))


def fetch(root, item, offline=False):
    path = root / item["path"]
    if path.exists() or offline:
        verify(path, item)
        return
    path.parent.mkdir(exist_ok=True, parents=True)
    for attempt in range(4):
        tmp = None
        try:
            with requests.get(BASE + item["path"], timeout=(20, 120), stream=True) as r:
                r.raise_for_status()
                with tempfile.NamedTemporaryFile(
                    dir=path.parent, delete=False, suffix=".part"
                ) as handle:
                    tmp = Path(handle.name)
                    for chunk in r.iter_content(chunk_size=1024 * 1024):
                        handle.write(chunk)
                        if handle.tell() > int(item["bytes"]):
                            raise ValueError("Server sent more bytes than expected")
            verify(tmp, item)
            if path.exists():
                verify(path, item)
            else:
                tmp.replace(path)
            return
        except requests.RequestException:
            if attempt == 3:
                raise
            time.sleep(2**attempt)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)


def download(root, mode, workers=2, offline=False):
    items = select(mode)
    print(
        f"{mode} · {len(items)} input files · {sum(int(r['bytes']) for r in items) / 1e6:.1f} MB before cache"
    )
    with ThreadPoolExecutor(min(4, workers)) as pool:
        for i, _ in enumerate(pool.map(lambda r: fetch(root, r, offline), items), 1):
            if i % 20 == 0 or i == len(items):
                print(f"Checked {i}/{len(items)}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("--subset", choices=MODES, default="example")
    parser.add_argument("--workers", type=int, choices=(1, 2, 3, 4), default=2)
    parser.add_argument(
        "--offline", action="store_true", help="Only verify, never download"
    )
    args = parser.parse_args()
    download(args.data, args.subset, args.workers, args.offline)


if __name__ == "__main__":
    main()
