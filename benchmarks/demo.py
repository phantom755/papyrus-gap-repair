"""Build a tiny synthetic-only offline review distribution, with no real inputs."""

import argparse
import json
import zipfile
from pathlib import Path

from community import compare

from papyrus_repair.example import phantom
from papyrus_repair.viewer import render
from papyrus_repair.volumes import Volume
from papyrus_repair.workflow import make_plan


def build(path):
    scan, labels = (Volume(a, (0, 0, 0), a.shape) for a in phantom())
    record, fs = make_plan(scan, labels, name="Synthetic two-sheet example")
    methods = compare(scan.data, labels.data, fs)
    page = render(record, fs, scan.data, labels.data, methods)
    instructions = """Papyrus Gap Repair 1.0.0
========================

Unzip, then open review.html locally. No server or internet is needed.
Both scan and labels in this demo are synthetic.

P001 is a missing piece of a single sheet. Inspect the gold addition in XY.
Switch to XZ and check how the proposed addition follows the existing layer.

P002 is an artificial connection between sheets. Switch to XZ, select Full
candidate, and compare it with Proposed repair. There is no approval button
for this site. The correct response is to leave the gap open.

To try exporting, approve P001 and click Export decisions. The exported
file only contains the selected IDs and a plan digest. To try an edit,
run the documented demo command with the same package version and use
the generated labels and plan. If the local numerical environment changes
the plan digest, export again from the newly generated review.

Source, license and data notes
https://github.com/phantom755/papyrus-gap-repair
"""
    entries = {
        "review.html": page,
        "plan.json": json.dumps(record, indent=2) + "\n",
        "START.txt": instructions,
        "LICENSE": (Path(__file__).resolve().parents[1] / "LICENSE").read_text(),
    }
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for name, body in entries.items():
            info = zipfile.ZipInfo(name, (2026, 12, 20, 0, 0, 0))
            bundle.writestr(
                info, body.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED
            )
    print(path, path.stat().st_size, "bytes · synthetic only")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    build(p.parse_args().path)
