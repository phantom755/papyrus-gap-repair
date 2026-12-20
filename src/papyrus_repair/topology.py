"""Digital topology of one isotropic Z,Y,X region. No model weights or data tables."""

from dataclasses import dataclass
from typing import NamedTuple

import cc3d
import numpy as np
from scipy import ndimage as ndi

FULL = np.ones((3, 3, 3), bool)
CROSS = ndi.generate_binary_structure(3, 1)


class Betti(NamedTuple):
    components: int
    handles: int
    cavities: int


def _expanded(a, axis):
    """Incidence on the two faces perpendicular to axis. Input has low padding."""
    out = a.copy()
    t = np.swapaxes(out, axis, 0)
    s = np.swapaxes(a, axis, 0)
    np.logical_or(s[1:], s[:-1], out=t[:-1])
    return out


def euler(mask: np.ndarray) -> int:
    """Euler characteristic V-E+F-C of the union of closed unit cubes.

    A voxel claims both endpoints on an expanded axis. OR counts every
    shared face, edge or vertex just once, even along a diagonal touch.
    """
    c = np.pad(mask.astype(bool, copy=False), ((1, 0),) * 3)
    count = np.count_nonzero
    total = -count(c)
    for axis in range(3):
        f = _expanded(c, axis)
        total += count(f)
        for j in range(axis + 1, 3):
            e = _expanded(f, j)
            total -= count(e)
            if (axis, j) == (0, 1):
                total += count(_expanded(e, 2))
    return int(total)


def cavities(mask):
    """Count enclosed 6-connected background components."""
    inverse = np.pad(~mask, 1, constant_values=True)
    _, n = cc3d.connected_components(inverse, connectivity=6, return_N=True)
    return int(n) - 1


def topology(mask) -> Betti:
    fg = np.asarray(mask, bool)
    if fg.ndim != 3 or not fg.size:
        raise ValueError("Expected a nonempty 3-D foreground mask.")
    _, count = cc3d.connected_components(fg, connectivity=26, return_N=True)
    b2 = cavities(fg)
    return Betti(int(count), int(count) + b2 - euler(fg), b2)


@dataclass(frozen=True)
class Gap:
    """Coordinates in the input region, always in array order (z, y, x)."""

    points: np.ndarray
    handles: int = 0

    def __post_init__(self):
        # Window padding must never wrap narrow or unsigned coordinates.
        p = np.asarray(self.points)
        if p.dtype.kind not in "iu" or p.ndim != 2 or p.shape[1] != 3 or not len(p):
            raise ValueError("Expected a nonempty N x 3 integer coordinate array.")
        if p.dtype.kind == "u" or p.dtype.itemsize < 4:
            if p.max() > np.iinfo(np.intp).max:
                raise ValueError("Coordinate exceeds platform index range.")
            p = p.astype(np.intp)
        object.__setattr__(self, "points", p)

    @property
    def center(self):
        return np.rint(self.points.mean(axis=0)).astype(int)

    def window(self, shape, pad):
        start = np.maximum(0, self.points.min(0) - pad)
        stop = np.minimum(shape, self.points.max(0) + pad + 1)
        return tuple(
            slice(int(a), int(b)) for a, b in zip(start, stop, strict=True)
        ), start

    def index(self):
        return tuple(self.points.T)


def blobs(mask):
    """Deterministically enumerate connected components of an edit mask."""
    ids, n = cc3d.connected_components(
        np.ascontiguousarray(mask, bool), connectivity=26, return_N=True
    )
    if not n:
        return
    boxes = ndi.find_objects(ids)
    sizes = np.bincount(ids.ravel())
    for idx in sorted(range(1, n + 1), key=lambda k: (-int(sizes[k]), k)):
        sl = boxes[idx - 1]
        offset = np.array([s.start for s in sl], dtype=np.int32)
        yield np.argwhere(ids[sl] == idx).astype(np.int32) + offset


def _change(mask, points):
    sl, offset = Gap(points).window(mask.shape, 1)
    local = mask[sl]
    after = local.copy()
    after[tuple((points - offset).T)] = True
    return euler(after) - euler(local)


