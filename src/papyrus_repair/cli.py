"""Review small holes in a single aligned papyrus CT and surface label crop."""

import argparse
import sys
from pathlib import Path

from . import __version__
from .example import phantom
from .volumes import read_volume, write_volume
from .workflow import apply_plan, make_plan, save_plan, undo


def _plan(scan, labels, folder, name, mask=None, radius=3, protect=None):
    record, findings = make_plan(
        scan, labels, name=name, hole_mask=mask, radius=radius, protect=protect
    )
    save_plan(folder, record, findings, scan, labels)
    proposals = [f.key for f in findings if f.status == "propose"]
    print(
        f"{len(findings)} sites, {len(proposals)} eligible for review. No edits applied."
    )
    if proposals:
        print("Eligible IDs:", ", ".join(proposals))
    print("Review:", folder / "review.html")
    print("Plan:", folder / "plan.json")


def _commands():
    cli = argparse.ArgumentParser(prog="papyrus-repair", description=__doc__)
    cli.add_argument("--version", action="version", version=__version__)
    sub = cli.add_subparsers(dest="command", required=True)
    demo = sub.add_parser(
        "demo", help="Create two synthetic cases and a self-contained reviewer"
    )
    demo.add_argument("new_folder", type=Path)
    plan = sub.add_parser("plan", help="Inspect registered CT and 0/1/2 labels")
    plan.add_argument("scan", type=Path)
    plan.add_argument("labels", type=Path)
    plan.add_argument("new_folder", type=Path)
    plan.add_argument(
        "--scan-key", help="Relative array path inside a local Zarr group"
    )
    plan.add_argument("--label-key")
    plan.add_argument(
        "--roi",
        type=int,
        nargs=6,
        metavar=("Z0", "Y0", "X0", "Z1", "Y1", "X1"),
        help="Exclusive stops in source voxels",
    )
    plan.add_argument("--mask-key")
    plan.add_argument(
        "--protect",
        type=Path,
        help="Veto a whole candidate if it touches this nonzero mask",
    )
    plan.add_argument("--protect-key", help="Array key for --protect")
    source = plan.add_mutually_exclusive_group()
    source.add_argument(
        "--hole-mask",
        type=Path,
        help="Use nonzero voxels of an existing candidate mask",
    )
    source.add_argument(
        "--radius", type=int, default=3, help="Cube radius, 1–10 (default 3)"
    )
    apply = sub.add_parser(
        "apply", help="Write approved edits, a new volume and a reversal receipt"
    )
    apply.add_argument("labels", type=Path)
    apply.add_argument("plan", type=Path)
    apply.add_argument("new_folder", type=Path)
    approval = apply.add_mutually_exclusive_group(required=True)
    approval.add_argument(
        "--decisions", type=Path, help="JSON file exported from the reviewer"
    )
    approval.add_argument(
        "--accept",
        nargs="+",
        metavar="ID",
        help="Explicitly approve these proposal IDs",
    )
    apply.add_argument("--label-key")
    apply.add_argument("--scan", type=Path, help="Also verify the CT fingerprint")
    apply.add_argument("--scan-key")
    apply.add_argument("--format", choices=("tif", "zarr"), default="tif")
    reverse = sub.add_parser(
        "undo", help="Recover the original label crop into a new TIFF or Zarr"
    )
    reverse.add_argument("result_folder", type=Path)
    reverse.add_argument("new_file", type=Path)
    return cli


def main(argv=None):
    cli = _commands()
    args = cli.parse_args(argv)
    try:
        if args.command == "demo":
            d = args.new_folder
            d.mkdir(parents=True, exist_ok=False)
            ct, labels = phantom()
            write_volume(d / "ct.tif", ct, {})
            write_volume(d / "labels.tif", labels, {})
            _plan(
                read_volume(d / "ct.tif"),
                read_volume(d / "labels.tif"),
                d / "review",
                "Synthetic two-sheet example",
            )
        elif args.command == "plan":
            if args.mask_key and not args.hole_mask:
                raise ValueError("--mask-key needs --hole-mask.")
            if args.protect_key and not args.protect:
                raise ValueError("--protect-key needs --protect.")
            if args.new_folder.exists():
                raise FileExistsError("Choose a new plan directory.")
            scan = read_volume(args.scan, key=args.scan_key, roi=args.roi)
            labels = read_volume(args.labels, key=args.label_key, roi=args.roi)
            mask = None
            if args.hole_mask:
                mask = read_volume(args.hole_mask, key=args.mask_key, roi=args.roi)
            protect = (
                read_volume(args.protect, key=args.protect_key, roi=args.roi)
                if args.protect
                else None
            )
            _plan(
                scan,
                labels,
                args.new_folder,
                args.labels.stem,
                mask,
                args.radius,
                protect,
            )
        elif args.command == "apply":
            if args.scan_key and not args.scan:
                raise ValueError("--scan-key needs --scan.")
            result = apply_plan(
                args.labels,
                args.plan,
                args.new_folder,
                decisions=args.decisions,
                accept=args.accept,
                key=args.label_key,
                ct_path=args.scan,
                ct_key=args.scan_key,
                fmt=args.format,
            )
            print("Saved:", args.new_folder / result["file"])
            print(
                result["added"],
                "voxels added.",
                result["before"],
                "->",
                result["after"],
            )
        elif args.command == "undo":
            original = undo(args.result_folder, args.new_file)
            print("Restored:", args.new_file, "verified SHA-256:", original)
    except (ValueError, TypeError, KeyError, IndexError, OSError) as exc:
        print(f"papyrus-repair: {exc}", file=sys.stderr)
        return 2
    return 0
