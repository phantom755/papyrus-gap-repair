"""Build tables and crop-level intervals from the public, per-case CSVs."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from community import check_public_fractions
from real import METHODS, REF, read_rows, write_rows
from stress import summarize

ROOT = REF.parent.parent
KINDS = ("puncture", "bridges")
BASES = ("slice2d", "cross2", "all", "geometry", "repair")
SPLITS = ("pilot", "test", "replication", "switch")


def check_frozen():
    lines = [
        line
        for name in ("frozen.sha256", "switch.sha256")
        for line in (REF.parent / name).read_text().splitlines()
    ]
    for line in lines:
        target, path = line.split("  ", 1)
        content = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
        if (
            path == "src/papyrus_repair/topology.py"
            and hashlib.sha256(content).hexdigest() != target
        ):
            # Reconstruct and verify the original bytes. The post-run API
            # guard is recorded separately and is also checked in release form.
            patch = json.loads((REF / "coordinate_fix.json").read_text())
            if (
                path != patch["file"]
                or hashlib.sha256(content).hexdigest() != patch["release_sha256"]
            ):
                raise ValueError("Unrecognized topology release.")
            for change in reversed(patch["changes"]):
                new = change["release"].encode("utf-8")
                if not new or content.count(new) != 1:
                    raise ValueError("Cannot verify the disclosed API patch.")
                content = content.replace(new, change["original"].encode("utf-8"), 1)
        if hashlib.sha256(content).hexdigest() != target:
            raise ValueError("Changed frozen file: " + path)


def get_stats(results):
    crop_rows, site_rows, review_rows = (
        read_rows(results / (s + ".csv")) for s in ("crops", "sites", "reviewed")
    )
    check_public_fractions(review_rows, read_rows(REF / "fill_then_audit_errata.csv"))
    if {r["crop"] for r in crop_rows} != {
        r["crop"] for r in read_rows(REF / "cohort.csv")
    }:
        raise ValueError("The real dataset is incomplete.")
    for c in crop_rows:
        rows = [r for r in site_rows if r["crop"] == c["crop"]]
        if (
            c["b0"] != c["new_b0"]
            or c["b2"] != c["new_b2"]
            or sum(int(r["added"]) for r in rows) != int(c["added"])
            or int(c["b1"]) - int(c["new_b1"])
            != sum(int(s["handle_gain"]) for s in rows)
        ):
            raise ValueError("Inconsistent cohort entry: " + c["crop"])
    real = {
        k: sum(int(r[k]) for r in crop_rows)
        for k in (
            "read_scan",
            "candidates",
            "interior",
            "handles_located",
            "proposed",
            "pieces",
            "added",
            "b0",
            "b1",
            "b2",
            "new_b0",
            "new_b1",
            "new_b2",
        )
    }
    real["crops"] = len(crop_rows)
    real["crops_edited"] = sum(int(c["added"]) > 0 for c in crop_rows)
    real["handles_interior"] = sum(
        int(r["located_handles"]) for r in site_rows if int(r["interior"])
    )
    real["unreviewed_proposals"] = sum(
        r["status"] == "propose" and not r["reader_id"] for r in site_rows
    )
    real["status_counts"] = {
        k: sum(r["status"] == k for r in site_rows)
        for k in ("propose", "review", "hold")
    }
    table = []
    for verdict in ("FILL", "CUT", "UNCLEAR"):
        rows = [r for r in review_rows if r["verdict"] == verdict]
        for key in METHODS:
            n = np.array([int(r[key + "_add"]) for r in rows])
            size = np.array([int(r["size"]) for r in rows])
            gain = np.array([int(r[key + "_gain"]) for r in rows])
            changed = np.array(
                [bool(int(r[key + "_d0"]) or int(r[key + "_d2"])) for r in rows]
            )
            table.append(
                {
                    "verdict": verdict,
                    "method": key,
                    "sites": len(rows),
                    "any_addition": int((n > 0).sum()),
                    "over_half": int((n * 2 > size).sum()),
                    "fewer_handles_same_b0_b2": int(((gain > 0) & ~changed).sum()),
                    "b0_or_b2_changed": int(changed.sum()),
                    "net_handles_removed": int(gain.sum()),
                    "added": int(n.sum()),
                    "candidate_voxels": int(size.sum()),
                    "mean_fraction": round(float(np.mean(n / size)), 6),
                }
            )
    return real, table


def crop_stats(rows, names, split):
    crops = []
    for name in names:
        block = [r for r in rows if r["crop"] == name]
        for kind in KINDS:
            entry = summarize(block)[kind]
            for method in BASES:
                t = entry[method]
                crops.append(
                    {
                        "split": split,
                        "crop": name,
                        "kind": kind,
                        "method": method,
                        "cases": entry["n"],
                        "edited": t["edited"],
                        "closed": t["closed"],
                        "hits": t["hits"],
                        "extra": t["extra"],
                        "corrupted": entry["corrupted"],
                    }
                )
    return crops


def replicate(crops, names, split):
    rng = np.random.default_rng(163219)
    sample = rng.integers(0, len(names), size=(10000, len(names)))
    out = []
    for k in BASES:
        for kind in KINDS:
            rows = [r for r in crops if r["method"] == k and r["kind"] == kind]
            if [r["crop"] for r in rows] != names:
                raise ValueError("Invalid crop pairing.")

            def array(field, records=rows):
                return np.array([r[field] for r in records], dtype=float)

            if kind == "puncture":
                ratios = {
                    "closed": (array("closed"), array("cases")),
                    "voxel_precision": (array("hits"), array("hits") + array("extra")),
                    "voxel_recall": (array("hits"), array("corrupted")),
                }
            else:
                ratios = {"bridge_edited": (array("edited"), array("cases"))}
            for metric, (num, den) in ratios.items():
                a = num[sample].sum(1)
                b = den[sample].sum(1)
                keep = b != 0
                if not den.sum():
                    continue
                low, high = np.quantile(a[keep] / b[keep], [0.025, 0.975])
                out.append(
                    {
                        "split": split,
                        "method": k,
                        "metric": metric,
                        "numerator": int(num.sum()),
                        "denominator": int(den.sum()),
                        "estimate": round(float(num.sum() / den.sum()), 6),
                        "p025": round(float(low), 6),
                        "p975": round(float(high), 6),
                        "valid_resamples": int(keep.sum()),
                    }
                )
    return out


def report(results):
    check_frozen()
    real, reviewed = get_stats(results)
    split = json.loads((REF / "split.json").read_text())
    split["switch"] = json.loads((REF / "switch.json").read_text())
    totals = {"real": real}
    by_crop = []
    intervals = []
    all_names = set()
    reserved = {r["crop"] for r in read_rows(REF / "cohort.csv")}
    for name in SPLITS:
        names = split[name]
        if len(set(names)) != len(names) or set(names) & (all_names | reserved):
            raise ValueError("Crop ID repeated across sets.")
        all_names.update(names)
        rows = read_rows(results / (name + ".csv"))
        if {r["crop"] for r in rows} != set(names):
            raise ValueError("Missing crop in the published trials.")
        totals[name] = summarize(rows)
        crops = crop_stats(rows, names, name)
        by_crop.extend(crops)
        intervals.extend(replicate(crops, names, name))
    write_rows(results / "reader_summary.csv", reviewed)
    write_rows(results / "per_crop.csv", by_crop)
    write_rows(results / "intervals.csv", intervals)
    (results / "summary.json").write_text(
        json.dumps(totals, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(real, indent=2))
    return totals, reviewed, intervals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    report(parser.parse_args().output)
