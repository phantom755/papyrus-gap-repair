"""Rebuild a public benchmark from verified source TIFFs into a new folder."""

import argparse
import csv
import json
import os
import subprocess
import sys
from pathlib import Path

from fetch import download
from report import check_frozen, report

HERE = Path(__file__).resolve().parent
SHIPPED = HERE.parent / "results"


def run(script, *args):
    cmd = [sys.executable, str(HERE / script), *map(str, args)]
    env = dict(os.environ)
    for var in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
        env[var] = "1"
    subprocess.run(cmd, env=env, check=True)


def compare(output):
    changed = []
    for path in sorted(output.iterdir()):
        if path.suffix not in (".json", ".csv"):
            continue
        ref = SHIPPED / path.name
        if not ref.is_file():
            raise FileNotFoundError(ref)

        def read(p):
            with p.open(encoding="utf-8", newline="") as h:
                return list(csv.reader(h)) if p.suffix == ".csv" else json.load(h)

        if read(path) != read(ref):
            changed.append(path.name)
        else:
            print("Matched", path.name)
    if changed:
        raise ValueError(
            "Compare these outputs, including numerical versions and rounding: "
            + ", ".join(changed)
        )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("data", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument(
        "--subset",
        choices=("all", "real", "reviewed", "pilot", "test", "replication", "switch"),
        default="reviewed",
    )
    ap.add_argument("--workers", default=2, type=int)
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--compare", action="store_true")
    args = ap.parse_args()
    if args.output.exists():
        ap.error("Choose a new output directory. Shipped tables are never overwritten.")
    if not 1 <= args.workers <= 8:
        ap.error("Choose between 1 and 8 crop workers.")
    check_frozen()
    download(args.data, args.subset, workers=args.workers, offline=args.offline)
    args.output.mkdir(parents=True, exist_ok=False)
    common = [args.data, args.output, "--workers", args.workers]
    if args.subset in ("all", "real", "reviewed"):
        run(
            "real.py",
            *common,
            *(["--reviewed-only"] if args.subset == "reviewed" else []),
        )
    for split in ("pilot", "test", "replication"):
        if args.subset in ("all", split):
            run("stress.py", *common, "--split", split)
    if args.subset in ("all", "switch"):
        run("switch.py", *common)
    if args.subset == "all":
        run("overlap.py", args.data, args.output)
        report(args.output)
    if args.compare:
        compare(args.output)


if __name__ == "__main__":
    main()
