"""Check the digital topology independently and exercise hard vetoes."""

import numpy as np
import pytest
from scipy import ndimage as ndi
from skimage.measure import euler_number

from papyrus_repair import Gap, edit, locate, propose, topology
from papyrus_repair.example import phantom
from papyrus_repair.topology import _change, check_edit, euler


def test_cubical_euler_against_independent_lut():
    rng = np.random.default_rng(51442)
    for _ in range(96):
        shape = tuple(rng.integers(2, 17, size=3))
        a = rng.random(shape) < rng.uniform(0.01, 0.98)
        b = rng.random(shape) < 0.1
        chi = euler_number(a, connectivity=3)
        assert euler(a) == chi
        c = ndi.label(a, structure=np.ones((3,) * 3))[1]
        h = ndi.label(~np.pad(a, 1))[1] - 1
        assert topology(a) == (c, c + h - chi, h)
        if b.any():
            assert _change(a, np.argwhere(b)) == euler(a | b) - chi


def test_known_digital_solids():
    a = np.zeros((17, 17, 17), bool)
    assert topology(a) == (0, 0, 0)
    a[3:-3, 3:-3, 3:-3] = True
    assert topology(a) == (1, 0, 0)
    a[8, 8, 8] = False
    assert topology(a) == (1, 0, 1)
    a[:, 8, 8] = False
    assert topology(a) == (1, 1, 0)
    a[2, 2, 2] = True  # corner touch counts under 26-connectivity
    assert topology(a) == (1, 1, 0)
    a[0, 0, 0] = True
    assert topology(a) == (2, 1, 0)


def test_shell_mouth_cannot_be_sealed_as_a_handle():
    labels = np.zeros((41,) * 3, np.uint8)
    labels[10:31, 10:31, 10:31] = 1
    labels[11:30, 11:30, 11:30] = 0
    labels[10, 20, 20] = 0
    assert topology(labels == 1) == (1, 0, 0)
    plug = Gap(np.array([[10, 20, 20]]))
    assert check_edit(labels, plug) == "would change an enclosed cavity"
    with pytest.raises(ValueError, match="cavity"):
        edit(labels, [plug])


def test_merges_islands_ignored_and_outside():
    a = np.zeros((20,) * 3, np.uint8)
    a[6, 10, 10] = 1
    a[8, 10, 10] = 1
    a[10, 11, 9] = 2
    for coords in (
        [[7, 10, 10]],
        [[12, 12, 12]],
        [[10, 11, 9]],
        [[6, 10, 10]],
        [[7, 10, 10], [7, 10, 10]],
        [[0, 1, 1]],
        [[20, 1, 1]],
        [[-1, 1, 1]],
        [[1, 2, 3], [8, 10, 9]],
        [[1.5, 2, 3]],
        [[3, 4]],
    ):
        with pytest.raises(ValueError):
            edit(a, [Gap(np.array(coords))])
    assert np.count_nonzero(a) == 3


@pytest.mark.parametrize("axis", [0, 1, 2])
def test_flat_through_sheet_and_global_exterior(axis):
    z, y, x = np.indices((55,) * 3)
    sheet = abs(z - 27) <= 1
    hole = sheet & ((y - 27) ** 2 + (x - 27) ** 2 <= 4)
    labels = np.swapaxes((sheet & ~hole).astype(np.uint8), 0, axis)
    ct = np.swapaxes(sheet.astype(np.uint8) * 186, 0, axis)
    untouched = labels.copy()
    fs = propose(ct, labels)
    assert len(fs) == 1 and fs[0].status == "propose"
    out, b, a = edit(labels, fs[0].edits)
    assert b == (1, 1, 0) and a == (1, 0, 0)
    assert np.array_equal(out, np.swapaxes(sheet, 0, axis))
    assert np.array_equal(labels, untouched)
    with pytest.raises(ValueError, match="non-background"):
        edit(labels, fs[0].edits * 2)


def test_ct_and_mask_vetoes():
    scan, labels = phantom()
    original = labels.copy()
    fs = propose(scan, labels)
    assert [f.status for f in fs] == ["propose", "review"]
    assert not fs[1].edits
    out, b, a = edit(labels, fs[0].edits)
    assert (b, a) == ((2, 2, 0), (2, 1, 0))
    assert np.array_equal(original, labels)
    assert np.array_equal(out[labels == 2], labels[labels == 2])
    assert (out != labels).sum() == 63
    assert not any(f.edits for f in propose(np.zeros_like(scan), labels))
    mask = np.zeros_like(labels)
    mask[fs[0].gap.index()] = 255
    assert propose(scan, labels, hole_mask=mask)[0].status == "propose"
    labels[tuple(fs[0].gap.points[0])] = 2
    assert propose(scan, labels, hole_mask=mask)[0].status == "hold"
    assert not propose(scan, labels, hole_mask=np.zeros_like(mask))


def test_two_distinct_repairs_one_crop():
    z, y, x = np.indices((55, 55, 75))
    sheet = abs(z - 27) <= 1
    punctures = ((x - 18) ** 2 + (y - 27) ** 2 <= 4) | (
        (x - 57) ** 2 + (y - 27) ** 2 <= 4
    )
    labels = np.uint8(sheet & ~punctures)
    fs = propose(np.uint8(sheet) * 128, labels)
    assert len(fs) == 2
    assert all(f.status == "propose" for f in fs)
    for i in (0, 1):
        assert edit(labels, fs[i].edits)[2] == (1, 1, 0)
    out, b, a = edit(labels, fs[0].edits + fs[1].edits)
    assert np.array_equal(out, sheet)
    assert (b, a) == ((1, 2, 0), (1, 0, 0))


@pytest.mark.parametrize(
    "dtype", [np.uint8, np.uint16, np.uint32, np.uint64, np.int8, np.int16]
)
def test_manual_gap_near_low_boundary(dtype):
    labels = np.zeros((23,) * 3, np.uint8)
    labels[11] = 1
    labels[11, 11, 11] = 0
    g = Gap(np.array([[11, 11, 11]], dtype=dtype))
    assert g.window(labels.shape, 16)[0][0] == slice(0, 23)
    assert edit(labels, [g])[2] == (1, 0, 0)


def test_reject_invalid_volumes_and_radii():
    a = np.zeros((10, 11, 12), np.uint8)
    for scan, labels in (
        (a, a + 3),
        (a, a.astype(float)),
        (a, a[0]),
        (a[0], a),
        (a + np.nan, a),
        (a + np.inf, a),
        (a.astype(complex), a),
        (a, a.astype(int) - 1),
        (a[:0], a[:0]),
    ):
        with pytest.raises(ValueError):
            propose(scan, labels)
    for rad in (-1, 0, 1.5, True, 11):
        with pytest.raises(ValueError):
            locate(a, rad)
    for bad in (a[0], a.astype(float)):
        with pytest.raises(ValueError):
            propose(a, a, hole_mask=bad)
    assert propose(a, a) == []
    out, before, after = edit(a, [])
    assert out is not a and np.array_equal(out, a) and before == after
