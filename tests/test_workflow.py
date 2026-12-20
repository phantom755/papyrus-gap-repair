"""End-to-end review, registration checks and lossless reversal."""

import base64
import json

import numpy as np
import pytest
import tifffile

from papyrus_repair.cli import main
from papyrus_repair.core import fingerprint
from papyrus_repair.example import phantom
from papyrus_repair.viewer import render
from papyrus_repair.volumes import Volume, check_pair, read_volume, write_volume
from papyrus_repair.workflow import apply_plan, load_record, make_plan, seal, undo


@pytest.fixture
def demo(tmp_path):
    folder = tmp_path / "demo"
    assert main(["demo", str(folder)]) == 0
    p = folder / "review" / "plan.json"
    return folder, p, load_record(p, "papyrus-plan/1")


def test_approval_and_undo(demo):
    root, path, plan = demo
    approved = {
        "schema": "papyrus-decisions/1",
        "plan_sha256": plan["sha256"],
        "accept": ["P001"],
    }
    d = root / "selected.json"
    d.write_text(json.dumps(approved))
    source = root / "labels.tif"
    before = source.read_bytes()
    result = root / "result"
    assert (
        main(
            [
                "apply",
                str(source),
                str(path),
                str(result),
                "--decisions",
                str(d),
                "--scan",
                str(root / "ct.tif"),
            ]
        )
        == 0
    )
    receipt = load_record(result / "receipt.json", "papyrus-receipt/1")
    assert receipt["accepted"] == ["P001"]
    assert receipt["added"] == 63
    assert receipt["steps"][0]["before"] == receipt["before"]
    assert receipt["steps"][0]["after"] == receipt["after"]
    assert len(receipt["steps"][0]["add_zyx"][0]) == 63
    assert receipt["before"]["handles"] == 2 and receipt["after"]["handles"] == 1
    assert receipt["ct_rechecked"]
    assert source.read_bytes() == before
    with pytest.raises(FileExistsError):
        apply_plan(source, path, result, accept=["P001"])
    with pytest.raises(FileExistsError):
        undo(result, source)
    original = root / "restored.tif"
    assert main(["undo", str(result), str(original)]) == 0
    assert np.array_equal(tifffile.imread(original), tifffile.imread(source))
    changed = tifffile.imread(result / "labels.tif")
    changed[0, 0, 0] = 0
    tifffile.imwrite(result / "labels.tif", changed, photometric="minisblack")
    with pytest.raises(ValueError, match="modified"):
        undo(result, root / "restored2.tif")


@pytest.mark.parametrize(
    "accept", [[], ["P001", "P001"], ["P002"], ["P009"], [1], "P001"]
)
def test_no_bypass(demo, accept):
    root, path, _ = demo
    with pytest.raises(ValueError):
        apply_plan(root / "labels.tif", path, root / "bad", accept=accept)
    assert not (root / "bad").exists()


def test_protected_mask(demo):
    root, _, plan = demo
    mask = np.zeros(tuple(plan["grid"]["shape_zyx"]), dtype=np.uint8)
    mask[tuple(plan["findings"][0]["add_zyx"][0][0])] = 255
    write_volume(root / "protected.tif", mask, {})
    folder = root / "protected"
    assert (
        main(
            [
                "plan",
                str(root / "ct.tif"),
                str(root / "labels.tif"),
                str(folder),
                "--protect",
                str(root / "protected.tif"),
            ]
        )
        == 0
    )
    p = load_record(folder / "plan.json", "papyrus-plan/1")
    assert p["findings"][0]["status"] == "hold"
    assert p["findings"][0]["add_zyx"] == []
    assert p["protect_sha256"] == fingerprint(mask)
    with pytest.raises(ValueError, match="not an eligible"):
        apply_plan(
            root / "labels.tif", folder / "plan.json", root / "attempt", accept=["P001"]
        )


def test_mismatches(demo):
    root, path, plan = demo
    source = root / "labels.tif"
    result = root / "wrong"
    approvals = root / "other.json"
    approvals.write_text(
        json.dumps(
            {
                "schema": "papyrus-decisions/1",
                "plan_sha256": "wrong",
                "accept": ["P001"],
            }
        )
    )
    with pytest.raises(ValueError, match="different plan"):
        apply_plan(source, path, result, decisions=approvals)
    approvals.write_text(
        json.dumps(
            {
                "schema": "papyrus-decisions/1",
                "plan_sha256": plan["sha256"],
                "accept": ["P001"],
                "leave": ["P001"],
            }
        )
    )
    with pytest.raises(ValueError, match="conflicting"):
        apply_plan(source, path, result, decisions=approvals)
    with pytest.raises(ValueError, match="CT differs"):
        apply_plan(source, path, result, accept=["P001"], ct_path=source)
    with pytest.raises(ValueError, match="Labels differ"):
        apply_plan(root / "ct.tif", path, result, accept=["P001"])
    plan["findings"][0]["add_zyx"][0][0] = [0, 0, 0]
    path.write_text(json.dumps(plan))
    assert main(["apply", str(source), str(path), str(result), "--accept", "P001"]) == 2
    plan.pop("sha256")
    path.write_text(json.dumps(seal(plan)))
    with pytest.raises(ValueError, match="coordinate"):
        apply_plan(source, path, result, accept=["P001"])
    assert not result.exists()


