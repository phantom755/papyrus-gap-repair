"""Matched-mask baselines. These are small independent SciPy implementations."""

import cc3d
import numpy as np
from scipy import ndimage as ndi

from papyrus_repair import Limits
from papyrus_repair.core import assess


def geometry(scan, labels, findings):
    """Repeat with all CT gates disabled. Same rim, fit and topology."""
    limits = Limits(min_ct=0.0, max_angle=90.0, dark_angle=90.0)
    region = np.zeros(labels.shape, bool)
    for f in findings:
        g = assess(scan, labels, f.gap, limits=limits)
        for e in g.edits:
            region[e.index()] = True
    return region


def masks(labels, points):
    """Return addition masks. Every method is limited to the same candidate set."""
    fg = labels == 1
    region = np.zeros_like(fg)
    for p in points:
        region[tuple(p.T)] = True
    region &= labels == 0
    slice_fill = np.zeros_like(fg)
    for z in np.flatnonzero(region.any(axis=(1, 2))):
        slice_fill[z] = ndi.binary_fill_holes(fg[z]) & region[z]
    close = np.zeros_like(fg)
    if region.any():
        ids = cc3d.connected_components(fg, connectivity=26)
        for j, box in enumerate(ndi.find_objects(ids), 1):
            if not region[box].any():
                continue
            obj = ids[box] == j
            # 6-neighbour cross iterated twice. Pad so the boundary
            # convention is explicit even when a box hugs the sheet.
            b = ndi.binary_closing(np.pad(obj, 2), iterations=2)[2:-2, 2:-2, 2:-2]
            proposal = region[box] & b
            if not proposal.any():
                continue
            other = fg[box] & ~obj
            if np.any(ndi.maximum_filter(other, 3) & proposal):
                continue
            if (
                cc3d.connected_components(
                    obj | proposal, connectivity=26, return_N=True
                )[1]
                != 1
            ):
                continue
            close[box] |= proposal
    return {"slice2d": slice_fill, "cross2": close, "all": region}
