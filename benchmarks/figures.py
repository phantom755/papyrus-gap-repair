"""Publication figures. Real-data panels visualize derived additions only."""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import tifffile
from community import compare
from matplotlib.patches import FancyBboxPatch
from real import read_rows

from papyrus_repair import propose

INK = "#142f36"
DIM = "#4c6064"
TEAL = "#006d63"
BRICK = "#ab402c"
WARM = "#fbfaf6"
LIGHT = "#e6ebe8"
COLS = ["slice2d", "k2", "geometry", "repair"]
TITLES = ["Slice fill", "K2 closing", "Geometry only", "CT + geometry"]
EXAMPLES = ["E01", "E12", "E30", "E07", "E10", "E18"]


def start(width, height, scale=100):
    fig = plt.figure(figsize=(width / scale, height / scale), facecolor=WARM)
    ax = fig.add_axes((0, 0, 1, 1), xlim=(0, width), ylim=(height, 0))
    ax.axis("off")
    return fig, ax


def text(ax, x, y, s, size=12, c=INK, bold=False, align="left", **kwargs):
    ax.text(
        x,
        y,
        s,
        size=size,
        color=c,
        va="center",
        ha=align,
        weight="bold" if bold else "regular",
        fontfamily="DejaVu Sans",
        **kwargs,
    )


def rect(ax, x, y, w, h, c, rad=0):
    ax.add_patch(
        FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle=f"round,pad=0,rounding_size={rad}",
            facecolor=c,
            lw=0,
            edgecolor="none",
        )
    )


def output(fig, path):
    fig.savefig(
        path, dpi=145, facecolor=WARM, metadata={"Software": "Papyrus Gap Repair"}
    )
    plt.close(fig)


def plot_additions(data, tables, out):
    rows = {r["id"]: r for r in read_rows(tables / "reviewed.csv")}
    fig, ax = start(1300, 975)
    text(
        ax, 40, 35, "PAPYRUS GAP REPAIR     /     REAL CROP COMPARISON", 11, TEAL, True
    )
    text(ax, 40, 83, "Which gaps receive new material?", 25, INK, True)
    text(
        ax,
        40,
        128,
        "Each tile projects only the voxels a method would add. The number counts those voxels in 3D.",
        14,
        DIM,
    )
    col0 = 285
    for j, title in enumerate(TITLES):
        x = col0 + j * 246
        text(ax, x + 112, 181, title, 14, TEAL if j == 3 else INK, True, "center")
    for i, key in enumerate(EXAMPLES):
        row = rows[key]
        prefix = row["crop"]
        scan, labels = [
            tifffile.imread(data / k / (prefix + ".tif"), maxworkers=2)
            for k in ("images", "labels")
        ]
        fs = propose(scan, labels)
        methods = compare(scan, labels, fs)
        f = next(g for g in fs if g.key == row["candidate"])
        if f.edits:
            selected = np.concatenate([e.points for e in f.edits])
        else:
            selected = np.empty((0, 3), int)
        candidate = f.gap.points
        verdict = row["verdict"]
        hue = TEAL if verdict == "FILL" else BRICK
        axis = int(np.argmin(np.ptp(candidate, axis=0)))
        kept = [k for k in range(3) if k != axis]
        projection = "ZYX"[kept[1]] + "ZYX"[kept[0]]
        y = 202 + i * 109
        if i == 3:
            ax.plot((40, 1258), (y - 5, y - 5), color="#9fb4ab", lw=1.2)
        text(ax, 40, y + 23, key + "   ·   " + prefix.split("_")[1], 14, INK, True)
        text(ax, 40, y + 49, "Reader  " + verdict, 12, hue, True)
        text(
            ax,
            40,
            y + 76,
            projection + "   /   " + str(len(candidate)) + " candidate voxels",
            10.5,
            DIM,
        )
        center = (candidate.min(0) + candidate.max(0)) * 0.5
        scale = min(10.0, 77.0 / np.max(np.ptp(candidate[:, kept], axis=0) + 1))
        for j, method in enumerate(COLS):
            pts = (
                selected
                if method == "repair"
                else candidate[methods[method][f.gap.index()]]
            )
            if len(pts) != int(row[method + "_add"]):
                raise ValueError("A figure disagrees with the per-site table.")
            x = col0 + j * 246
            bg = "#e2f2ec" if j == 3 else "#eef0ec"
            rect(ax, x, y + 3, 225, 94, bg, 7)
            if len(pts):
                xy = (pts - center)[:, kept]
                points, thick = np.unique(xy, axis=0, return_counts=True)
                for (r, c), d in zip(points, thick, strict=True):
                    alpha = 0.48 + 0.52 * d / max(thick)
                    rgb = alpha * np.array(matplotlib.colors.to_rgb(hue)) + (
                        1 - alpha
                    ) * np.array(matplotlib.colors.to_rgb(bg))
                    rect(
                        ax,
                        x + 61 + (c - 0.5) * scale,
                        y + 50 + (r - 0.5) * scale,
                        scale + 0.09,
                        scale + 0.09,
                        rgb,
                    )
                color = hue
            else:
                text(ax, x + 61, y + 50, "—", 18, "#74918d", False, "center")
                color = TEAL if verdict == "CUT" else DIM
            text(ax, x + 167, y + 50, "+" + str(len(pts)), 17, color, True, "center")
    text(
        ax,
        40,
        895,
        "Three FILL and three CUT examples from Wittmoon’s 33 public reader calls. Teal marks requested fills, rust marks unwanted additions.",
        11.5,
        INK,
    )
    text(
        ax,
        40,
        924,
        "Each row uses one scale. Darker pixels indicate more depth within a tile. These are projections of edits only.",
        11.5,
        DIM,
    )
    text(
        ax,
        40,
        951,
        "These sites informed design. Use the complete reader table and the separate inserted-defect tests for context.",
        11.5,
        DIM,
    )
    output(fig, out / "additions.png")