def locate(labels: np.ndarray, radius: int = 3, min_size: int = 100) -> list[Gap]:
    """Find handle-closing edits on each component, largest prospective edit first.

    The cube closing generates candidates only. Its other additions
    (most often outside corners) never enter the repair. Location follows
    the conventions of the published label topology audit, so the output
    can be checked against the same public reader judgements.
    """
    if type(radius) is not int or not 1 <= radius <= 10:
        raise ValueError("The closing radius must be an integer from 1 to 10.")
    ids, n = cc3d.connected_components(labels == 1, connectivity=26, return_N=True)
    if not n:
        return []
    sizes = np.bincount(ids.ravel())
    gaps = []
    for k, box in enumerate(ndi.find_objects(ids), 1):
        if sizes[k] < min_size:
            continue
        obj = ids[box] == k
        b2 = cavities(obj)
        left = 1 + b2 - euler(obj)
        if left < 1:
            continue
        d = 2 * radius + 1
        wide = ndi.maximum_filter(np.pad(obj, radius), size=d, mode="constant")
        added = ndi.minimum_filter(wide, size=d, mode="constant")[
            (slice(radius, -radius),) * 3
        ]
        added &= labels[box] == 0
        del wide
        offset = np.array([s.start for s in box], dtype=np.int32)
        for points in blobs(added):
            gain = _change(obj, points)
            if gain <= 0:
                continue
            index = tuple(points.T)
            sl, start = Gap(points).window(obj.shape, 1)
            local = ndi.maximum_filter(obj[sl], 3)
            if not np.any(local[tuple((points - start).T)]):
                continue
            obj[index] = True
            new_b2 = cavities(obj)
            fixed = gain + b2 - new_b2
            if fixed <= 0:
                obj[index] = False
                continue
            gaps.append(Gap(points + offset, fixed))
            left -= fixed
            b2 = new_b2
            if left == 0:
                break
    return sorted(gaps, key=lambda g: tuple(g.center))


def check_edit(labels, gap: Gap, *, preliminary=False) -> str | None:
    """Check a proposed addition at the time of application.

    Require ONE local foreground component touching the patch and no split
    or disappearance of a local background component. Passing these checks
    also preserves global b0 and b2, since the exterior is unchanged. Positive
    Euler change then implies fewer handles. A short window can conservatively
    veto a connection that exists only outside the window.
    """
    sl, start = gap.window(labels.shape, 16)
    local = labels[sl]
    p = gap.points - start
    idx = tuple(p.T)
    if (local[idx] != 0).any():
        return "non-background voxel"
    add = np.zeros_like(local, bool)
    add[idx] = True
    if cc3d.connected_components(add, connectivity=26, return_N=True)[1] != 1:
        return "disconnected edit"
    fg = local == 1
    near = ndi.binary_dilation(add, FULL)
    comp = cc3d.connected_components(fg, connectivity=26)
    if len(np.unique(comp[near & fg])) != 1:
        return "would join components or add an island"
    if _change(fg, p) <= 0:
        return "no handle reduction"
    # A 6-connected chunk removed from the background needs a surviving
    # path around it. Check the complete local component correspondence.
    # At candidate screening only, allow the subsequent trim to separate
    # an enclosed pocket from a repairable through-hole. All actual edits
    # must pass this check in full, twice (proposal and application).
    if not preliminary and not _background_preserved(fg, p):
        # A sheet crossing the entire sub-window makes the two mouths
        # of a legitimate puncture look like separate cavities. Only the
        # actual volume boundary has a known shared exterior.
        padded = np.pad(labels == 1, 1)
        if not _background_preserved(padded, gap.points + 1):
            return "would change an enclosed cavity"
    return None


def _background_preserved(fg, points):
    before = ~fg
    pre, n = cc3d.connected_components(before, connectivity=6, return_N=True)
    # Can a pre-existing connected void be consumed in its entirety?
    # Only components with voxels inside the edit can disappear.
    index = tuple(points.T)
    keys, counts = np.unique(pre[index], return_counts=True)
    if np.any(cc3d.statistics(pre)["voxel_counts"][keys] == counts):
        return False
    del pre
    before[index] = False
    _, m = cc3d.connected_components(before, connectivity=6, return_N=True)
    return n == m
