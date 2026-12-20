"""Find exact shared input neighborhoods at site centers. No CT values are exported."""

import argparse
import hashlib
from collections import defaultdict
from pathlib import Path

import tifffile
from real import read_rows, write_rows


def check(data, output):
    groups = defaultdict(list)
    for split in ("sites", "pilot", "test", "replication", "switch"):
        for row in read_rows(output / (split + ".csv")):
            if split == "sites" and not int(row["interior"]):
                continue
            groups[row["crop"]].append((split, row))
    seen = defaultdict(list)
    for name, rows in sorted(groups.items()):
        scan = tifffile.imread(data / "images" / (name + ".tif"), maxworkers=2)
        for split, row in rows:
            z, y, x = map(int, row["center_zyx"].split())
            patch = scan[z - 6 : z + 7, y - 6 : y + 7, x - 6 : x + 7]
            if patch.shape != (13,) * 3:
                raise ValueError("A case is too close to a crop face.")
            if patch.min() != patch.max():
                key = hashlib.sha256(patch.tobytes()).digest()
                case = row.get("candidate") or row["kind"] + row["serial"]
                seen[key].append(
                    {
                        "split": split,
                        "crop": name,
                        "case": case,
                        "center_zyx": row["center_zyx"],
                    }
                )
    repeated = [v for v in seen.values() if len(v) > 1]
    rows = [{"group": j, **r} for j, group in enumerate(repeated, 1) for r in group]
    if not rows:
        raise AssertionError(
            "Expected to reproduce at least one overlap in the fixed data."
        )
    write_rows(output / "overlap.csv", rows)
    print(
        f"{len(repeated)} duplicate sets among {sum(len(v) for v in seen.values())} nonconstant 13³ centers"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("data", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    check(args.data, args.output)
