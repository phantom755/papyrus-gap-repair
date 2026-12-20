"""Build a private, offline gallery of all 33 public reader sites and two controls."""

import argparse
import html
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from community import compare
from fetch import download, fetch, select
from PIL import Image
from real import REF, read_rows
from switch import generate

from papyrus_repair.viewer import render
from papyrus_repair.volumes import Volume, read_volume
from papyrus_repair.workflow import make_plan, store_json

HEAD = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:">
<title>Review atlas · Papyrus Gap Repair</title>
<style>
*{box-sizing:border-box}
body{font:16px/1.5 system-ui,sans-serif;color:#142e31;background:#f6f5f1;margin:0}
header{background:#142e31;color:#edf9f7}header>div,main,footer{max-width:1350px;margin:auto;padding:24px}
h1{font-size:clamp(26px,4vw,45px);margin:6px 0 10px;letter-spacing:-1.5px;line-height:1.15}
p{max-width:92ch;margin:6px 0 15px}header p{color:#c8dcd9}nav{display:flex;flex-wrap:wrap;gap:10px;margin:18px 0 8px}
nav a{border:1px solid #668988;border-radius:7px;padding:6px 13px;color:white;text-decoration:none;font-weight:600}
a{color:#065e55}a:hover{background:#d9f8ed;color:#074e49}
.k{color:#9ad3c5;font-size:12px;font-weight:700;letter-spacing:1.8px}
h2{margin:28px 0 8px;font-size:23px}h2:first-child{margin-top:0}
section{background:white;border:1px solid #d9dfdb;border-radius:14px;overflow-x:auto;margin-bottom:30px}
table{width:100%;min-width:846px;table-layout:fixed;text-align:left;border-collapse:collapse;border-spacing:0}
th,td{padding:10px 7px;border-bottom:1px solid #d9dfdb;font-size:14px;vertical-align:middle}
th{background:#e6eeeb;font-weight:600;line-height:1.25}
td:first-child,th:first-child{padding-left:16px}
th:nth-child(n+2),td:nth-child(n+2){text-align:center}
th:first-child{width:18%}
td:first-child{overflow-wrap:anywhere}
td img{width:min(100%,164px);height:auto;aspect-ratio:1;display:block;margin:auto;border-radius:5px;image-rendering:pixelated;background:#0d1a1c}
.preview{display:block;color:#334f52;text-decoration:none}
.preview span{display:block;font-size:13px;font-variant-numeric:tabular-nums;padding:2px 0}
td:last-child{background:#f0f7f2}small{display:block;color:#516667;font-size:12px}
tr:last-child td{border:none}strong{font-size:16px}
footer{border-top:1px solid #ccd6d2;font-size:13px;color:#526467}
</style>
<header><div><div class="k">PAPYRUS GAP REPAIR &nbsp; / &nbsp; LOCAL REVIEW</div>
<h1>Should this hole be closed?</h1>
<p>Each row shows one slice through the same location. Blue marks the existing surface, gold shows a possible addition, and violet marks ignored voxels. Counts refer to the entire three-dimensional site. Click any tile to inspect all three planes and the surrounding slices.</p>
<nav><a href="#fill">11 reader fills</a><a href="#cut">19 real gaps</a><a href="#unclear">3 uncertain</a><a href="#switch">2 synthetic controls</a></nav>
<p>Keep this gallery private. It contains excerpts of Vesuvius Challenge and EduceLab-Scrolls data.</p>
</div></header>
<main>
"""
FOOT = """</main><footer>
<p>The 33 public verdicts are from Wittmoon’s <a href="https://github.com/Wittmoon/vesuvius-label-topology-audit">surface-label audit</a>. They were visible during development. The last two rows are simulated failures of the geometry-only variant. The source CT is unchanged. No new personal or expert verdict is claimed.</p>
<p>Local display windows are independently scaled per row. These are label experiments with no inference of ancient text. Data used in the preparation of this article were obtained from the EduceLab-Scrolls dataset. See <a href="https://doi.org/10.48550/arXiv.2304.02084">Parsons et al. (2023)</a> and the <a href="https://dl.ash2txt.org/LICENSE.txt">data terms</a>.</p>
</footer></html>"""
TABLE = """<section><table><thead><tr><th>Site · crop · plane</th><th>CT</th><th>Input</th><th>Slice fill</th><th>K2 closing</th><th>Geometry only</th><th>CT + geometry</th></tr></thead><tbody>"""


def panels(scan, labels, f, methods, out, ident):
    pts = f.gap.points
    edit = (
        np.concatenate([e.points for e in f.edits])
        if f.edits
        else np.empty((0, 3), int)
    )
    ix = f.gap.index()
    choices = [
        pts[m[ix]] for m in (methods["slice2d"], methods["k2"], methods["geometry"])
    ]
    choices.append(edit)
    # Prefer the proposed patch, then the geometry-only disagreement.
    points = next(
        (v for v in [edit, choices[2], choices[0], choices[1], pts] if len(v))
    )
    anchor = points[np.argmin(np.sum((points - points.mean(axis=0)) ** 2, axis=1))]
    # Choose a contiguous source slice through a real edit voxel. For large
    # gaps only a central view is shown. All six tiles use one CT window.
    axis = max(
        range(3), key=lambda i: sum(int(np.sum(p[:, i] == anchor[i])) for p in choices)
    )
    low = np.maximum(0, np.minimum(np.array(scan.shape) - 43, anchor - 21))
    low[axis] = anchor[axis]
    width = np.full(3, 43)
    width[axis] = 1
    sl = tuple(slice(x, x + n) for x, n in zip(low, width, strict=True))
    a = scan[sl].squeeze(axis).astype(float)
    b = labels[sl].squeeze(axis)
    limits = np.percentile(a, (0.5, 99.7))
    normalized = np.clip((a - limits[0]) / max(1, limits[1] - limits[0]), 0, 1)
    base = np.repeat(normalized[:, :, None] * 255, 3, axis=2)
    markings = base.copy()
    for level, hue in ((1, [59, 195, 244]), (2, [203, 155, 245])):
        markings[b == level] = base[b == level] * 0.35 + np.array(hue) * 0.65
    filenames = []
    for j, patch in enumerate([None, None, *choices]):
        rgb = base.copy() if j == 0 else markings.copy()
        if patch is not None:
            inside = patch[np.all((patch >= low) & (patch < low + width), axis=1)] - low
            coords = np.delete(inside, axis, axis=1)
            rgb[tuple(coords.T)] = [255, 192, 62]
        filename = ident + "-" + str(j) + ".png"
        Image.fromarray(rgb.astype(np.uint8)).save(out / filename)
        filenames.append(filename)
    return (
        filenames,
        [len(p) for p in choices],
        "ZYX"[axis] + " = " + str(int(anchor[axis])),
    )


def one(item):
    data, folder, crop, control = item
    scan, labels = (
        read_volume(data / k / (crop + ".tif")) for k in ("images", "labels")
    )
    if control is None:
        refs = [r for r in read_rows(REF / "errata.csv") if r["crop"] == crop]
        name = crop
    else:
        serial = control["serial"]
        trial, _c = next(
            (t, c)
            for t, c in generate(crop, scan.data, labels.data)
            if t.kind == "bridges" and t.serial == int(serial)
        )
        scan, labels = (
            Volume(x, (0, 0, 0), x.shape) for x in (trial.scan, trial.corrupt)
        )
        name = crop + "-switch-" + serial
        refs = [
            {
                "id": "S" + crop[-3:],
                "human_verdict": "SWITCH",
                "center_zyx": control["center_zyx"],
            }
        ]
    plan, findings = make_plan(scan, labels, name=name)
    methods = compare(scan.data, labels.data, findings)
    page = render(plan, findings, scan.data, labels.data, methods)
    out = folder / name
    out.mkdir()
    store_json(out / "plan.json", plan)
    # Navigate to a specific site in the offline viewer, using IDs only.
    hook = """<script>
function jump(){const f=items.find(x=>x.id===location.hash.slice(1));if(f)choose(f)}
jump();addEventListener("hashchange",jump);
</script>"""
    (out / "review.html").write_text(
        page.replace("</body>", hook + "</body>"), encoding="utf-8"
    )
    rows = []
    for ref in refs:
        if control is None:
            f = next(
                f
                for f in findings
                if f.gap.center.tolist() == json.loads(ref["center_zyx"])
                and len(f.gap.points) == int(ref["hole_voxels"])
            )
        else:
            f = next(f for f in findings if methods["geometry"][f.gap.index()].any())
        ident = ref["id"]
        images, counts, plane = panels(scan.data, labels.data, f, methods, out, ident)
        href = f"{name}/review.html#{f.key}"
        link = f'<a href="{href}" target="_blank" rel="noopener">'
        note = f.key + " · " + plane
        if control is not None:
            note += " · synthetic"
        tag = f"<tr><td>{link}<strong>{ident} &nbsp; ↗</strong></a><small>{crop}</small><small>{note}</small>"
        tag += f"<small>ZYX {' '.join(map(str, f.gap.center))}</small></td>"
        desc = [
            "CT",
            "Input",
            "Slice fill",
            "K2 closing",
            "Geometry only",
            "CT plus geometry",
        ]
        for j, file in enumerate(images):
            n = "CT" if j == 0 else "Input" if j == 1 else f"+{counts[j - 2]:,}"
            tag += f'<td><a class="preview" href="{href}" target="_blank" rel="noopener"><img loading="lazy" src="{name}/{file}" alt="{ident} {desc[j]}"><span>{n}</span></a></td>'
        rows.append((ident, ref["human_verdict"], tag + "</tr>"))
    print(name, len(rows), "examples", flush=True)
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("data", type=Path)
    p.add_argument("new_folder", type=Path)
    p.add_argument("--workers", default=2, type=int)
    p.add_argument("--offline", action="store_true")
    args = p.parse_args()
    out = args.new_folder
    if out.exists():
        p.error("Choose a new gallery folder.")
    download(args.data, "reviewed", args.workers, args.offline)
    names = sorted({r["crop"] for r in read_rows(REF / "errata.csv")})
    controls = [
        r
        for r in read_rows(REF.parent.parent / "results/switch.csv")
        if r["kind"] == "bridges" and int(r["geometry_extra"]) > 0
    ]
    for item in select("switch"):
        if Path(item["path"]).stem in {r["crop"] for r in controls}:
            fetch(args.data, item, args.offline)
    jobs = [(args.data, out, name, None) for name in names]
    jobs.extend((args.data, out, r["crop"], r) for r in controls)
    out.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(args.workers) as pool:
        rows = sorted(r for result in pool.map(one, jobs) for r in result)
    parts = [HEAD]
    for key, title, description in [
        (
            "FILL",
            "FILL · Missing labels",
            "The reader considered these gaps repairable. A partial addition can close an entire tunnel. Compare the first two sites with both standard fills.",
        ),
        (
            "CUT",
            "CUT · Keep these gaps open",
            "The reader suspected a false connection between sheets. The repair tool leaves these locations unchanged. It cannot remove an existing connection.",
        ),
        (
            "UNCLEAR",
            "Unclear · Defer to a reviewer",
            "The reader could not decide from the scan. No additional label material was proposed here.",
        ),
        (
            "SWITCH",
            "Controls · Two geometry-only errors",
            "These are both cases where the geometry-only variant added material to the simulated sloped connection. The CT check blocked them. Coordinates refer to each small test window. These two corrupted crops are for testing only.",
        ),
    ]:
        parts.append(
            f'<h2 id="{key.lower()}">{html.escape(title)}</h2><p>{html.escape(description)}</p>'
        )
        parts.append(TABLE)
        parts.extend(row for _, verdict, row in rows if verdict == key)
        parts.append("</tbody></table></section>")
    (out / "index.html").write_text("".join([*parts, FOOT]), encoding="utf-8")
    print("Open", out / "index.html")


if __name__ == "__main__":
    main()
