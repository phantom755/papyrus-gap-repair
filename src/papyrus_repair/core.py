"""Propose and apply sparse edits to 0/1/2 papyrus surface labels."""

import hashlib
from dataclasses import dataclass, field

import numpy as np

from .evidence import Limits, measure, objections
from .refine import trim
from .topology import Betti, Gap, blobs, check_edit, locate, topology


@dataclass
class Finding:
    key: str
    gap: Gap
    status: str
    reasons: list[str] = field(default_factory=list)
    evidence: dict = field(default_factory=dict)
    edits: list[Gap] = field(default_factory=list)

    def summary(self, origin=(0, 0, 0)):
        center = self.gap.center
        return {
            "id": self.key,
            "status": self.status,
            "reasons": self.reasons,
            "center_zyx": center.tolist(),
            "source_center_zyx": (center + origin).tolist(),
            "voxels": len(self.gap.points),
            "located_handles": self.gap.handles,
            "proposed_voxels": sum(len(p.points) for p in self.edits),
            "pieces": len(self.edits),
            "evidence": self.evidence,
        }


def fingerprint(volume):
    a = np.ascontiguousarray(volume)
    h = hashlib.sha256()
    h.update((a.dtype.str + str(a.shape)).encode("ascii"))
    h.update(memoryview(a).cast("B"))
    return h.hexdigest()


def _check_labels(labels):
    if labels.ndim != 3 or not labels.size or labels.dtype.kind not in "uib":
        raise ValueError("Expected a nonempty integer Z,Y,X label volume.")
    if labels.min() < 0 or labels.max() > 2:
        raise ValueError("Labels must use 0 background, 1 surface, 2 ignore.")


DEFAULT_LIMITS = Limits()


def assess(scan, labels, gap: Gap, key="P001", limits=DEFAULT_LIMITS) -> Finding:
    p = gap.points

    def hold(reason):
        return Finding(key, gap, "hold", [reason])

    # Structural vetoes are whole-edit decisions, never silent clipping.
    if len(p) > limits.max_size:
        return hold("large region")
    if np.any(gap.center < limits.border) or np.any(
        gap.center >= np.asarray(labels.shape) - limits.border
    ):
        return hold("center near crop face")
    if np.any(p.min(0) == 0) or np.any(p.max(0) >= np.asarray(labels.shape) - 1):
        return hold("touches crop face")
    problem = check_edit(labels, gap, preliminary=True)
    if problem is not None:
        return hold(problem)
    measured = measure(scan, labels, gap)
    blockers = objections(measured, limits)
    if blockers:
        return Finding(key, gap, "review", blockers, measured)
    edits, reason = trim(labels, gap)
    if reason:
        return Finding(key, gap, "hold", [reason], measured)
    return Finding(key, gap, "propose", [], measured, edits)


def propose(
    scan, labels, *, hole_mask=None, radius=3, limits=DEFAULT_LIMITS
) -> list[Finding]:
    """Propose connected fills on aligned, isotropic arrays. Inputs stay unchanged."""
    _check_labels(labels)
    if scan.shape != labels.shape or scan.dtype.kind not in "uif":
        raise ValueError("Expected a real CT volume matching the Z,Y,X labels.")
    if scan.dtype.kind == "f" and not np.isfinite(scan).all():
        raise ValueError("CT contains non-finite values.")
    if hole_mask is None:
        gaps = locate(labels, radius)
    else:
        if hole_mask.shape != labels.shape or hole_mask.dtype.kind not in "biu":
            raise ValueError("Expected a matching integer or boolean candidate mask.")
        gaps = sorted(
            (Gap(pts) for pts in blobs(hole_mask != 0)), key=lambda g: tuple(g.center)
        )
    return [assess(scan, labels, g, f"P{i:03d}", limits) for i, g in enumerate(gaps, 1)]


def edit(labels, selected: list[Gap]) -> tuple[np.ndarray, Betti, Betti]:
    """Apply exactly the approved subset or fail without writing any change."""
    _check_labels(labels)
    out = labels.copy()
    before = topology(out == 1)
    for gap in selected:
        pts = gap.points
        if (
            pts.dtype.kind not in "iu"
            or pts.ndim != 2
            or pts.shape[1] != 3
            or len(pts) == 0
        ):
            raise ValueError("Invalid edit coordinates.")
        if len(np.unique(pts, axis=0)) != len(pts):
            raise ValueError("Repeated edit coordinates.")
        if np.any(pts <= 0) or np.any(pts >= np.asarray(labels.shape) - 1):
            raise ValueError("Edit outside the interior of this volume.")
        problem = check_edit(out, gap)
        if problem:
            raise ValueError("Unsafe edit or interaction: " + problem)
        out[gap.index()] = 1
    after = topology(out == 1) if selected else before
    if (
        before.components != after.components
        or before.cavities != after.cavities
        or before.handles - after.handles < len(selected)
    ):
        raise ValueError("Whole-volume topology check failed.")
    return out, before, after
