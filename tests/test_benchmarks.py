"""Reconcile the public tables without contacting the data host."""

import hashlib
import json
import zipfile

import pytest

pytest.importorskip("requests")
from community import check_public_fractions
from fetch import fetch, select
from real import REF, read_rows
from report import ROOT, SPLITS, check_frozen, get_stats
from stress import summarize

from papyrus_repair.example import phantom
from papyrus_repair.volumes import Volume
from papyrus_repair.workflow import make_plan

OUT = ROOT / "results"


def test_input_manifest_has_exact_cohorts():
    check_frozen()
    all_records = select("all")
    keys = {x["path"] for x in all_records}
    assert len(keys) == len(all_records) == 386
    assert len({x["sha256"] for x in all_records}) == len(keys)
    assert sum(int(x["bytes"]) for x in all_records) == 9020625440
    assert len(select("example")) == 2
    assert len(select("reviewed")) == 40
    assert len(select("real")) == 226
    used = set()
    for mode in ("real", *SPLITS):
        group = {r["path"] for r in select(mode)}
        assert not group & used
        used.update(group)
    assert used == keys


def test_download_verification_never_overwrites(tmp_path):
    item = {
        "path": "labels/test.tif",
        "bytes": 3,
        "sha256": hashlib.sha256(b"abc").hexdigest(),
    }
    with pytest.raises(FileNotFoundError):
        fetch(tmp_path, item, offline=True)
    path = tmp_path / item["path"]
    path.parent.mkdir()
    path.write_bytes(b"abc")
    fetch(tmp_path, item, offline=True)
    path.write_bytes(b"def")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        fetch(tmp_path, item)
    assert path.read_bytes() == b"def"


def test_reader_table_matches_source_and_cohort():
    reader = read_rows(OUT / "reviewed.csv")
    prior = read_rows(REF / "fill_then_audit_errata.csv")
    check_public_fractions(reader, prior)
    assert len(reader) == 33 and len({r["crop"] for r in reader}) == 20
    stats, table = get_stats(OUT)
    assert stats["b1"] - stats["new_b1"] == 58
    assert stats["crops"] == 152 and stats["proposed"] == 32
    assert stats["b0"] == stats["new_b0"] and stats["b2"] == stats["new_b2"]
    assert stats["candidates"] == 296 and stats["added"] == 1808
    assert [
        (r["verdict"], r["fewer_handles_same_b0_b2"], r["added"])
        for r in table
        if r["method"] == "repair"
    ] == [("FILL", 11, 474), ("CUT", 0, 0), ("UNCLEAR", 0, 0)]
    assert json.loads((OUT / "summary.json").read_text())["real"] == stats
    for r in reader:
        if r["verdict"] != "FILL":
            assert int(r["repair_add"]) == 0
        assert int(r["repair_d0"]) == int(r["repair_d2"]) == 0


def test_all_simulations_in_denominators():
    totals = json.loads((OUT / "summary.json").read_text())
    rows_by_split = [read_rows(OUT / (split + ".csv")) for split in SPLITS]
    for split, rows in zip(SPLITS, rows_by_split, strict=True):
        assert totals[split] == summarize(rows)
        assert len(rows) == len({(r["crop"], r["kind"], r["serial"]) for r in rows})
        assert all(int(r["handles"]) == 1 for r in rows)
        assert all(int(r["repair_closed"]) <= int(r["located"]) for r in rows)
        assert all(int(r["repair_hits"]) <= int(r["corrupted"]) for r in rows)
        assert all(int(r["repair_extra"]) == 0 for r in rows if r["kind"] == "bridges")
    assert list(map(len, rows_by_split)) == [192, 568, 486, 467]
    assert (
        sum(
            int(r["geometry_extra"]) > 0
            for r in rows_by_split[-1]
            if r["kind"] == "bridges"
        )
        == 2
    )
    assert {r["crop"] for r in read_rows(OUT / "overlap.csv")} == {
        "sample_00826",
        "sample_00835",
    }


def test_demo_has_only_synthetic_content():
    a, b = (Volume(x, (0, 0, 0), x.shape) for x in phantom())
    plan, _ = make_plan(a, b, name="Synthetic two-sheet example")
    with zipfile.ZipFile(OUT / "demo.zip") as bundle:
        assert bundle.testzip() is None
        assert sorted(bundle.namelist()) == [
            "LICENSE",
            "START.txt",
            "plan.json",
            "review.html",
        ]
        included = json.loads(bundle.read("plan.json"))
        assert included["ct_sha256"] == plan["ct_sha256"]
        assert included["labels_sha256"] == plan["labels_sha256"]
        assert "sample_" not in bundle.read("review.html").decode()
        assert included["sha256"] in bundle.read("review.html").decode()
