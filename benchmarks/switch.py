"""Additional fixed-method challenge: holes in smooth false sheet connections.

These simulated label errors are in separate crops, with the CT unchanged.
Case generation uses only the label. Nothing is selected on method behavior.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cc3d
import numpy as np
import tifffile
from controls import CENTER, DIST2, MESH, RADIUS, Trial
from real import REF, write_rows
from stress import score, summarize

from papyrus_repair import topology


def frame(normal, rng):
    t = np.cross(normal, rng.standard_normal(3))
    size = np.linalg.norm(t)
    if size < 1e-9:
        return None
    return t / size, np.cross(normal, t / size)


def erase(a, rng):
    """Erase an oblique ellipse along a locally estimated sheet tangent."""
    ids = cc3d.connected_components(a == 1, connectivity=26)
    sheet = ids == ids[tuple(CENTER)]
    points = MESH[sheet & (DIST2 <= 5.5**2)]
    if len(points) < 24:
        return None
    normal = np.linalg.eigh(np.cov(points.T))[1][:, 0]
    axes = frame(normal, rng)
    if axes is None:
        return None
    u, v = axes
    major = rng.uniform(2.5, 4.75)
    minor = rng.uniform(1.15, 2.3)
    ix = sheet & (DIST2 <= 6**2)
    local = MESH[ix]
    disk = ((local @ u / major) ** 2 + (local @ v / minor) ** 2 < 1) & (
        abs(local @ normal) < 3
    )
    b = a.copy()
    b[ix] = np.where(disk, 0, b[ix])
    return b, CENTER


def false_sheet(a, rng):
    """Add a sloping slab with a perforation across two distinct components.

    Form a connection between two nearby labels, then omit an ellipse in
    the connecting material where the original labels were all background.
    Correct treatment is to avoid thickening this false connection.
    """
    ids, n = cc3d.connected_components(a == 1, connectivity=26, return_N=True)
    if n < 2:
        return None
    obj = ids[tuple(CENTER)]
    pool = np.argwhere((ids != 0) & (ids != obj) & (DIST2 <= 19**2))
    if not len(pool):
        return None
    q = pool[np.argmin(np.sum((pool - CENTER) ** 2, axis=1))]
    p = CENTER
    length = float(np.linalg.norm(q - p))
    if not 7 <= length <= 19:
        return None
    direct = (q - p) / length
    axes = frame(direct, rng)
    if axes is None:
        return None
    tangent, across = axes
    angle = np.deg2rad(rng.uniform(10, 50))
    along = direct * np.cos(angle) + tangent * np.sin(angle)
    normal = np.cross(along, across)
    mid = (p + q) * 0.5 - CENTER
    near = (slice(2, -2),) * 3
    r = MESH[near] - mid
    u = r @ along
    v = r @ across
    w = r @ normal
    half_width = rng.uniform(5, 9)
    half_thick = rng.uniform(1.0, 1.8)
    half_length = length * 0.5 / np.cos(angle) + 2.0
    slab = (abs(w) < half_thick) & (abs(v) < half_width) & (abs(u) < half_length)
    hole = slab & (
        (u / rng.uniform(1.35, 2.5)) ** 2 + (v / rng.uniform(1.6, 3.5)) ** 2 <= 1.0
    )
    if not hole.any() or np.any(a[near][hole] != 0) or np.any(a[near][slab] == 2):
        return None
    # A bounded, internal defect. Do not let the subvolume crop the slab.
    coords = np.argwhere(slab)
    if np.any(coords.min(axis=0) == 0) or np.any(
        coords.max(axis=0) == np.asarray(slab.shape) - 1
    ):
        return None
    full = a.copy()
    full[near][slab] = 1
    reference = topology(a == 1)
    if reference.cavities or reference.handles:
        return None
    if topology(full == 1) != (reference.components - 1, 0, 0):
        return None
    full[near][hole] = 0
    return full, np.rint(CENTER + mid).astype(int)


def generate(name, scan, labels, count=10):
    valid = np.flatnonzero(labels == 1)
    if not len(valid):
        return
    number = int(name.split("_")[-1])
    used = []
    for code, kind in enumerate(("puncture", "bridges")):
        rng = np.random.default_rng(937100 + number * 10 + code)
        found = 0
        for _ in range(count * 70):
            if found >= count:
                break
            c = np.asarray(np.unravel_index(rng.choice(valid), labels.shape))
            if np.any(c < RADIUS) or np.any(c + RADIUS >= labels.shape):
                continue
            sl = tuple(slice(x - RADIUS, x + RADIUS + 1) for x in c)
            a = labels[sl]
            made = (false_sheet if code else erase)(a, rng)
            if made is None:
                continue
            b, local = made
            site = c + local - CENTER
            if used and np.min(np.linalg.norm(np.asarray(used) - site, axis=1)) < 30:
                continue
            base = topology(a == 1)
            if (
                base.handles
                or base.cavities
                or topology(b == 1) != (base.components - code, 1, 0)
            ):
                continue
            found += 1
            used.append(site)
            yield Trial(name, kind, found, site, a, b, scan[sl]), c


def run(item):
    name, data = item
    scan, labels = [
        tifffile.imread(data / d / (name + ".tif"), maxworkers=2)
        for d in ("images", "labels")
    ]
    out = []
    for t, c in generate(name, scan, labels):
        row = score(t)
        row["window_center_zyx"] = " ".join(map(str, c))
        out.append(row)
    print(name, len(out), "matched by input topology", flush=True)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("data", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    names = json.loads((REF / "switch.json").read_text())
    with ProcessPoolExecutor(args.workers) as pool:
        rows = [
            r for group in pool.map(run, [(n, args.data) for n in names]) for r in group
        ]
    write_rows(args.output / "switch.csv", rows)
    print(json.dumps(summarize(rows), indent=2))


if __name__ == "__main__":
    main()
