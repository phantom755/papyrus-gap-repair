"""Local surface fitting and homology-preserving removal of excess fill."""

import cc3d
import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

from .topology import FULL, Gap, _change, check_edit


def _deviation(mask, points):
    """Fitted plane error in units of a uniform slab's half thickness.

    For a distribution uniform between -h and h, variance is h**2/3.
    Estimate normal variance using the smallest eigenvalue of weighted
    local covariance. Use the original component, never a previous fill.
    """
    sites = np.argwhere(mask)
    tree = cKDTree(sites)
    k = min(len(sites), 192)
    if k < 6:
        return np.full(len(points), np.inf)
    chunks = []
    for start in range(0, len(points), 256):
        query = points[start : start + 256]
        # Select a deterministic subset at equal distances by rank within
        # the fixed input. The tree is built once on lexicographic indices.
        dist, ix = tree.query(query, k=k)
        delta = sites[ix] - query[:, None, :]
        weight = np.exp(-0.5 * (dist / 3.5) ** 2)
        weight /= np.maximum(weight.sum(axis=1, keepdims=True), 1e-30)
        center = np.einsum("ij,ijk->ik", weight, delta)
        residual = delta - center[:, None, :]
        cov = np.einsum("ij,ijk,ijl->ikl", weight, residual, residual)
        lam, vec = np.linalg.eigh(cov)
        d = np.abs((center * vec[:, :, 0]).sum(axis=1))
        half = np.sqrt(np.maximum(0.5, 3 * lam[:, 0] + 0.05))
        # Nearly collinear support cannot define a sheet.
        d[(lam[:, 1] < 0.25) | (dist[:, 0] > 6)] = np.inf
        chunks.append(d / half)
    return np.concatenate(chunks)


def _cores(fg, pts):
    """Exclude fringe pieces and completely enclosed voids.

    The closing mask is 26-connected but the air is 6-connected. Only
    face-connected pieces open to surviving background and increasing
    Euler characteristic are eligible for inclusion.
    """
    active = np.zeros_like(fg)
    active[tuple(pts.T)] = True
    ids, _n = ndi.label(active)
    exits = ndi.binary_dilation(~(fg | active)) & active
    keep = []
    for j in np.unique(ids[exits]):
        if j:
            p = pts[ids[tuple(pts.T)] == j]
            if _change(fg, p) > 0:
                keep.append(p)
    return keep


def trim(labels, gap):
    """Return small, independently checkable edits; never extend the candidate."""
    window, offset = gap.window(labels.shape, 12)
    fg = labels[window] == 1
    pts = gap.points - offset
    cores = _cores(fg, pts)
    if not cores:
        return [], "no open passage to repair"
    ids = cc3d.connected_components(fg, connectivity=26)
    contact = np.zeros_like(fg)
    contact[tuple(pts.T)] = True
    neighbours = np.unique(ids[ndi.binary_dilation(contact, FULL) & fg])
    if len(neighbours) != 1:
        return [], "ambiguous neighbouring sheet"
    material = ids == neighbours[0]
    edits = []
    for core in cores:
        target = _change(fg, core)
        score = _deviation(material, core)
        for level in (0.75, 0.875, 1.0):
            subset = core[score <= level]
            if not len(subset):
                continue
            parts = _cores(fg, subset)
            if not parts:
                continue
            slim = np.concatenate(parts)
            if _change(fg, slim) != target:
                continue
            proposals = [Gap(p + offset) for p in parts]
            if any(check_edit(labels, p) is not None for p in proposals):
                continue
            edits.extend(proposals)
            break
        else:
            return [], "insufficient support for a thin repair"
    return edits, None