def plot_reviewed(tables, out):
    rows = read_rows(tables / "reviewed.csv")
    fig, ax = start(1370, 640)
    text(
        ax,
        44,
        35,
        "PAPYRUS GAP REPAIR     /     ONE READER     /     20 CROPS",
        11,
        TEAL,
        True,
    )
    text(ax, 44, 82, "All 33 reviewed sites", 25, INK, True)
    text(
        ax,
        44,
        124,
        "A filled square means the method adds at least one voxel. A blank square means it leaves that site unchanged.",
        14,
        DIM,
    )
    colors = {"FILL": TEAL, "CUT": BRICK, "UNCLEAR": "#78668f"}
    offset = 240
    for verdict in ("FILL", "CUT", "UNCLEAR"):
        cases = [r for r in rows if r["verdict"] == verdict]
        color = colors[verdict]
        text(ax, offset, 192, verdict + "   " + str(len(cases)), 12, color, True)
        for k, r in enumerate(cases):
            x = offset + k * 32
            text(ax, x + 12, 227, r["id"][1:], 11, DIM, True, "center")
            for j, m in enumerate(COLS):
                n = int(r[m + "_add"])
                y = 265 + j * 63
                rect(ax, x, y - 12, 25, 25, color if n else "#dfe6e3", 4)
                if n:
                    text(ax, x + 12.5, y + 0.4, "+", 14, "white", True, "center")
        offset += len(cases) * 32 + 20
    text(ax, 44, 227, "Site ID   /   E", 11, DIM, True)
    for j, name in enumerate(TITLES):
        text(ax, 44, 265 + j * 63, name, 15, TEAL if j == 3 else INK, True)
    rect(ax, 44, 501, 1282, 2, "#c9d4d1")
    text(
        ax,
        44,
        547,
        "With CT checks, all 11 FILL sites lose at least one handle. The 19 CUT and 3 unclear sites receive no material.",
        15,
        INK,
        True,
    )
    text(
        ax,
        44,
        586,
        "Wittmoon’s calls were visible during development. These are retrospective decisions, with no manual veto supplied to the algorithm.",
        12,
        DIM,
    )
    text(
        ax,
        44,
        612,
        "Filling part of a site can close a tunnel. The number of added voxels says little about whether the underlying surface is correct.",
        12,
        DIM,
    )
    output(fig, out / "reader.png")


