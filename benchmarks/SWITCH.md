# Additional stress test · 20 December 2026

The first tests gave no extra material on two-tube bridges even without CT. That means those artificial joins alone do not establish a benefit of CT. This follow-up is a new simulated error model designed after seeing those results. It uses the unchanged algorithm and unchanged scoring. It is separate from the earlier evaluation.

Draw 24 new IDs from the sorted 483 remaining crops outside both the 353-row ranked table and the 56-crop split. Use Python random seed 791823. See [switch.json](reference/switch.json). Check generation on crops 226 and 35, outside this new set, for the ability to produce both kinds of cases. Do not select defect sites on scan intensity, candidate search, scores or verdicts.

* Positives use an oblique elliptical puncture in a real label. The tangent plane comes from local label covariance. Radii are 2.5–4.75 and 1.15–2.3 voxels.
* Negatives join two original label components by a sloped artificial sheet 2–3.6 voxels thick. The connector crosses the direction to the neighboring component at 10–50 degrees. Require that the connector itself joins exactly two components and adds no handles or cavities. Omit an ellipse entirely on original background in that connector to produce a real tunnel in a false bridge.
* Generate up to ten cases of each type per crop, with a cap of 700 attempts each. Require initial zero handles and zero cavities, then one handle and zero cavities. Separate actual case centers by at least 30 voxels. Original CT is unchanged.
* In switch.csv, puncture and bridges identify these two generators for compatibility with the first report. The analysis window is 51³ centered on window_center_zyx. The defect origin center_zyx can differ. Count all attempted repairs on false connections as errors. Include all sampled trials, even when the locator misses.

Report closure, excess material, recall, precision and any addition to a false connection as in [the original protocol](PROTOCOL.md). A human-reviewed result on new real tears would be stronger evidence. The simulated connectors do not capture all the ways a label can switch sheets.
