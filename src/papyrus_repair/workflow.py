"""Auditable file workflow. Nothing is applied until specific IDs are accepted."""

import hashlib
import json
import re
from dataclasses import asdict
from pathlib import Path

import numpy as np

from . import Gap, Limits, __version__, edit, propose, topology
from .core import fingerprint
from .volumes import check_pair, read_volume, write_volume


def digest(record):
    blob = json.dumps(
        record,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(blob.encode("ascii")).hexdigest()


def seal(record):
    return {**record, "sha256": digest(record)}


def store_json(path, record):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(record, f, allow_nan=False, indent=2)
        f.write("\n")


def load_record(path, schema):
    record = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(record, dict) or record.get("schema") != schema:
        raise ValueError(f"Expected {schema}.")
    expected = record.pop("sha256", None)
    if digest(record) != expected:
        raise ValueError("File digest changed. Recreate it from the trusted input.")
    record["sha256"] = expected
    return record


def blocks(f):
    return [g.points.tolist() for g in f.edits]


def make_plan(scan, labels, *, name="crop", hole_mask=None, radius=3, protect=None):
    check_pair(scan, labels)
    if hole_mask is not None:
        check_pair(labels, hole_mask)
    protection = {}
    if protect is not None:
        check_pair(labels, protect)
        if protect.data.dtype.kind not in "biu":
            raise ValueError("Use an integer or boolean protection mask.")
        protection["protect_sha256"] = fingerprint(protect.data)
    findings = propose(
        scan.data,
        labels.data,
        radius=radius,
        hole_mask=None if hole_mask is None else hole_mask.data,
    )
    grid = labels.grid()
    for field in ("spacing_zyx", "translation_zyx", "units_zyx"):
        if grid[field] is None:
            grid[field] = scan.grid()[field]
    entries = []
    for f in findings:
        if protect is not None and np.any(protect.data[f.gap.index()] != 0):
            # Preserve the entire candidate if even a fringe voxel is marked.
            f.status = "hold"
            f.edits = []
            f.reasons.insert(0, "overlaps protection mask")
        elements = f.summary(labels.origin)
        elements["add_zyx"] = blocks(f)
        entries.append(elements)
    record = seal(
        {
            "schema": "papyrus-plan/1",
            **protection,
            "version": __version__,
            "name": name,
            "grid": grid,
            "labels_sha256": fingerprint(labels.data),
            "ct_sha256": fingerprint(scan.data),
            "hole_mask_sha256": None
            if hole_mask is None
            else fingerprint(hole_mask.data),
            "radius": radius if hole_mask is None else None,
            "limits": asdict(Limits()),
            "topology": topology(labels.data == 1)._asdict(),
            "findings": entries,
        }
    )
    return record, findings


def save_plan(folder, record, findings, scan, labels):
    from .viewer import render

    folder = Path(folder)
    if folder.exists():
        raise FileExistsError("Choose a new plan directory.")
    page = render(record, findings, scan.data, labels.data)
    folder.mkdir(parents=True, exist_ok=False)
    store_json(folder / "plan.json", record)
    (folder / "review.html").write_text(page, encoding="utf-8")


def _verified_approval(plan, decisions, accept):
    if (decisions is None) == (accept is None):
        raise ValueError("Choose exactly one approval source.")
    if decisions is not None:
        approval = json.loads(Path(decisions).read_text(encoding="utf-8"))
        if (
            not isinstance(approval, dict)
            or approval.get("schema") != "papyrus-decisions/1"
            or approval.get("plan_sha256") != plan["sha256"]
        ):
            raise ValueError("This decision file belongs to a different plan.")
        accept = approval.get("accept")
        leave = approval.get("leave", [])
        if (
            not isinstance(leave, list)
            or any(not isinstance(k, str) for k in leave)
            or (isinstance(accept, list) and any(k in accept for k in leave))
        ):
            raise ValueError("Invalid or conflicting decisions for this plan.")
    if (
        not isinstance(accept, list)
        or not accept
        or any(
            not isinstance(k, str) or not re.fullmatch(r"P\d{3,}", k) for k in accept
        )
        or len(set(accept)) != len(accept)
    ):
        raise ValueError(
            "Choose at least one eligible proposal, with no duplicate IDs."
        )
    items = plan["findings"]
    if len({r["id"] for r in items}) != len(items):
        raise ValueError("Ambiguous plan IDs.")
    chosen = [r for r in items if r["id"] in accept]
    if len(chosen) != len(accept) or any(
        r["status"] != "propose" or not r["add_zyx"] for r in chosen
    ):
        raise ValueError("An ID is missing or is not an eligible proposal.")
    return chosen


def _points(raw, shape):
    p = np.asarray(raw)
    if (
        p.dtype.kind not in "iu"
        or p.ndim != 2
        or p.shape[1] != 3
        or not 0 < len(p) <= Limits().max_size
        or np.any(p <= 0)
        or np.any(p >= np.asarray(shape) - 1)
    ):
        raise ValueError("Invalid coordinate block.")
    return p.astype(np.int64)


def _load_source(path, key, grid):
    low = grid["origin_zyx"]
    high = [a + b for a, b in zip(low, grid["shape_zyx"], strict=True)]
    v = read_volume(path, key=key, roi=(*low, *high))
    if list(v.full_shape) != grid["source_shape_zyx"]:
        raise ValueError("Source shape differs from plan.")
    for name in ("spacing_zyx", "translation_zyx", "units_zyx"):
        a, b = grid.get(name), v.grid().get(name)
        if a is not None and b is not None and list(a) != list(b):
            raise ValueError("Source metadata changed.")
    return v.data


def apply_plan(
    label_path,
    plan_path,
    destination,
    *,
    decisions=None,
    accept=None,
    key=None,
    ct_path=None,
    ct_key=None,
    fmt="tif",
):
    plan = load_record(plan_path, "papyrus-plan/1")
    chosen = _verified_approval(plan, decisions, accept)
    grid = plan["grid"]
    labels = _load_source(label_path, key, grid)
    if fingerprint(labels) != plan["labels_sha256"]:
        raise ValueError("Labels differ from those used for review.")
    if ct_path is not None:
        scan = _load_source(ct_path, ct_key, grid)
        if fingerprint(scan) != plan["ct_sha256"]:
            raise ValueError("CT differs from the scan used for review.")
        del scan
    steps = []
    out = labels
    for entry in chosen:
        pieces = [Gap(_points(p, labels.shape)) for p in entry["add_zyx"]]
        size = sum(len(g.points) for g in pieces)
        if size != entry["proposed_voxels"] or size > Limits().max_size:
            raise ValueError("Inconsistent edit size.")
        out, previous, updated = edit(out, pieces)
        steps.append(
            {
                "id": entry["id"],
                "source_center_zyx": entry["source_center_zyx"],
                "before": previous._asdict(),
                "after": updated._asdict(),
                "added": size,
                "add_zyx": entry["add_zyx"],
            }
        )
    if steps[0]["before"] != plan["topology"]:
        raise ValueError("Input topology differs from plan.")
    if fmt not in ("tif", "zarr"):
        raise ValueError("Choose tif or zarr.")
    directory = Path(destination)
    directory.mkdir(parents=True, exist_ok=False)
    name = "labels." + fmt
    write_volume(directory / name, out, grid)
    expected = fingerprint(out)
    if fingerprint(read_volume(directory / name).data) != expected:
        raise ValueError("Round trip failed. Do not use this output.")
    receipt = seal(
        {
            "schema": "papyrus-receipt/1",
            "version": __version__,
            "plan_sha256": plan["sha256"],
            "grid": grid,
            "file": name,
            "before_sha256": plan["labels_sha256"],
            "after_sha256": expected,
            "ct_rechecked": ct_path is not None,
            "accepted": [r["id"] for r in chosen],
            "added": int(np.count_nonzero(out != labels)),
            "before": steps[0]["before"],
            "after": steps[-1]["after"],
            "steps": steps,
        }
    )
    store_json(directory / "receipt.json", receipt)
    return receipt


def undo(directory, destination):
    directory = Path(directory)
    receipt = load_record(directory / "receipt.json", "papyrus-receipt/1")
    if receipt["file"] not in ("labels.tif", "labels.zarr"):
        raise ValueError("Unknown output file.")
    result = read_volume(directory / receipt["file"]).data
    if fingerprint(result) != receipt["after_sha256"]:
        raise ValueError("Refusing to undo a modified result.")
    original = result.copy()
    for step in reversed(receipt["steps"]):
        for block in step["add_zyx"]:
            p = _points(block, original.shape)
            original[tuple(p.T)] = 0
    if fingerprint(original) != receipt["before_sha256"]:
        raise ValueError("Reversal did not reproduce the original crop.")
    write_volume(destination, original, receipt["grid"])
    if fingerprint(read_volume(destination).data) != receipt["before_sha256"]:
        raise ValueError("Restored volume failed round-trip verification.")
    return receipt["before_sha256"]