def plot_trials(tables, out):
    total = json.loads((tables / "summary.json").read_text())
    fig, ax = start(1490, 965)
    text(
        ax,
        42,
        34,
        "PAPYRUS GAP REPAIR     /     INSERTED DEFECTS     /     72 EVALUATION CROPS",
        11,
        TEAL,
        True,
    )
    text(ax, 42, 82, "Repair coverage and the cost of adding material", 24, INK, True)
    text(
        ax,
        42,
        127,
        "Only labels were altered. The reference for each comparison is the original annotation on the unchanged CT.",
        13,
        DIM,
    )
    for j, title in enumerate(
        ["Holes closed", "False joins edited", "Extra voxels at holes"]
    ):
        x = 400 + j * 359
        text(ax, x, 178, title, 14, INK, True)
        text(
            ax,
            x,
            203,
            ["higher is better", "lower is better", "lower is better"][j],
            11,
            DIM,
        )
    for i, (slug, heading) in enumerate(
        [
            ("test", "Round punctures"),
            ("replication", "Small punctures"),
            ("switch", "Elliptical holes\nSloped joins"),
        ]
    ):
        y = 244 + 213 * i
        text(ax, 42, y + 54, heading, 13, INK, True)
        text(ax, 42, y + 97, "24 crop IDs", 11, DIM)
        group = total[slug]
        pos, neg = group["puncture"], group["bridges"]
        labels = [
            "Slice fill",
            "Padded K2",
            "Whole mask",
            "Geometry only",
            "CT + geometry",
        ]
        keys = ["slice2d", "cross2", "all", "geometry", "repair"]
        maximum = max(pos[k]["extra"] for k in keys)
        for j, k in enumerate(keys):
            v = y + 36 * j
            text(
                ax,
                378,
                v,
                labels[j],
                11.5,
                TEAL if k == "repair" else DIM,
                k == "repair",
                "right",
            )
            for column, (value, n) in enumerate(
                (
                    (pos[k]["closed"], pos["n"]),
                    (neg[k]["edited"], neg["n"]),
                    (pos[k]["extra"], maximum),
                )
            ):
                x = 400 + column * 359
                rect(ax, x, v - 7, 213, 14, LIGHT, 2)
                if value:
                    rect(
                        ax,
                        x,
                        v - 7,
                        213 * value / n,
                        14,
                        [TEAL, BRICK, "#9c6b25"][column],
                        2,
                    )
                label = f"{value} / {n}" if column < 2 else str(value)
                text(ax, x + 228, v, label, 11.5, INK, k == "repair")
        rect(ax, 42, y + 178, 1400, 1, "#ced7d5")
    text(
        ax,
        42,
        882,
        "The CT check missed some inserted holes. It prevented two geometry-only errors in the sloped-join test.",
        14,
        INK,
        True,
    )
    text(
        ax,
        42,
        916,
        "Each case stays in its denominator even when localization fails. Extra voxel bars use the largest count in each test as their scale.",
        11.5,
        DIM,
    )
    text(
        ax,
        42,
        940,
        "A zero count is specific to these artificial errors. It does not establish safety on all real sheets.",
        11.5,
        DIM,
    )
    output(fig, out / "trials.png")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("data", type=Path)
    p.add_argument("results", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    plot_reviewed(args.results, args.output)
    plot_trials(args.results, args.output)
    plot_additions(args.data, args.results, args.output)


if __name__ == "__main__":
    main()
