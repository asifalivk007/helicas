# Data

The datasets and prediction files are deposited on Zenodo, not in this repository, and will be made public upon publication of the
article. Then download `heli-cas-data-v1.0.zip` from
https://doi.org/10.5281/zenodo.25186339 and unpack it so that its folders lie directly in `data/`:

```bash
unzip heli-cas-data-v1.0.zip
cp -r heli-cas-data-v1.0/{training_set,test_sets,benchmark_subsets,predictions} data/
```

| Folder | Contents |
|---|---|
| `training_set/` | 330 curated proteins (165 Cas, 165 non-Cas): `cas_sequences.fasta`, `labels.csv` |
| `test_sets/` | `D1.fasta` (206 sequences), `D2.fasta` (128 sequences) |
| `benchmark_subsets/` | Lists of duplicates, of the Cas118 subset and of sequences in the training sets of other methods |
| `predictions/` | Predictions of HELI-Cas, CasPro-ESM2 and CRISPRCasStack on the test sets, and out-of-fold predictions |

The README file in the zip file describes every file.
