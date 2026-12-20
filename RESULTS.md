# What changed, and what still needs review

The useful question for an annotator is whether a particular hole can be closed **without reinforcing a connection to the next layer**. The real examples and the artificial defects answer different parts of that question. Real cases tell us what a reader considered appropriate. Artificial defects supply known missing voxels and known false connections.

[Run the comparison](REPRODUCE.md) · [Inspect the method](METHOD.md) · [Browse the tables](results/) · [Original review and data](DATA.md)

## Real CT and published reader judgements

We used all **33 sites in 20 crops** from [Wittmoon’s errata](benchmarks/reference/errata.csv). The reader identified 11 possible fills, 19 cases needing a cut and 3 unclear cases. The decisions were visible during development. This is a retrospective comparison against **one reader**. It cannot establish accuracy on unseen real defects. The package uses no reader labels, IDs or per-crop thresholds at runtime.

![For every public case, the figure compares the volume added by each method and topology changes](results/reader.png)

Each method is restricted to the same candidate regions. Each site is evaluated separately on the original annotation. A successful FILL in the table means fewer handles across the crop with unchanged component and cavity counts. A CUT or UNCLEAR modification means any addition, even one voxel. Leaving a CUT site unchanged avoids making the suspected join worse. It does not perform the needed separation.

| Method | FILL with any addition / 11 | FILL with fewer handles and stable counts / 11 | FILL over half the candidate / 11 | CUT changed / 19 | UNCLEAR changed / 3 |
|---|---:|---:|---:|---:|---:|
| Fill holes on XY slices | 9 | 8 | 5 | 17 | 2 |
| K2 closing | 9 | 8 | 6 | 15 | 2 |
| Padded K2 | 9 | 8 | 6 | 15 | 2 |
| Entire candidate | 11 | 10 | 11 | 19 | 3 |
| Fitted patch without CT checks | 11 | 11 | 4 | 5 | 1 |
| **Fitted patch with CT checks** | **11** | **11** | **4** | **0** | **0** |

The fitted patches used **474 of 1,042** candidate voxels at FILL sites and removed **30 handles** in total. Only four exceeded half their original region. Filling a majority of a region and closing a tunnel are different endpoints. At CUT sites, slice fill added 3,638 voxels, K2 added 1,994 and the method without CT checks added 664. With CT checks the total was zero.

The prior audit already supports protecting known CUT sites with a manual veto. That is useful when a review exists. Here the CT checks operate before approval with no supplied veto. The comparison is with individual fill operations, not a human annotator following the full audit workflow.

### Cases to open first

![Projected additions for six identified locations. Columns show the same region under several repair policies](results/additions.png)

