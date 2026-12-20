# Local evaluation plan · 20 December 2026

The method, data split and scoring code were fixed locally before the two evaluation runs. This is a record of the design, not an externally registered study. File digests in [frozen.sha256](frozen.sha256) use LF line endings. The thresholds and trim were developed using the public annotated cases, the wider flagged set and the pilot. No claim of independence is made for those.

## Fixed settings

Use the shipped defaults. The foreground has 26-connectivity, the background 6-connectivity and a shared exterior. Locate candidate gaps with a per-component radius-3 cube closing. The minimum component size is 100 voxels. Exclude centers within 6 voxels of a face, edits touching a face and blobs larger than 8192. There are two scales. Mean directional coherence must reach 0.80 for the hypothetical sheet and 0.55 for the original CT. Both direction errors must be at most 22.5 degrees, tightened to 15 degrees in low relative intensity. Width at the 90th percentile must be no greater than 1.5 times median rim width plus 1.5 voxels. Try local slab fractions 0.75, 0.875 and 1.0 in that order. Preserve foreground components and background cavities. No fitting on test crops.

## Data and perturbations

Use the exact crop IDs in [split.json](reference/split.json). Draw without replacement from sorted label IDs after excluding the public ranked table, Python random seed 163219. Use the first 8 for development, next 24 for test and last 24 for the small-defect replication. IDs are disjoint. Different IDs may still sample the same scroll or overlap in space.

Keep CT unchanged. In each crop sample up to twelve single punctures and twelve paired bridges in 51³ subvolumes. Require one new handle, no cavity and respectively zero or one fewer component. Reject sites less than 30 voxels from any previous center in the crop. Cap attempts at 600 per type per crop. Report actual counts, including localization misses. A bridge case should be left alone since it already has a spurious join. The tool cannot cut it apart.

| Set | Erasure radius | Contact radius | Offset beyond radius | Contact span |
|---|---:|---:|---:|---:|
| Pilot and test | 2.2–4.0 | 1.05–1.85 | 1.15–2.6 | 3–15 |
| Replication | 1.35–2.35 | 0.80–1.35 | 0.8–1.8 | 2–10 |

## Comparisons and endpoints

Compare slice-wise hole filling in Z, a two-iteration 6-neighbor closing with a merge guard, the entire localized region, the same repair with CT gates disabled and the complete repair. Each receives the same localized candidate mask. The matched baselines are deliberately constrained here. This is not a comparison with entire external annotation pipelines.

* Count punctures with the handle gone, zero cavities and unchanged component count relative to the corrupted input.
* Count bridge cases where **any** further material was added. Leave these unchanged even when simply filling would remove their handle.
* For punctures, sum correctly replaced voxels and all extra voxels against the uncorrupted annotation. Report voxel precision and recall, including missed cases. The original annotation is a reference, not perfect ground truth.
* The unit of replication is the crop. Report per-crop results and descriptive 95% intervals from 10,000 paired crop resamples with replacement, seed 163219. An observed zero has no bootstrap variation and does not guarantee a zero population error rate.

The primary question is whether selective repair can remove punctures with fewer additions to spurious joins and fewer excess voxels than filling the whole candidate region. Also report when geometry alone performs better. Neither test measures downstream reading quality.
