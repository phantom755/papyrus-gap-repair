"""Small invented phantom, independent of Vesuvius scans and labels."""

import numpy as np
from scipy import ndimage as ndi


def phantom():
    """One smooth puncture and one tunnel between badly joined sheets."""
    z, y, x = np.indices((65, 79, 135), dtype=np.float32)
    sheet = 31 + 0.08 * (y - 39) + 0.002 * (x - 32) ** 2
    first = (abs(z - sheet) < 1.55) & (x < 63)
    left = (x > 73) & (abs(z - 27) <= 1)
    right = (x > 73) & (abs(z - 37) <= 1)
    true = first | left | right
    rng = np.random.default_rng(491)
    signal = ndi.gaussian_filter(true.astype(np.float32), 1.05)
    scan = (
        24
        + signal * (186 + 22 * np.cos(y * 0.44 + x * 0.19))
        + rng.normal(0, 11, z.shape)
    )
    labels = true.copy()
    labels[(x - 32) ** 2 + (y - 39) ** 2 <= 2.55**2] = False
    contacts = (
        ((abs(x - 102) - 3.5) ** 2 + (y - 39) ** 2 <= 1.7**2) & (z >= 27) & (z <= 37)
    )
    labels |= contacts
    out = labels.astype(np.uint8)
    out[:2] = 2
    return np.uint8(np.clip(scan, 0, 255)), out
