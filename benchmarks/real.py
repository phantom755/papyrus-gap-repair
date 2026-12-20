"""Replay the public flagged cohort from the original TIFF files.

Each matched baseline is intersected with the same localized regions.
Reference verdicts are joined after all decisions for a crop have been made.
"""

import argparse
import csv
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import tifffile
from community import check_public_fractions, compare

from papyrus_repair import Limits, edit, locate, topology
from papyrus_repair.core import assess, fingerprint
from papyrus_repair.topology import _change

REF = Path(__file__).resolve().parent / "reference"
METHODS = ("slice2d", "k2", "cross2", "all", "geometry", "repair")


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as h:
        return list(csv.DictReader(h))


def write_rows(path, rows):
    with path.open("w", encoding="utf-8", newline="") as h:
        writer = csv.DictWriter(h, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def interior(g, shape):
    margin = Limits().border
    return bool(np.all((g.center >= margin) & (g.center < np.asarray(shape) - margin)))


def trial_metrics(labels, before, chosen):
    """What would happen if just this method's additions here were made?"""
    if not len(chosen):
        return 0, 0, 0
    fg = labels == 1
    gain = _change(fg, chosen)
    fg[tuple(chosen.T)] = True
    # Direct whole-volume topology for each distinct, nonempty result.
    after = topology(fg)
    if gain != (
        (after.components - after.handles + after.cavities)
        - (before.components - before.handles + before.cavities)
    ):
        raise AssertionError("Local and global Euler differences disagree")
    return (
        before.handles - after.handles,
        after.components - before.components,
        after.cavities - before.cavities,
    )


def process(item):
    name, root = item
    labels = tifffile.imread(root / "labels" / (name + ".tif"), maxworkers=2)
    gaps = locate(labels)
    needed = any(interior(g, labels.shape) for g in gaps)
    # No scan is needed for a crop when every candidate is a face hold.
    scan = (
        tifffile.imread(root / "images" / (name + ".tif"), maxworkers=2)
        if needed
        else None
    )
    if needed and labels.shape != scan.shape:
        raise ValueError("Misaligned input " + name)
    fs = [assess(scan, labels, g, f"P{i:03d}") for i, g in enumerate(gaps, 1)]
    chosen = [piece for f in fs for piece in f.edits]
    output, before, after = edit(labels, chosen)
    if np.any((labels != output) & ((labels != 0) | (output != 1))):
        raise AssertionError("Unexpected change")
    row = {
        "crop": name,
        "read_scan": int(needed),
        "candidates": len(fs),
        "interior": sum(interior(g, labels.shape) for g in gaps),
        "handles_located": sum(g.handles for g in gaps),
        "proposed": sum(bool(f.edits) for f in fs),
        "pieces": len(chosen),
        "added": int(np.sum(labels != output)),
        "b0": before.components,
        "b1": before.handles,
        "b2": before.cavities,
        "new_b0": after.components,
        "new_b1": after.handles,
        "new_b2": after.cavities,
        "result_sha256": fingerprint(output),
    }
    sites = []
    reader = []
    annotations = {
        (tuple(json.loads(r["center_zyx"])), int(r["hole_voxels"])): r
        for r in read_rows(REF / "errata.csv")
        if r["crop"] == name
    }
    if annotations:
        methods = compare(scan, labels, fs)
        methods["repair"] = output != labels

    for f in fs:
        g = f.gap
        center = tuple(g.center)
        reference = annotations.get((center, len(g.points)))
        site = {
            "crop": name,
            "candidate": f.key,
            "reader_id": reference["id"] if reference else "",
            "center_zyx": " ".join(map(str, center)),
            "interior": int(interior(g, labels.shape)),
            "size": len(g.points),
            "located_handles": g.handles,
            "status": f.status,
            "reason": " | ".join(f.reasons),
            "added": sum(len(piece.points) for piece in f.edits),
            "handle_gain": sum(_change(labels == 1, piece.points) for piece in f.edits),
        }
        for key in (
            "fine_angle",
            "wide_angle",
            "fine_sheet",
            "wide_sheet",
            "fine_ct",
            "wide_ct",
            "rim_width",
            "edit_width",
            "support",
        ):
            site[key] = round(f.evidence[key], 5) if key in f.evidence else ""
        sites.append(site)
        if reference:
            rec = {
                "id": reference["id"],
                "crop": name,
                "candidate": f.key,
                "verdict": reference["human_verdict"],
                "size": len(g.points),
            }
            cache = {}
            for method in METHODS:
                selection = methods[method][g.index()]
                signature = selection.tobytes()
                if signature not in cache:
                    cache[signature] = trial_metrics(
                        labels, before, g.points[selection]
                    )
                gain, dc, dv = cache[signature]
                rec[method + "_add"] = int(selection.sum())
                rec[method + "_gain"] = gain
                rec[method + "_d0"] = dc
                rec[method + "_d2"] = dv
            reader.append(rec)
    if len(reader) != len(annotations):
        raise AssertionError("Could not match exact center and size for " + name)
    print(
        name,
        len(fs),
        "sites",
        row["proposed"],
        "proposals",
        before.handles - after.handles,
        "handles removed",
        flush=True,
    )
    return row, sites, reader


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument(
        "--reviewed-only", action="store_true", help="20 public review crops only"
    )
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    src = "errata.csv" if args.reviewed_only else "cohort.csv"
    names = sorted({r["crop"] for r in read_rows(REF / src)})
    crops, sites, reviewed = [], [], []
    with ProcessPoolExecutor(args.workers) as pool:
        for row, items, refs in pool.map(
            process, [(name, args.data) for name in names]
        ):
            crops.append(row)
            sites.extend(items)
            reviewed.extend(refs)
    if len({r["id"] for r in reviewed}) != 33 or len(reviewed) != 33:
        raise AssertionError("Expected all 33 reader locations exactly once.")
    check_public_fractions(reviewed, read_rows(REF / "fill_then_audit_errata.csv"))
    write_rows(args.output / "reviewed.csv", sorted(reviewed, key=lambda r: r["id"]))
    if not args.reviewed_only:
        write_rows(args.output / "crops.csv", crops)
        write_rows(args.output / "sites.csv", sites)
    print(len(crops), "crops", len(sites), "sites", len(reviewed), "public verdicts")


if __name__ == "__main__":
    main()
