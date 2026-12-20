"""Score inserted defects, including cases the locator misses."""

import argparse
import csv
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import tifffile
from baselines import geometry, masks
from controls import cases

from papyrus_repair import edit, propose, topology

REF = Path(__file__).resolve().parent / "reference"


def score(t):
    a = t.corrupt
    findings = propose(t.scan, a)
    proposed = [g for f in findings for g in f.edits]
    methods = masks(a, [f.gap.points for f in findings])
    methods["geometry"] = geometry(t.scan, a, findings)
    b, before, _after = edit(a, proposed)
    methods["repair"] = b != a
    out = {
        "crop": t.name,
        "kind": t.kind,
        "serial": t.serial,
        "center_zyx": " ".join(map(str, t.center)),
        "corrupted": int((t.original != a).sum()),
        "located": len(findings),
        "handles": before.handles,
        "reasons": " | ".join(",".join(f.reasons) for f in findings),
    }
    for k, addition in methods.items():
        hits = int(np.sum(addition & (t.original == 1)))
        wrong = int(np.sum(addition & (t.original != 1)))
        topology_ok = False
        if hits + wrong:
            updated = topology((a == 1) | addition)
            topology_ok = (
                updated.handles == 0
                and updated.cavities == 0
                and updated.components == before.components
            )
        out[k + "_hits"] = hits
        out[k + "_extra"] = wrong
        out[k + "_closed"] = int(topology_ok)
    return out


def run(item):
    name, root, count, small = item
    start = time.perf_counter()
    scan, labels = [
        tifffile.imread(root / s / (name + ".tif"), maxworkers=2)
        for s in ("images", "labels")
    ]
    out = [score(t) for t in cases(name, scan, labels, count, small)]
    print(name, len(out), round(time.perf_counter() - start, 1), "s", flush=True)
    return out


def summarize(rows):
    results = {}
    for kind in ("puncture", "bridges"):
        rs = [r for r in rows if r["kind"] == kind]
        results[kind] = {
            "n": len(rs),
            "found": sum(int(r["located"]) > 0 for r in rs),
            "corrupted": sum(int(r["corrupted"]) for r in rs),
        }
        for k in ("slice2d", "cross2", "all", "geometry", "repair"):
            hits = np.array([int(r[k + "_hits"]) for r in rs])
            extra = np.array([int(r[k + "_extra"]) for r in rs])
            results[kind][k] = {
                "edited": int(((hits + extra) > 0).sum()),
                "hits": int(hits.sum()),
                "extra": int(extra.sum()),
                "closed": sum(int(r[k + "_closed"]) for r in rs),
            }
    return results


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("data", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--split", choices=("test", "pilot", "replication"), default="pilot")
    p.add_argument("--count", type=int, default=12)
    p.add_argument("--workers", default=2, type=int)
    args = p.parse_args()
    names = json.loads((REF / "split.json").read_text())[args.split]
    args.output.mkdir(parents=True, exist_ok=True)
    rows = []
    with ProcessPoolExecutor(args.workers) as workers:
        for result in workers.map(
            run,
            [(n, args.data, args.count, args.split == "replication") for n in names],
        ):
            rows.extend(result)
    with (args.output / (args.split + ".csv")).open("w", newline="") as h:
        writer = csv.DictWriter(h, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(summarize(rows), indent=2))


if __name__ == "__main__":
    main()
