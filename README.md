# HELI-Cas

**H**igh-dimensional **E**nsemble **L**earning for **I**dentification of **Cas** proteins.

HELI-Cas predicts from its sequence whether a protein is a CRISPR-associated (Cas) protein. It computes sequence-composition,
evolutionary-profile, predicted-structure, disorder, physicochemical, HMM-domain and phmmer-similarity features
(75,208 in total), selects 36–55 of them in each cross-validation fold with a dual ANOVA–mRMR–Boruta pipeline, and classifies
with five CatBoost models. A protein is called Cas when at least three of the five models vote Cas.

- Web server: https://heli-cas.abrl.in/ (no installation needed)
- Datasets and the predictions of every compared method: Zenodo, https://doi.org/10.5281/zenodo.25186339, public upon publication of the article
  (see [`data/README.md`](data/README.md))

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
learning framework for accurate identification of CRISPR-associated (Cas) proteins.* Manuscript in preparation. The reference will
be updated on publication; see also [`CITATION.cff`](CITATION.cff).

## License

The code and the trained models are released under the [MIT License](LICENSE). Third-party tools and databases keep their own
licenses; some of them, including SPINE-X, limit redistribution or commercial use (see `containers/README.md`).

Predictions are computational and do not replace experimental validation.
