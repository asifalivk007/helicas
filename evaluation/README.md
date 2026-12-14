# Evaluation

All scripts read the Zenodo data package from `data/` (see [`../data/README.md`](../data/README.md)) and are run from the repository root.

| File | Purpose |
|---|---|
| `compare_methods.py` | Head-to-head comparison (Table 6) from the released prediction files: metrics, confidence intervals, McNemar and DeLong tests |
| `compare_unseen.py` | HELI-Cas and the released CasPro-ESM2 on proteins that neither was trained on (Additional file 1: Table S4) |
| `run_test_set.sh` | Runs the prediction pipeline on a labeled dataset and scores it, e.g. `bash evaluation/run_test_set.sh data/test_sets/D1.fasta` |
| `evaluate.py` | Draws labeled subsets and computes metrics; used by `run_test_set.sh` |
| `homology_check.py` | Most similar training protein of every test sequence, and identical sequences within a test set |
| `compare_features.py`, `compare_with_training.py` | Check that two extractions, or prediction and training, give the same features |
| [`caspro_cv/`](caspro_cv/README.md) | CasPro-ESM2 cross-validated on the HELI-Cas training set with the same folds |
| [`competitors/`](competitors/README.md) | How the CasPro-ESM2 and CRISPRCasStack predictions on D1 and D2 were made |

`compare_methods.py` and `compare_unseen.py` need only NumPy, pandas, SciPy and scikit-learn; no containers or databases.
