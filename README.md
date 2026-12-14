# HELI-Cas

**H**igh-dimensional **E**nsemble **L**earning for **I**dentification of **Cas** proteins.

HELI-Cas predicts from its sequence whether a protein is a CRISPR-associated (Cas) protein. It computes sequence-composition,
evolutionary-profile, predicted-structure, disorder, physicochemical, HMM-domain and phmmer-similarity features
(75,208 in total), selects 36–55 of them in each cross-validation fold with a dual ANOVA–mRMR–Boruta pipeline, and classifies
with five CatBoost models. A protein is called Cas when at least three of the five models vote Cas.

- Web server: https://heli-cas.abrl.in/ (no installation needed)
- Datasets and the predictions of every compared method: Zenodo, https://doi.org/10.5281/zenodo.25186339 (see [`data/README.md`](data/README.md))

## Performance

Matthews correlation coefficient (MCC) and ROC-AUC on the same sequences for every method:

| Benchmark | N | CRISPRCasStack | CasPro-ESM2 (released, D1-trained) | CasPro-ESM2 (retrained on Dataset 2) | HELI-Cas |
|---|---|---|---|---|---|
| Cas118 subset of D1 | 60 | 0.702 / 0.842 | 0.874 / 0.958 | – | **1.000 / 1.000** |
| D1 | 206 | 0.874 / 0.937 | **0.953** / 0.988 | – | **0.953 / 1.000** |
| D2 | 126 | 0.698 / 0.850 | 0.620 / 0.974 | 0.909 / 0.971 | **0.953 / 0.998** |

- 146 of the 206 D1 sequences are in the training set of both other methods, so their D1 values are not independent.
- The differences between HELI-Cas and the D1-trained CasPro-ESM2 on D1 and the Cas118 subset, and between HELI-Cas and the
  retrained CasPro-ESM2 on D2, are not statistically significant for correct and incorrect calls (McNemar test). The
  difference to the D1-trained CasPro-ESM2 on D2 is (*p* < 0.001).
- On the benchmark proteins that neither model was trained on (60 from D1 and 81 from D2, 140 different proteins), HELI-Cas made no
  error and the released CasPro-ESM2 31 (McNemar *p* < 0.001; `evaluation/compare_unseen.py`).
- Five-fold cross-validation on the 330 training proteins: MCC 0.897 ± 0.051 (CasPro-ESM2 on the same folds: 0.839 ± 0.059).

`python evaluation/compare_methods.py` recomputes the table, with confidence intervals and paired tests, from the released
prediction files.

## Contents

| Folder | Contents |
|---|---|
| [`app/`](app) | Prediction from a FASTA file (`predict_from_fasta.py`) and the feature extraction (`cas_feature_extract.py`) |
| [`model/`](model) | The five fold models, their feature names and settings |
| [`containers/`](containers/README.md) | Third-party tools and databases: what is needed, which versions, where to get them |
| [`data/`](data/README.md) | Place for the Zenodo data package |
| [`training/`](training/README.md) | Training, model selection, ablation, SHAP and error analysis, with their results |
| [`evaluation/`](evaluation/README.md) | Benchmarks, comparison with other methods, CasPro-ESM2 on the same folds |
| [`examples/`](examples/README.md) | Two FASTA files with the expected predictions |
| [`web/`](web/README.md), [`bridge/`](bridge/README.md) | The web server, its job queue and the worker on the compute machine |

## Installation

Linux, about 16 CPU threads recommended; no GPU.

```bash
git clone https://github.com/asifalivk007/helicas
cd helicas
conda env create -f environment.yml
conda activate helicas
```

Then install the third-party tools and databases as described in [`containers/README.md`](containers/README.md): the two
Apptainer images, UniRef50 as a BLAST database, Pfam-A, the PGAP HMMs, SPINE-X and flDPnn. They are not part of this
repository because of their size and their own licenses.

## Prediction

```bash
python app/predict_from_fasta.py examples/example_1.fasta --output results.tsv --threads 8
```

| Column of `results.tsv` | Meaning |
|---|---|
| `sequence_id` | FASTA identifier |
| `prediction`, `label` | 1 = Cas, 0 = non-Cas |
| `probability` | mean Cas probability of the five fold models |
| `fold_votes` | number of fold models that vote Cas; three or more give the call Cas |

Each fold model has its own decision threshold, so the call follows `fold_votes`, not `probability`. Sequences must have at least 85
residues. A protein of about 100 residues takes two to three minutes; long proteins take longer, mostly for PSI-BLAST.

Use the databases and versions listed in `containers/README.md`: the model was trained with them, and another UniRef50 release
or tool version changes the features.

## Citation

Vadakkethil A.A., Hosamani A.M., Angadi U.B., Jaiswal S., Iquebal M.A., Molla K.A. *HELI-Cas: a multi-source feature ensemble
learning framework for accurate identification of CRISPR-associated (Cas) proteins.* Manuscript submitted. The reference will
be updated on publication; see also [`CITATION.cff`](CITATION.cff).

## License

The code and the trained models are released under the [MIT License](LICENSE). Third-party tools and databases keep their own
licenses; some of them, including SPINE-X, limit redistribution or commercial use (see `containers/README.md`).

Predictions are computational and do not replace experimental validation.
