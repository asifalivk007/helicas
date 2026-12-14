# Training

Trains HELI-Cas on the 330 proteins of `data/training_set/` (see [`../data/README.md`](../data/README.md)) and analyses the model.
A new run needs the tools and databases of [`../containers/README.md`](../containers/README.md); the results of our run are in `results/`.

## Steps

```bash
pip install mrmr-selection boruta==0.4.3                         # only for training

# 1. Features of the 330 proteins (repository root; the longest step, mostly PSI-BLAST)
python app/cas_feature_extract.py data/training_set/cas_sequences.fasta training/features --threads 16 --cmd_timeout 0
python training/build_training_data.py --tsv training/features/cas_sequences_combined_features.tsv \
    --fasta data/training_set/cas_sequences.fasta --data training/data

cd training
python compute_physicochemical.py                                # data/physico_features.npy (provided)
python compute_hmm_features.py                                   # data/hmm_features.npy (provided)

# 2. Cross-validation of all candidate models, then the final model
python train.py | tee train.log
python save_deployment.py
python save_production_model.py
python finalize_model.py --prod deployment_models/heli_cas/production_model_multifeature \
    --extraction_info features/cas_sequences_extraction_info.json --out ../model_new
```

`data/` contains the labels, the physicochemical and the HMM features. The ProFeatX/iFeature matrix (`features.npy`, 330 × 69,805) is
too large for the repository; step 1 creates it.

## Scripts

| File | Purpose |
|---|---|
| `train.py` | 5-fold cross-validation: selection (ANOVA, mRMR, Boruta; two pipelines), all candidate classifiers, model ranking |
| `prepare.py`, `fusion.py`, `variants.py` | Folds and metrics; fusion of the two pipelines; candidate definitions |
| `save_deployment.py` | Trains and saves the five fold models of the chosen type |
| `predict_full_model.py`, `save_production_model.py`, `finalize_model.py` | Reduce the fold models to the selected features and write the model folder |
| `ablation.py` | Feature sources and pipelines left out one at a time (Table 7) |
| `shap_values.py` | Out-of-fold SHAP values (Fig. 7) |
| `error_analysis.py` | Misclassified proteins (Fig. 5; Additional file 1: Table S1) |
| `feature_counts.py` | Computed and selected features per source (Table 2) |
| `check_supplementary.py` | Checks that the tool outputs belong to the right sequences |

## Results of our run (`results/`)

| File | Contents |
|---|---|
| `train.log` | Full log of `train.py` |
| `oof_probs_all.tsv`, `oof_thresholds.json` | Out-of-fold probabilities and thresholds of every candidate model |
| `cv_errors.tsv` | The misclassified proteins |
| `ablation/` | Scores per fold, out-of-fold predictions, summary |
| `shap/` | SHAP values per protein and feature, summary |

Software: Python 3.10.22, scikit-learn 1.7.2, CatBoost 1.2.10, LightGBM 4.7.0, NumPy 1.26.4, pandas 2.3.3, pyhmmer 0.12.3.
