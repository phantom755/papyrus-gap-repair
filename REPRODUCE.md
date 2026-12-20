# Reproduce the release

Start with the [synthetic demo](README.md#try-it-with-no-data-download) for a no-download example or [inspect one crop](#inspect-the-scans) for a short real-data check. The [results](RESULTS.md) link each claim to its underlying rows. Read the [data terms](DATA.md) before using any real data. Keep the downloaded files, real-data viewers and corrected volumes private.

## Environment

Use a fresh environment. The published run used 64-bit Python 3.12.10 on Windows, a CPU and 32 GB of system RAM. The [constraints](constraints.txt) pin the direct dependencies for that run. A GPU, cloud account and model weights are unnecessary.

```sh
git clone https://github.com/phantom755/papyrus-gap-repair.git
cd papyrus-gap-repair
python -m venv .venv
```

Activate with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in bash. Run from the repository root.

```sh
python -m pip install -c constraints.txt ".[bench,zarr,test]"
python -m pip check
python -m pytest -q
papyrus-repair --version
```

The tests work offline after installation. They cover the geometric and topological checks, random-volume Euler comparisons against scikit-image, input alignment, explicit approval, accidental changes to plans or sources, reversal, the published tables and synthetic demo. Use version 1.0.0 for this report. If you edit the package, reinstall it before running the benchmark scripts.

## Inspect the scans

```sh
python benchmarks/example.py local/data local/226
```

Open `local/226/review.html`. Use P007 and P006 to reproduce E01 and E02. The third panel can display slice fill, K2 closing, the full candidate, the fitted patch without CT checks and the actual proposal. Only the proposal can be approved. After inspecting the locations, the following explicit selection reproduces the two-site test in [Results](RESULTS.md#cases-to-open-first).

```sh
papyrus-repair apply local/data/labels/sample_00226.tif local/226/plan.json local/two-sites --accept P006 P007 --scan local/data/images/sample_00226.tif --format zarr
papyrus-repair undo local/two-sites local/original.tif
```

Expected result for this example is 169 added voxels, 17 components, 26 → 22 handles and 3 cavities. The receipt is in `local/two-sites/receipt.json`. Undo verifies the original voxel fingerprint. Use the [review workflow](METHOD.md) for other data.

For all 33 reader sites and two controls, build a private comparison page. This fetches 20 reviewed pairs and the two additional control pairs. The gallery has a table of matched cross-sections and a link into each interactive review. The last two examples use artificially altered labels.

```sh
python benchmarks/gallery.py local/data local/gallery --workers 2
```

Open `local/gallery/index.html`. The page and its sibling directories must stay together. This gallery contains real CT and is excluded from the repository.

## Compare with the published numbers

The default run evaluates only the reviewed sites. It verifies the data hashes, the method files described below and the two prior published baseline fractions for each of the 33 sites. It then compares the generated `reviewed.csv` with the release.

```sh
python benchmarks/reproduce.py local/data local/reviewed --compare
```

For the complete run, use the same data cache and a **new** results directory. The following command runs all cohorts, the overlap check and the summary calculations. It compares the 12 CSV and JSON outputs with the published files. CSV values are read as fields and JSON as objects. Rendered images are separate.

```sh
python benchmarks/reproduce.py local/data local/replay --subset all --workers 5 --compare
```

The verified cache occupies 9,020,625,440 bytes. Allow additional room for the environment and outputs. On the test computer the cached five-worker replay took about 5 minutes 13 seconds. Runtime depends on CPU, RAM and storage. Use `--workers 1` for less concurrent memory use. Up to eight crop workers and at most four download workers are supported.

| Selection | Input files | Approximate amount before caching | Output |
|---|---:|---:|---|
| `example.py` | 2 | 64 MB | One real review |
| `--subset reviewed` | 40 | 1.14 GB | All reader sites |
| `--subset real` | 226 | 5.32 GB | All flagged crops, sites and reader results |
| `--subset pilot` | 16 | 451 MB | Development cases |
| `--subset test` | 48 | 1.07 GB | First fixed evaluation |
| `--subset replication` | 48 | 1.02 GB | Small defects |
| `--subset switch` | 48 | 1.16 GB | Sloped joins and oblique holes |
| `--subset all` | 386 | 9.02 GB | Every numerical result |

The example and reviewed sets are subsets of the real cohort. The complete cache has 232 label stacks and 154 scan stacks. A real crop with no interior candidate requires only its labels. The remaining four splits use CT and labels for every ID.

### Offline runs and figures

To fetch and check the full cache in advance, use `python benchmarks/fetch.py local/data --subset all`. Existing files are verified. A changed file fails verification. Inspect it and use a separate cache if needed. To prohibit downloads, add `--offline` to the example, gallery or reproduction command. A missing file will then stop the run.

```sh
python benchmarks/reproduce.py local/data local/second-run --subset all --offline --workers 2 --compare
python benchmarks/figures.py local/data local/second-run local/figures
python benchmarks/demo.py local/synthetic.zip
```

The figures use the tables and the source masks for projections of changes. Rendered fonts and compression can vary by platform. The demo archive uses synthetic inputs only. No real scan or label is packaged with it.

## Audit trail

* The [file manifest](benchmarks/reference/files.csv) gives each relative path, byte count and SHA-256. The [data notes](DATA.md) link to the official dataset and upstream audit.
* The [initial protocol](benchmarks/PROTOCOL.md) and [split](benchmarks/reference/split.json) specify the first two evaluation cohorts. The [follow-up](benchmarks/SWITCH.md) was designed after those results and has a [separate split](benchmarks/reference/switch.json). These are local design records. There was no external preregistration.
* [Initial hashes](benchmarks/frozen.sha256) and [follow-up hashes](benchmarks/switch.sha256) cover the indicated files with LF line endings. The release adds validation of narrow and unsigned external coordinates and a strict length check in `Gap.window`. The [recorded changes](benchmarks/reference/coordinate_fix.json) allow [the verifier](benchmarks/report.py) to check both the release and the original topology file. The scoring thresholds and fits were unchanged. A full release replay matched all twelve original numerical files.
* [Real comparisons](benchmarks/real.py) read the public verdicts after the decisions. The [community comparison](benchmarks/community.py) separately reproduces unpadded K2. [Simulations](benchmarks/stress.py) and [sloped joins](benchmarks/switch.py) use the padded closing defined in the [fixed baselines](benchmarks/baselines.py).
* [Overlap checks](benchmarks/overlap.py) compare exact nonconstant CT neighborhoods. [Reporting](benchmarks/report.py) recomputes totals and crop bootstrap intervals. It checks that each trial ID belongs to its specified split and that per-site gains reconcile with the crop totals.

If a comparison differs, retain the generated directory, check package and dependency versions, and compare the first differing row. Numerical libraries, eigenvector estimates near equal eigenvalues or nearest-neighbor ties can affect borderline cases. Treat such differences as findings to inspect.
