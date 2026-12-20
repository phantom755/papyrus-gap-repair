"""Build an offline reviewer with small synchronized CT and label windows."""

import base64
import json
from importlib.resources import files

import numpy as np


def _encode(a):
    return base64.b64encode(np.ascontiguousarray(a, dtype=np.uint8)).decode("ascii")


def _patch(f, scan, labels, comparisons):
    candidates = f.gap.points
    target = np.concatenate([g.points for g in f.edits]) if f.edits else candidates
    # Start on a real changed voxel even for nonconvex or hollow masks.
    anchor = target[np.argmin(np.sum((target - target.mean(0)) ** 2, axis=1))]
    size = np.asarray(scan.shape)
    width = np.minimum(
        size, np.maximum(45, np.minimum(np.ptp(candidates, axis=0) + 27, 81))
    )
    # A proposed edit is always shown in its entirety.
    if f.edits:
        width = np.minimum(size, np.maximum(width, np.ptp(target, axis=0) + 7))
    lower = np.clip(anchor - width // 2, 0, size - width)
    if f.edits:
        lower = np.clip(
            np.minimum(lower, target.min(0) - 3),
            target.max(0) - width + 1,
            size - width,
        )
        lower = np.maximum(lower, 0)
    stop = lower + width
    slices = tuple(slice(a, b) for a, b in zip(lower, stop, strict=True))
    ct = scan[slices].astype(np.float64)
    low, high = np.percentile(ct, (0.5, 99.7))
    if high <= low:
        low, high = ct.min(), ct.max()
    if high <= low:
        high = low + 1
    data = np.rint(np.clip((ct - low) / (high - low), 0, 1) * 255)
    mask = labels[slices].astype(np.uint8)
    inside = np.all((candidates >= lower) & (candidates < stop), axis=1)
    ix = tuple((candidates[inside] - lower).T)
    mask[ix] |= 4
    for g in f.edits:
        if not np.all((g.points >= lower) & (g.points < stop)):
            raise ValueError("Incomplete proposed patch in reviewer.")
        mask[tuple((g.points - lower).T)] |= 8
    counts = {}
    for name, bit in (("slice2d", 16), ("k2", 32), ("geometry", 64), ("cross2", 128)):
        if name in comparisons:
            addition = comparisons[name][slices]
            mask[ix] |= addition[ix].astype(np.uint8) * bit
            counts[name] = int(comparisons[name][f.gap.index()].sum())
    return {
        "low": float(low),
        "high": float(high),
        "shape": width.tolist(),
        "start": lower.tolist(),
        "focus": (anchor - lower).tolist(),
        "ct": _encode(data),
        "mask": _encode(mask),
        "counts": counts,
        "clipped": int((~inside).sum()),
    }


def render(record, findings, scan, labels, comparisons=None):
    public = {k: v for k, v in record.items() if k != "findings"}
    public["findings"] = [
        {k: v for k, v in d.items() if k != "add_zyx"} for d in record["findings"]
    ]
    for item, f in zip(public["findings"], findings, strict=True):
        if item["id"] != f.key:
            raise ValueError("Display order differs from plan.")
        item["view"] = _patch(f, scan, labels, comparisons or {})
    template = (
        files("papyrus_repair").joinpath("review.html").read_text(encoding="utf-8")
    )
    payload = json.dumps(
        public, ensure_ascii=True, allow_nan=False, separators=(",", ":")
    )
    # Never interpolate a file name or annotation directly into HTML or JS.
    payload = (
        payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    )
    return template.replace("!!PAPYRUS_DATA!!", payload)