def test_file_escaping_and_displayed_masks():
    a, b = phantom()
    scan, labels = (Volume(x, (0, 0, 0), x.shape) for x in (a, b))
    name = "</script><script>alert(1)</script>"
    plan, fs = make_plan(scan, labels, name=name)
    html = render(plan, fs, a, b)
    assert name not in html and "!!PAPYRUS_DATA!!" not in html
    payload = json.loads(
        html.split('id="data" type="application/json">')[1].split("</script>")[0]
    )
    assert payload["name"] == name
    assert len(payload["findings"]) == 2
    for item in payload["findings"]:
        view = item["view"]
        mask = np.frombuffer(base64.b64decode(view["mask"]), dtype=np.uint8).reshape(
            view["shape"]
        )
        assert (mask & 8).astype(bool).sum() == item["proposed_voxels"]
        assert np.count_nonzero(mask & 4) + view["clipped"] == item["voxels"]
        assert mask[tuple(view["focus"])] & 4
        assert not np.any(((mask & 8) > 0) & ((mask & 3) > 0))


def test_tiff_crop_roi(tmp_path):
    a, b = phantom()
    scan, labels = tmp_path / "ct.tif", tmp_path / "labels.tif"
    write_volume(scan, a, {})
    write_volume(labels, b, {})
    roi = (3, 5, 7, 60, 71, 63)
    ok = main(
        [
            "plan",
            str(scan),
            str(labels),
            str(tmp_path / "plan"),
            "--roi",
            *map(str, roi),
        ]
    )
    assert ok == 0
    p = tmp_path / "plan" / "plan.json"
    plan = load_record(p, "papyrus-plan/1")
    assert plan["grid"]["origin_zyx"] == [3, 5, 7]
    assert plan["findings"][0]["source_center_zyx"] == [31, 39, 32]
    apply_plan(labels, p, tmp_path / "result", accept=["P001"])
    undo(tmp_path / "result", tmp_path / "crop.tif")
    assert np.array_equal(read_volume(tmp_path / "crop.tif").data, b[3:60, 5:71, 7:63])
    for bad in (
        (0, 0, 0, 3, 4, 500),
        (-1, 0, 0, 3, 4, 5),
        (0, 0, 0, 0, 5, 2),
        (0, 0, 1),
    ):
        with pytest.raises(ValueError):
            read_volume(labels, roi=bad)
    rgb = tmp_path / "rgb.tif"
    tifffile.imwrite(rgb, np.zeros((20, 20, 3), np.uint8), photometric="rgb")
    with pytest.raises(ValueError):
        read_volume(rgb)


def test_zarr_group_array_and_chunk_safety(tmp_path):
    zarr = pytest.importorskip("zarr")
    ct, label = phantom()
    grid = {
        "axes": [{"name": c, "unit": "micrometer"} for c in "zyx"],
        "datasets": [
            {
                "path": "0",
                "coordinateTransformations": [
                    {"type": "scale", "scale": [8, 8, 8]},
                    {"type": "translation", "translation": [100, 200, 300]},
                ],
            }
        ],
    }
    for k, v in (("scan", ct), ("labels", label)):
        root = zarr.open_group(str(tmp_path / k), mode="w")
        root.attrs["multiscales"] = [grid]
        root.create_dataset("0", data=v, chunks=(22, 30, 35), dimension_separator="/")
    scanpath, labelpath = tmp_path / "scan", tmp_path / "labels"
    roi = (4, 3, 2, 60, 71, 63)
    a, b = (read_volume(p, key="0", roi=roi) for p in (scanpath, labelpath))
    check_pair(a, b)
    assert a.translation == (132.0, 224.0, 316.0)
    p = tmp_path / "review"
    assert (
        main(
            [
                "plan",
                str(scanpath),
                str(labelpath),
                str(p),
                "--scan-key",
                "0",
                "--label-key",
                "0",
                "--roi",
                *map(str, roi),
            ]
        )
        == 0
    )
    r = tmp_path / "res"
    receipt = apply_plan(
        labelpath,
        p / "plan.json",
        r,
        key="0",
        ct_path=scanpath,
        ct_key="0",
        accept=["P001"],
        fmt="zarr",
    )
    result = read_volume(r / "labels.zarr")
    assert result.spacing == (8.0, 8.0, 8.0) and result.translation == a.translation
    assert receipt["after_sha256"] == fingerprint(result.data)
    restore = tmp_path / "restored.zarr"
    assert undo(r, restore) == fingerprint(b.data)
    assert np.array_equal(read_volume(restore).data, b.data)
    with pytest.raises(ValueError, match="key"):
        read_volume(labelpath)
    with pytest.raises(ValueError, match="key"):
        read_volume(labelpath, key="../scan")
    (labelpath / "0" / "0" / "0" / "0").unlink()
    with pytest.raises(ValueError, match="Missing Zarr chunk"):
        read_volume(labelpath, key="0", roi=roi)
    # Missing data outside the selected ROI is irrelevant.
    assert read_volume(labelpath, key="0", roi=(32, 0, 0, 40, 8, 8)).data.shape == (
        8,
        8,
        8,
    )


def test_zarr_metadata_rejection(tmp_path):
    zarr = pytest.importorskip("zarr")
    folder = tmp_path / "a.zarr"
    data = np.ones((8, 9, 10), np.uint8)
    write_volume(folder, data, {})
    a = zarr.open_array(str(folder), mode="r+")
    a.attrs["_ARRAY_DIMENSIONS"] = ["x", "y", "z"]
    with pytest.raises(ValueError, match="ZYX"):
        read_volume(folder)
    a.attrs["_ARRAY_DIMENSIONS"] = ["z", "y", "x"]
    a.attrs["spacing_zyx"] = [2, 1, 1]
    with pytest.raises(ValueError, match="anisotropic"):
        read_volume(folder)
    a.attrs["spacing_zyx"] = [1, 1, 1]
    with pytest.raises(ValueError, match="spatial metadata"):
        check_pair(read_volume(folder), Volume(data, (0, 0, 0), data.shape, (2, 2, 2)))
