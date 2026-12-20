"""Make a real, private before/after review with synchronized baselines."""

import argparse
from pathlib import Path

from community import compare
from fetch import download, select

from papyrus_repair.viewer import render
from papyrus_repair.volumes import read_volume
from papyrus_repair.workflow import make_plan, store_json


def build(data, folder, crop):
    if folder.exists():
        raise FileExistsError("Choose a fresh output directory.")
    volumes = [read_volume(data / k / (crop + ".tif")) for k in ("images", "labels")]
    scan, labels = volumes
    record, findings = make_plan(scan, labels, name=crop)
    proposals = [f.key for f in findings if f.edits]
    comparisons = compare(scan.data, labels.data, findings)
    page = render(record, findings, scan.data, labels.data, comparisons)
    folder.mkdir(parents=True, exist_ok=False)
    store_json(folder / "plan.json", record)
    (folder / "review.html").write_text(page, encoding="utf-8")
    print(f"{crop} · {len(findings)} sites · proposal IDs {proposals}")
    print("Open", folder / "review.html")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("new_folder", type=Path)
    parser.add_argument(
        "--crop", default="sample_00226", help="Any paired crop from files.csv"
    )
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    if args.new_folder.exists():
        parser.error("Use a new directory.")
    if args.crop == "sample_00226":
        download(args.data, "example", offline=args.offline)
    else:
        from fetch import fetch

        targets = [x for x in select("all") if Path(x["path"]).stem == args.crop]
        if len(targets) != 2:
            parser.error("Choose a known paired crop.")
        for item in targets:
            fetch(args.data, item, args.offline)
    build(args.data, args.new_folder, args.crop)


if __name__ == "__main__":
    main()
