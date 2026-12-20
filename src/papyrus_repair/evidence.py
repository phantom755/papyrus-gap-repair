"""Test the one-sheet hypothesis before committing a volumetric edit."""

import math
from dataclasses import dataclass

import cc3d
import numpy as np
from scipy import ndimage as ndi

from .topology import Gap


@dataclass(frozen=True)
class Limits:
    """Voxel-scale defaults for the curated, near-isotropic surface crops."""

    min_ct: float = 0.55
    min_sheet: float = 0.80
    max_angle: float = 22.5
    dark_angle: float = 15.0
    max_ratio: float = 1.5
    thickness_slack: float = 1.5
    max_size: int = 8192
    border: int = 6


def _normal(data, weight, sigma):
    """Dominant eigenvector of a weighted gradient second moment."""
    smoothed = ndi.gaussian_filter(data.astype(np.float32), sigma)
    grads = [g.ravel() for g in np.gradient(smoothed)]
    w = weight.ravel()
    tensor = np.empty((3, 3), dtype=np.float64)
    for i, a in enumerate(grads):
        wa = w * a
        for j in range(i + 1):
            tensor[i, j] = tensor[j, i] = np.sum(wa * grads[j], dtype=np.float64)
    eig, vec = np.linalg.eigh(tensor)
    # No directional information on a featureless patch.
    if eig[-1] <= 0:
        return np.zeros(3), 0.0
    return vec[:, -1], float(1 - max(0.0, eig[-2]) / eig[-1])


def _sample(img, pts, direction, offsets):
    coords = pts.T[:, :, None] + direction[:, None, None] * offsets
    return ndi.map_coordinates(img, coords, order=1, mode="nearest", output=np.float32)


def _width(obj, pts, direction):
    """Length of the contiguous foreground run containing each sample point."""
    offsets = np.arange(-13.0, 13.01, 0.5)
    inside = _sample(obj, pts, direction, offsets) >= 0.5
    mid = len(offsets) // 2
    right = inside[:, mid + 1 :]
    left = inside[:, mid - 1 :: -1]
    return 0.5 * (
        1
        + np.logical_and.accumulate(left, axis=1).sum(1)
        + np.logical_and.accumulate(right, axis=1).sum(1)
    )


def measure(scan, labels, gap: Gap):
    """Local CT and foreground directions are estimated independently.

    Compare the hypothetical surface against the *unchanged* scan. Never
    interpolate, relabel or expose new intensity values in the CT volume.
    """
    window, origin = gap.window(labels.shape, 20)
    img = scan[window]
    pts = gap.points - origin
    idx = tuple(pts.T)
    hole = np.zeros_like(img, bool)
    hole[idx] = True
    fg = (labels[window] == 1) | hole
    ids = cc3d.connected_components(fg, connectivity=26)
    obj = ids == ids[tuple(pts[0])]
    fields = {}
    for name, smooth, radius in (("fine", 1.0, 3.0), ("wide", 1.5, 6.0)):
        weight = ndi.gaussian_filter(hole.astype(np.float32), radius)
        normal, c_sheet = _normal(obj, weight, smooth)
        ct_normal, c_ct = _normal(img, weight, smooth)
        cosine = min(1.0, abs(float(normal @ ct_normal)))
        fields[name + "_angle"] = math.degrees(math.acos(cosine))
        fields[name + "_sheet"] = c_sheet
        fields[name + "_ct"] = c_ct

    # Width relative to nearby, unchanged sections of this same sheet.
    rim = ndi.maximum_filter(hole, 9) & ~ndi.maximum_filter(hole, 5) & obj
    rim_points = np.argwhere(rim)
    if not len(rim_points):
        return {}
    if len(rim_points) > 4096:
        rim_points = rim_points[np.linspace(0, len(rim_points) - 1, 4096, dtype=int)]
    fields["rim_width"] = float(np.median(_width(obj, rim_points, normal)))
    fields["edit_width"] = float(np.quantile(_width(obj, pts, normal), 0.90))

    # The writing surface is not necessarily the brightest voxel. Use
    # brightness only to tighten angular tolerance in low-support patches.
    line = _sample(
        ndi.gaussian_filter(img.astype(np.float32), 1.1), pts, normal, np.arange(-9, 10)
    )
    lo, hi = np.quantile(line, [0.03, 0.97])
    fields["support"] = (
        float(np.clip((line[:, 9].mean() - lo) / (hi - lo), 0, 1)) if hi > lo else 0.0
    )
    fields["normal_zyx"] = [float(x) for x in normal]
    return fields


def objections(fields, limits=Limits()):
    """Each gate can veto an addition. No gate alone can authorize it."""
    if not fields:
        return ["no rim to measure"]
    issues = []
    if (fields["fine_sheet"] + fields["wide_sheet"]) * 0.5 < limits.min_sheet:
        issues.append("inconsistent sheet direction")
    if (fields["fine_ct"] + fields["wide_ct"]) * 0.5 < limits.min_ct:
        issues.append("weak CT direction")
    theta = limits.max_angle if fields["support"] >= 0.5 else limits.dark_angle
    if max(fields["fine_angle"], fields["wide_angle"]) > theta:
        issues.append("scan and label directions disagree")
    if (
        fields["edit_width"]
        > limits.max_ratio * fields["rim_width"] + limits.thickness_slack
    ):
        issues.append("abnormally thick fill")
    return issues
