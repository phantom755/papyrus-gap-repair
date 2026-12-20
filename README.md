# Papyrus Gap Repair

A CPU tool for fixing small holes in **3D papyrus surface labels**. Compare the proposed patch with the original X-ray CT, approve individual changes in a local browser, then write a new TIFF or Zarr crop. Each repair has an undo record.

[Download the synthetic demo](https://github.com/phantom755/papyrus-gap-repair/raw/refs/heads/main/results/demo.zip) · [Try a real crop](#try-a-real-crop) · [Results](RESULTS.md) · [How it works](METHOD.md) · [Reproduce](REPRODUCE.md) · [Data credits](DATA.md)

## Why a hole can be dangerous to fill

A tunnel in a surface annotation can be a missing piece of one sheet. It can also be the space between two sheets that someone accidentally connected. Filling the second kind makes the annotation look smoother while teaching a segmentation model to cross layers. The [Vesuvius team identifies surface topology as an open problem](https://scrollprize.org/2026_open_problems).

This tool compares the local direction of a proposed sheet against the CT at two scales, fits a thin patch to the surrounding label and rejects repairs that would join components or change enclosed cavities. It can use an existing hole mask or find candidates directly. No learned weights or GPU are needed.

![Six real crop locations with projections of additions from slice fill, K2 closing, geometry alone and the CT-guided repair](results/additions.png)

At **E01**, both standard fills add nothing. The proposed 76-voxel patch removes two tunnels. At **E10**, the geometry-only version would add 184 voxels to a gap the reader wanted open. The CT check blocks it. These examples come from [Wittmoon’s public review](https://github.com/Wittmoon/vesuvius-label-topology-audit), which informed development.

## What the experiments show

| Test | Outcome |
|---|---|
| 33 previously reviewed real sites | Reduced the tunnel count at all 11 FILL sites. Added nothing at 19 CUT and 3 uncertain sites. The reader decisions were visible during design. |
| 152 flagged label crops | Simulating all 32 proposals removed 58 of 571 handles with unchanged component and cavity counts. There are 21 proposals without a public verdict and one repeated scan neighborhood. |
| 72 other crop IDs, artificial defects in real labels | Closed 491 of 816 holes. Added nothing to 705 artificial joins. Of 17,050 voxels added at holes, 16,942 matched removed material. This restored 41.8% of the deleted voxels. |

**The tradeoff matters.** Geometry alone closed 676 inserted holes and modified two artificial joins. It also modified five publicly marked CUT sites. The default uses the CT check to prioritize avoiding false connections. Every proposed edit still needs human review.

This work targets annotation quality before surface-model training. No improvement in trained-model performance, unwrapping accuracy or readable ink has been measured. [Full tables, including missed cases and simpler methods](RESULTS.md).

## Try it with no data download

Unzip the [187 KB demo](results/demo.zip) and open `review.html` locally. It contains an invented sheet with a puncture and a second case with two incorrectly joined sheets. Use **XZ** to look across the layers. Switch the third panel to **Full candidate** to see what indiscriminate filling would do. Only the first site is eligible for approval.

To run the complete workflow, clone this repository and run the commands below in a fresh Python environment. Python 3.12 is recommended.

```sh
git clone https://github.com/phantom755/papyrus-gap-repair.git
cd papyrus-gap-repair
python -m pip install ".[bench,zarr]"
papyrus-repair demo local/demo
```

Open `local/demo/review/review.html`. Select **P001** and inspect the three planes. Approve and export the decisions. Save the download as `local/decisions.json`. Use it to write a new label volume and verify reversal.

```sh
papyrus-repair apply local/demo/labels.tif local/demo/review/plan.json local/fixed --decisions local/decisions.json --scan local/demo/ct.tif
papyrus-repair undo local/fixed local/restored.tif
```

The demo adds 63 voxels and reduces two handles to one. The other incorrect connection stays untouched. All output paths must be new.

## Try a real crop

Read the [data terms and attribution](DATA.md) first. From the repository root, fetch and verify a single paired crop, about 64 MB, then build a local comparison.

```sh
python benchmarks/example.py local/data local/226
```

Open `local/226/review.html`. At **P006** and **P007**, compare the original CT, existing annotation and alternative methods. At **P002**, compare **Geometry only** with **Proposed repair**. For a second crop with three CUT sites, use `python benchmarks/example.py local/data local/137 --crop sample_00137`.

To build the whole private gallery, including all 33 reader verdicts and the two artificial joins that fooled geometry alone, run `python benchmarks/gallery.py local/data local/gallery` and open `local/gallery/index.html`. Keep generated real-data pages private.

## Use your own annotation

```sh
papyrus-repair plan scan.tif labels.tif local/review
papyrus-repair apply labels.tif local/review/plan.json local/output --decisions decisions.json --scan scan.tif --format zarr
```

Input must be aligned, near-isotropic, scalar ZYX volumes. Use 0 for background, 1 for surface and 2 for ignored labels. Local Zarr v2 arrays and 3D OME-Zarr groups support bounded reads. A selected region produces a standalone crop with its origin in the receipt. No source store is edited.

See [the workflow guide](METHOD.md) for region selection, the Python API, protection masks, output checks and limitations. The [reproduction guide](REPRODUCE.md) includes the tested dependencies and one command to compare all published results.

## Credits

Built for the Vesuvius Challenge using EduceLab-Scrolls and Vesuvius Challenge data. The public cases and previous audit are Wittmoon’s. The project was developed with OpenAI Codex under the submitter’s direction. [Sources and contribution statement](DATA.md) · [MIT license for the code](LICENSE).
