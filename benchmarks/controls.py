"""Create reproducible inserted defects in intact regions of *real* label crops.

Only labels are altered. Case selection never sees a CT intensity, a
decision score, a successful localization, or a method's output.
"""

from dataclasses import dataclass

import cc3d
import numpy as np

from papyrus_repair import topology

RADIUS = 25
WIDTH = 2 * RADIUS + 1
CENTER = np.full(3, RADIUS)
MESH = np.moveaxis(np.indices((WIDTH,) * 3, dtype=np.int16), 0, -1) - CENTER
DIST2 = np.square(MESH).sum(-1)


@dataclass
class Trial:
    name: str
    kind: str
    serial: int
    center: np.ndarray
    original: np.ndarray
    corrupt: np.ndarray
    scan: np.ndarray


def _puncture(a, rng, small):
    # A local erasure spanning a typical label thickness.
    radius = rng.uniform(1.35, 2.35) if small else rng.uniform(2.2, 4.0)
    delta = rng.uniform(-0.45, 0.45, 3)
    removed = (a == 1) & ((np.square(MESH - delta).sum(-1)) <= radius**2)
    b = a.copy()
    b[removed] = 0
    return b


def _bridges(a, rng, small):
    """Two short, parallel contacts between nearby *distinct* components."""
    ids, n = cc3d.connected_components(a == 1, connectivity=26, return_N=True)
    if n < 2:
        return None
    first = ids[tuple(CENTER)]
    other = (ids != 0) & (ids != first) & (DIST2 <= 16**2)
    if not other.any():
        return None
    pool = np.argwhere(other)
    b = pool[np.argmin(np.square(pool - CENTER).sum(1))]
    pool = np.argwhere((ids == first) & (DIST2 < 9**2))
    p = pool[np.argmin(np.square(pool - b).sum(1))]
    v = b - p
    length = np.linalg.norm(v)
    if length < (2 if small else 3) or length > (10 if small else 15):
        return None
    v = v / length
    tangent = np.cross(v, rng.normal(size=3))
    tangent /= np.linalg.norm(tangent)
    mid = (p + b) * 0.5 - CENTER
    # Paint two narrow tubes whose separation leaves a tunnel. Do not
    # alter the unlabelled region or force the tubes into it.
    radius = rng.uniform(0.8, 1.35) if small else rng.uniform(1.05, 1.85)
    side = radius + (rng.uniform(0.8, 1.8) if small else rng.uniform(1.15, 2.6))
    local = (slice(4, -4),) * 3
    delta = MESH[local] - mid
    t = delta @ v
    u = abs(delta @ tangent)
    perp2 = np.square(delta).sum(-1) - t * t - u * u
    new = (abs(t) < length * 0.5 + 2.5) & (perp2 + (u - side) ** 2 <= radius**2)
    if np.any((a[local] == 2) & new):
        return None
    out = a.copy()
    out[local][new] = 1
    return out


def cases(name, scan, labels, count=12, small=False):
    """Choose at most count defects of each kind, with no repeated centers.

    Require exactly one new handle and no change to cavity count. Positive
    cases remove a hole from one component. A negative must join two formerly
    distinct components. A case stays in the denominator even if the method
    cannot find the hole.
    """
    sample_number = int(name.split("_")[-1])
    valid = np.flatnonzero(labels == 1)
    if not len(valid):
        return
    centers = []
    for kind in ("puncture", "bridges"):
        seed = sample_number * 100 + int(kind == "bridges")
        rng = np.random.default_rng(seed)
        made = 0
        for _ in range(count * 50):
            if made >= count:
                break
            pos = rng.choice(valid)
            c = np.array(np.unravel_index(pos, labels.shape))
            if np.any(c < RADIUS) or np.any(c + RADIUS >= labels.shape):
                continue
            if centers and np.min(np.linalg.norm(np.asarray(centers) - c, axis=1)) < 30:
                continue
            window = tuple(slice(x - RADIUS, x + RADIUS + 1) for x in c)
            a = labels[window]
            b = (_puncture if kind == "puncture" else _bridges)(a, rng, small)
            if b is None:
                continue
            bc = topology(b == 1)
            if bc.handles != 1 or bc.cavities != 0:
                continue
            truth = topology(a == 1)
            if truth.handles or truth.cavities:
                continue
            if truth.components - bc.components != int(kind == "bridges"):
                continue
            made += 1
            centers.append(c)
            yield Trial(name, kind, made, c, a, b, scan[window])
