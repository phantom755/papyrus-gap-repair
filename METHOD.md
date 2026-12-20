# From a tunnel to a reviewable edit

A connected ring of annotation has a tunnel through it. The ring might surround a missing piece of a sheet or span an accidental connection to the next layer. Both explanations can yield exactly the same change in tunnel count when filled. The distinction matters because the latter fill would reinforce a false connection.

Papyrus Gap Repair tests whether the proposed surface follows the CT and how little material is needed to close the passage. It can **add** surface voxels. Separating a false connection still requires a human or a cutting tool.

[Run the demo](README.md#try-it-with-no-data-download) · [Examine real cases](RESULTS.md) · [Reproduce the benchmarks](REPRODUCE.md)

## Review a label crop

1. Choose a registered scan and annotation. Check the orientation, voxel size and origin. Use integer labels 0 for background, 1 for surface, 2 for ignore. Only 0 can change. The topology calculation treats everything other than 1 as background.
2. Create a plan in a new directory. Use `--protect` to preserve known disagreements or defects that need cutting. If any nonzero protection voxel overlaps the **original candidate**, the entire candidate is held. Omit the flag if you have no veto mask.

```sh
papyrus-repair plan ct.tif labels.tif local/plan --protect veto.tif
```

3. Open `local/plan/review.html` locally. Step through **XY**, **XZ** and **YZ**. Inspect adjacent slices, lower the overlay opacity and follow both sides of the apparent sheet past the candidate. Look especially for nearby layers that meet only in the annotation. Choose **Leave unchanged** if the evidence is ambiguous. Inspect the full source separately when the local view is insufficient.
4. **Approve repair** is available only for an eligible proposal. The buttons in the reviewer change the selection in memory. **Export decisions** before closing the page. In a comparison viewer, return to **Proposed repair** to approve. The other methods are visual references.
5. Apply the exported selection. Supply the scan to verify it against the plan. If no proposals are approved, keep the original label file and skip this step.

```sh
papyrus-repair apply labels.tif local/plan/plan.json local/fixed --decisions decisions.json --scan ct.tif
papyrus-repair undo local/fixed local/restored.tif
```

The result directory contains `labels.tif` and `receipt.json`. Keep them together. For local Zarr output, add `--format zarr` to `apply`. An alternate approval path for a reviewed list is `--accept P006 P007` in place of `--decisions decisions.json`. IDs belong to a single plan. Use the exported decisions for a check on the plan identity.

### File and region conventions

* All indices are zero-based in **Z, Y, X** order. Stops are exclusive. A region yields a new standalone crop. Coordinates in `add_zyx` are relative to the crop. Add `grid.origin_zyx` to get indices in the source. `source_center_zyx` is already in source coordinates. Review the output before using it in training.
* Use a scalar, single-series TIFF stack in ZYX order. The reader also accepts the generic stack axes IYX or QYX and interprets the first axis as Z. TIFF is read as a whole, even for a region. Its full size must fit the 512³ voxel limit. TIFF spacing and physical alignment must be checked by the user.
* Use `pip install ".[zarr]"` for local Zarr v2. An array requires no key. A group needs a relative array path. For OME-Zarr use a listed 3D ZYX level with supported scale and translation metadata. Check that both paths describe the same grid. Axes, dimensions and available spatial metadata are checked, including a 5% upper tolerance on spacing anisotropy when known. No registration or resampling is performed.
* Zarr reads are bounded to the requested region, up to 512³ voxels. Missing chunks within it are rejected, including intentionally sparse chunks. There is no direct support for time, channels, remote stores, Zarr v3 or global OME transforms. Memory use includes intermediate masks, component IDs and the review page. Start small.
* A supplied `--hole-mask` replaces automatic localization. Use nonzero voxels for the candidate additions in an aligned binary or integer volume. Each 26-connected blob is assessed as one candidate. The mask should cover the missing patch, not the surrounding foreground. Use `--mask-key` or `--protect-key` for a mask in a group. Every mask must share the source grid.

For example, this selects a 256³ volume from two registered Zarr groups with array path `0`. The plan records the region for later verification.

```sh
papyrus-repair plan ct.zarr labels.zarr local/zplan --scan-key 0 --label-key 0 --roi 128 256 512 384 512 768
papyrus-repair apply labels.zarr local/zplan/plan.json local/zfixed --label-key 0 --decisions decisions.json --scan ct.zarr --scan-key 0 --format zarr
papyrus-repair undo local/zfixed local/recovered.zarr
```

## How a decision is made

### 1. Find a candidate

[Location and topology](src/papyrus_repair/topology.py) follow the [public audit’s](DATA.md#reader-decisions-and-comparisons) component convention. Treat foreground as closed unit cubes with 26-connectivity. Background uses 6-connectivity and a shared exterior. Count components **b₀**, enclosed background cavities **b₂** and Euler characteristic **χ** by counting vertices, edges, faces and cubes. The number of handles is **b₁ = b₀ + b₂ − χ**.

For each foreground component with at least 100 voxels and a handle, perform a cube closing of radius 3 (7 × 7 × 7). Inspect connected additions from largest to smallest, testing the local change in χ and accounting for cavities across the component. Retain locations that remove handles on this temporary copy. Use `--radius` from 1 to 10 to change the search scale. The benchmark uses 3. Some tunnels have no candidate at this scale.

[Screening](src/papyrus_repair/core.py) holds candidates above 8,192 voxels, with a center in the outer six voxels or a point on a crop face. A preliminary edit must lie on background, touch exactly one local foreground component and raise χ. A cavity test follows trimming, since the original candidate can include an enclosed pocket beside a genuine passage.

### 2. Ask whether the CT supports the hypothetical sheet

[Direction and thickness](src/papyrus_repair/evidence.py) are measured in a window extending 20 voxels past the candidate where possible. Estimate one direction from the relevant component with the entire candidate provisionally added, and a separate direction from the unchanged CT. At each scale, calculate the weighted second moment of the smoothed gradients. Its leading eigenvector is the direction of greatest change. The weight is the Gaussian-blurred candidate mask.

| Scale | Smoothing σ | Weight σ |
|---|---:|---:|
| Fine | 1 voxel | 3 voxels |
| Wide | 1.5 voxels | 6 voxels |

* Directional coherence is 1 minus the ratio of the second-largest eigenvalue to the largest. A featureless patch gets zero. Require mean coherence across scales of at least 0.80 for the proposed sheet and 0.55 for CT.
* Compare normals up to sign. Both angles must be at most 22.5°. When relative CT support is below 0.5, both must be at most 15°. Support uses the mean smoothed CT value at candidate points in the range from the 3rd to 97th percentile of samples along the wide sheet normal, ±9 voxels. This is a local contrast measure, with no absolute density calibration.
* Sample the length of the contiguous foreground run along that normal in half-voxel steps. Require the 90th percentile across the candidate to be at most 1.5 times the median of the surrounding rim plus 1.5 voxels. The rim lies three to four voxels away in cube distance.

A disagreement or a missing rim gives **review**, with measured objections. That status cannot be approved through this workflow. Parallel sheets can share a normal, so a direction match alone provides insufficient evidence.

### 3. Fit a thin patch

[Trimming](src/papyrus_repair/refine.py) splits the candidate by face connectivity and keeps pieces open to surviving background that increase χ. For each point, fit a plane to up to 192 nearby voxels of the original component in a window with 12 voxels of padding. Weights are Gaussian with σ = 3.5 voxels. The smallest eigenvector of the weighted coordinate covariance defines the plane normal.

For a uniform slab of half-thickness *h*, normal variance is *h²/3*. Use the regularized estimate `sqrt(max(0.5, 3 * λ_min + 0.05))` and divide perpendicular distance to the plane by that value. Reject poorly supported points, including a nearest-neighbor distance over six voxels or a second eigenvalue below 0.25.

Try normalized distances up to 0.75, 0.875 and 1.0. Take the first subset whose open pieces preserve the core’s Euler gain and pass the edit checks. If a core cannot be supported, hold the site. This is a three-level search with no claim of a globally minimal patch. A **propose** site has one or more eligible pieces.

### 4. Check the selected edits together

Each piece must touch one local foreground component, preserve the background and increase χ. The background test excludes disappearance of a connected void and checks for splits. If the short window is inconclusive, it repeats on the full crop with an exterior border. The short foreground window can conservatively reject a sheet that reconnects far away.

[Application](src/papyrus_repair/workflow.py) checks the label fingerprint, the optional CT fingerprint and the selected IDs. It repeats the edit checks in plan order on the evolving volume. Each approved site must leave b₀ and b₂ unchanged and reduce b₁ by at least its number of pieces across the crop. A conflicting selection fails. A valid receipt records every added point, the committed IDs, before/after counts, hashes and source grid. Output is read back and verified.

Undo restores the voxel values, dtype and shape and checks the original fingerprint. File compression and ancillary source metadata can differ. Digests detect accidental changes. Use only trusted plans, decisions, receipts and data. The review page includes scan excerpts and must remain under the [data terms](DATA.md).

## Python interface

```python
import numpy as np
from papyrus_repair import propose, edit

def apply_reviewed(ct: np.ndarray, labels: np.ndarray, approved: set[str]):
    findings = propose(ct, labels)
    eligible = {f.key for f in findings if f.status == "propose"}
    if not approved <= eligible:
        raise ValueError("Review the current plan and choose eligible IDs.")
    pieces = [part for f in findings if f.key in approved for part in f.edits]
    return edit(labels, pieces)  # new array, topology before, topology after
```

Pass the fitted `f.edits` to `edit`. The larger `f.gap` is the localization region. Use the file workflow for input binding, protection masks, receipts and reversal. Array callers supply their own registration and approval checks.

## Where this can fail

An already joined pair of sheets may be locally parallel and look plausible in CT. The method can also miss true tears with sharp curvature, low contrast, large gaps, unusual thickness or little context near a crop boundary. The same number of components and cavities can coexist with a wrong surface. Always inspect the scan. There is no automatic cut, whole-scroll guarantee, ink inference or trained-model evaluation here.
