# Data, prior work and attribution

## Scroll data

The evaluation uses the [Vesuvius Challenge surface-label collection](https://scrollprize.org/data_datasets) under `surfaces/kaggle`. These are registered pairs of volumetric CT and recto surface annotations. The [collection description](https://scrollprize.org/data/datasets/surface-labels-README.md) links to the [dataset terms](https://dl.ash2txt.org/LICENSE.txt). Read the terms before downloading or using the data.

The analysis refers to the dataset’s own identifiers, for example `sample_00226`. We have no verified mapping from these identifiers to individual scrolls or physical locations. Disjoint IDs do not establish independent scrolls. All dimensions, centers, ROI limits and offsets in this project follow array order Z, Y, X.

Data used in the preparation of this article were obtained from the EduceLab-Scrolls dataset.

* Parsons, S., Parker, C. S., Chapman, C., Hayashida, M., & Seales, W. B. (2023). [EduceLab-Scrolls: Verifiable Recovery of Text from Herculaneum Papyri using X-ray CT](https://doi.org/10.48550/arXiv.2304.02084). arXiv.
* Giorgio Angelotti, Stephen Parsons, Sean Johnson, Elian Rafael Dal Prà, Johannes Rudolph, Paul Tafforeau, Alessandro Mirone, Paul Henderson, Hendrik Schilling, Forrest McDonald, David Josey, Youssef Nader, C. Seth Parker, W. Brent Seales. [Vesuvius Challenge - CT Scans of Herculaneum Papyri](https://scrollprize.org/data). Vesuvius Challenge.

## What is shared

* Original code, experimental design, derived measurements, projections of proposed additions and a synthetic example. The code is [MIT licensed](LICENSE).
* The [file manifest](benchmarks/reference/files.csv) records 386 source files, their sizes and SHA-256 checksums. The fetcher requests selected files directly from the [official public bucket](https://huggingface.co/buckets/scrollprize/datasets/tree/surfaces/kaggle). It refuses changed inputs.
* No scan TIFF, source mask, reconstructed text, ink prediction, real-data viewer or corrected label volume is distributed. Local reports embed data excerpts. Keep them and any real-data outputs under the original data terms. The software license grants no rights to the upstream scans or labels.

## Reader decisions and comparisons

Wittmoon identified the real examples, assigned the human verdicts and published the reference audit. These materials are credited to their author under the [included MIT notice](benchmarks/reference/Wittmoon-LICENSE.txt). The source revision is [b1df126f](https://github.com/Wittmoon/vesuvius-label-topology-audit/tree/b1df126f0558a6e03ae3c97073374aa8ed5e38eb).

| Local reference file | Provenance |
|---|---|
| [errata.csv](benchmarks/reference/errata.csv) | [Public reader annotations](https://github.com/Wittmoon/vesuvius-label-topology-audit/blob/b1df126f0558a6e03ae3c97073374aa8ed5e38eb/data/errata.csv), all 33 rows. We use `human_verdict`, not automatic consensus. |
| [cohort.csv](benchmarks/reference/cohort.csv) | From [kaggle_ranked.csv](https://github.com/Wittmoon/vesuvius-label-topology-audit/blob/b1df126f0558a6e03ae3c97073374aa8ed5e38eb/data/kaggle_ranked.csv), take rows with `b1_total_big > 0` and retain `crop`, `b1_total_big` and `b1_interior`. |
| [fill_then_audit_errata.csv](benchmarks/reference/fill_then_audit_errata.csv) | [Published baseline measurements](https://github.com/Wittmoon/vesuvius-label-topology-audit/blob/b1df126f0558a6e03ae3c97073374aa8ed5e38eb/validation/fill_then_audit_errata.csv), checked against independent implementations to the printed precision. |

The related [issue](https://github.com/ScrollPrize/villa/issues/2144), [audit and veto workflow](https://github.com/ScrollPrize/villa/pull/2147), [negative result for automatic decisions](https://github.com/Wittmoon/vesuvius-label-topology-audit/blob/main/validation/errata_cutfill.md) and [villa repair script](https://github.com/ScrollPrize/villa/blob/728f25be9a086c530cfaed82836b3da0036dc1db/vesuvius/src/vesuvius/scripts/fix_holes.py) provide context. The component closing and Euler screen follow the audit’s location convention. The nearest-surface fit, paired direction checks, approval workflow and experiments are implemented here. No public verdicts or IDs are loaded by the repair package.

The project is an individual contribution developed with OpenAI Codex. Codex designed and implemented the method, performed the experiments, created the interface and drafted the documentation at the submitter’s request. The published human readings are Wittmoon’s. No further human or papyrological validation is claimed.
