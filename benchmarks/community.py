"""Supplemental community comparison, independent of the frozen stress protocol."""

import cc3d
import numpy as np
from baselines import geometry, masks
from scipy import ndimage as ndi


def close_k2(labels, region):
    """Use zero exterior at each unpadded component box, matching the audit.

    Like the padded 'cross2' baseline, this includes a component merge
    guard. Only the component-box boundary convention differs.
    """
    fg = labels == 1
    result = np.zeros_like(fg)
    ids = cc3d.connected_components(fg, connectivity=26)
    for index, box in enumerate(ndi.find_objects(ids), 1):
        if box is None or not region[box].any():
            continue
        obj = ids[box] == index
        added = region[box] & ndi.binary_closing(obj, iterations=2)
        if not added.any():
            continue
        if np.any(ndi.maximum_filter(fg[box] & ~obj, 3) & added):
            continue
        if (
            cc3d.connected_components(added | obj, connectivity=26, return_N=True)[1]
            == 1
        ):
            result[box] |= added
    return result


def compare(scan, labels, findings):
    result = masks(labels, [f.gap.points for f in findings])
    result["k2"] = close_k2(labels, result["all"])
    result["geometry"] = geometry(scan, labels, findings)
    return result


def check_public_fractions(reviewed, prior):
    """Reproduce both published fractions to the printed decimal precision."""
    by_id = {r["id"]: r for r in prior}
    for item in reviewed:
        prev = by_id[item["id"]]
        for name, reference in (
            ("slice2d", "frac_2d_hole_fill"),
            ("k2", "frac_closed_k2"),
        ):
            fraction = int(item[name + "_add"]) / int(item["size"])
            if abs(fraction - float(prev[reference])) > 0.000501:
                raise AssertionError(f"Baseline mismatch at {item['id']} for {name}.")