The pictures show projections of added voxels, which can conceal depth. Use the [private gallery command](REPRODUCE.md#inspect-the-scans) to check CT and actual slices.

| Reader case and local ID | What to inspect |
|---|---|
| E01 · `sample_00226` P007 | At ZYX (183, 97, 26), slice fill and K2 add zero. The fitted patch adds 76 of 164 voxels and removes two handles. |
| E02 · `sample_00226` P006 | The nearby patch adds 93 of 137 voxels and removes two more handles. Applying both edits together changes the crop from 26 to 22 handles with 17 components and 3 cavities throughout. |
| E10 · `sample_00137` P002 | Slice fill adds 188 voxels. K2 leaves it alone. The fitted patch without CT would add 184. The fine and wide directions disagree with CT by 57.4° and 35.6°, respectively. The default withholds it. |
| E25 · `sample_00768` P001 | A sensitive CUT result. Relative support is 0.027. The wider angle of 16.85° exceeds the low-support limit of 15° but passes the ordinary 22.5° limit. The version without CT adds 20 voxels. |
| E30 · `sample_00821` P007 | Both standard fills add all 24 voxels and erase one cavity. The fitted patch adds 19, preserves that cavity and still removes four handles. |

[One row per site and method outcomes](results/reviewed.csv) · [Summary by verdict](results/reader_summary.csv) · [Directions, widths and reasons](results/sites.csv)

### How the comparisons are defined

* `slice2d` fills enclosed background in each XY slice. `k2` uses two iterations of 6-neighbor morphological closing in each component’s unpadded bounding box, with a merge check. Both independently reproduce the [public fractions](benchmarks/reference/fill_then_audit_errata.csv) to the reported three decimal places at all 33 sites.
* `cross2` pads that box by two voxels to reduce boundary effects. Its addition count differs from unpadded K2 at seven of 33 real sites. This was the fixed closing baseline for the simulated defects. The unpadded community comparison was added separately.
* `all` fills the entire localized mask. `geometry` runs the same sheet coherence, width, fitting and topology checks as `repair` with CT direction and relative-support restrictions disabled. The CT measurements are still computed in that comparison.
* In `reviewed.csv`, `_add` counts voxels and `_gain` is the reduction in handles. `_d0` and `_d2` are signed changes in components and cavities, after minus before.

## Wider real cohort

We selected all 152 crops with a positive large-component handle count in the published 353-row ranking. This enriches the set for topological defects. Counts below cover the entire foreground, including small components. This sample cannot estimate the frequency of defects in all 892 crops.

| Stage | Sites | Handles |
|---|---:|---:|
| Input foreground across 152 crops | — | 571 |
| Localized by the radius-3 search | 296 | 494 |
| With centers at least six voxels from every face | 109 | 237 |
| Proposed for review, simulated together per crop | 32 | 58 removed |

The locator missed 77 handles. Of the 296 located regions, 189 were held, 75 were flagged for inspection and 32 were eligible for approval. The latter comprised 38 pieces in 25 crops. Simulating every proposal added 1,808 voxels and took the aggregate from **571 to 513 handles**. Each crop retained its own component and cavity counts, totaling 1,303 and 125 respectively. No source data was edited. Only 74 crops needed CT because the rest had no interior candidate.

There were **21 proposals without a public verdict**. Their physical correctness is unknown. The table counts crops as supplied. A check of 1,822 nonconstant 13³ CT neighborhoods across real, pilot and evaluation centers found [one exact repeated pair](results/overlap.csv). P001 in `sample_00826` and `sample_00835` produced the same 42-voxel, one-handle outcome. Distinct IDs may overlap elsewhere too. The check cannot rule out shifted, partial or wider overlap.

[All 152 crops](results/crops.csv) · [All 296 sites](results/sites.csv) · [Aggregate counts](results/summary.json)

## Controlled errors on other real scans

We changed labels while keeping the CT untouched. A puncture removes known foreground from one sheet. A false join adds a connection between sheets with a tunnel through it. For each 51³ test window, the corruption must create exactly one handle and zero cavities. The original annotation is the reference for missing voxels and may contain its own errors. See the [initial protocol](benchmarks/PROTOCOL.md) and [follow-up protocol](benchmarks/SWITCH.md).

The initial test and small-defect replication used 24 different IDs each. Neither the CT nor the geometry-only method changed any of their two-tube joins. This motivated a **post hoc** test on 24 further IDs with smoother, sloped artificial sheets. The method and thresholds stayed fixed. An eight-crop [development pilot](results/pilot.csv) is excluded from these totals.

![Closure, additions at false joins and reconstruction on each of three controlled defect sets](results/trials.png)

| CT-guided results | Holes closed | Crop bootstrap 95% range for closure | False joins changed | Voxel precision | Deleted voxels restored |
|---|---:|---:|---:|---:|---:|
| [Test](results/test.csv) | 153/288 | 44.4–62.2% | 0/280 | 99.21% | 35.9% |
| [Small-defect replication](results/replication.csv) | 193/288 | 59.0–74.0% | 0/198 | 99.53% | 53.2% |
| [Sloped connections and oblique holes](results/switch.csv) | 145/240 | 52.5–68.8% | 0/227 | 99.47% | 45.5% |
| **Descriptive total** | **491/816** | — | **0/705** | **99.37%** | **41.8%** |

A hole counts as closed when the handle is gone, the component count is unchanged from the corrupted input and there are zero cavities. A false join counts as changed if any material was added. Of 816 punctures, the locator found 697. Of 705 false joins, it found 567. All sampled cases, including misses, remain in the denominators.

| Method | Holes closed / 816 | False joins changed / 705 | Correct voxels at holes | Extra voxels at holes | Extra voxels at joins |
|---|---:|---:|---:|---:|---:|
| Slice fill | 0 | 115 | 85 | 0 | 2,587 |
| Padded K2 | 258 | 567 | 6,948 | 16 | 46,171 |
| Entire candidate | 697 | 567 | 25,815 | 3,217 | 2,852,907 |
| Fitted patch without CT checks | 676 | 2 | 23,497 | 146 | 76 |
| **Fitted patch with CT checks** | **491** | **0** | **16,942** | **108** | **0** |

**The cost of the CT checks was 185 fewer closures than geometry alone.** In the sloped-connection test, the two changes they prevented were 28 and 48 voxels. The earlier tests provide no evidence of a benefit against their simpler joins. The geometry-only option is a strong comparison. The case for a conservative default rests on the cost of reinforcing a false join and the real CUT examples.

Precision at holes is 16,942 correctly replaced voxels divided by 17,050 added. Recall is 16,942 divided by 40,534 deleted. A high precision on the voxels the tool chooses to add can coexist with substantial missing material. The target is a small edit that closes a tunnel. A full reconstruction of the missing annotation would require more work.

[Per-crop results](results/per_crop.csv) · [Descriptive intervals, 10,000 crop resamples](results/intervals.csv) · [Case generator and scoring](benchmarks/stress.py)

## Limits and next test

A zero count of additions to simulated joins gives no guarantee on a new sheet. Resampling the same zero outcomes produces a degenerate interval. Multiple sites per crop, overlapping data, artificial corruption shapes and a known single reader limit generalization. The next informative check would be a blinded second reading of the unreviewed proposals together with withheld sites, before using accepted edits in a controlled training comparison. These experiments measure annotation edits and topology. They do not measure faster reading, improved segmentation after training or new ink recovery.
