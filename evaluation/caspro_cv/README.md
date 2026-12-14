# CasPro-ESM2, 5-fold cross-validation on the HELI-Cas training set

A re-implementation of CasPro-ESM2 (Yan et al., Int. J. Biol. Macromol. 308 (2025) 142309), cross-validated on the 330 HELI-Cas training
proteins with the same folds as HELI-Cas. Early stopping uses an inner split of each training fold, the decision is the class with the higher
probability, and each fold is trained with three seeds. [DEVIATIONS.md](DEVIATIONS.md) lists every difference from the paper and the
official code.

## Files

| File | Purpose |
|---|---|
| `common.py` | Paths, data loading, the HELI-Cas folds (`training/prepare.py`), metrics |
| `aatp.py`, `extract_aatp.py` | AATP features (420) from the PSSMs |
| `extract_esm.py` | ESM-2 (t6, 8M) vectors per protein |
| `caspro_model.py` | The official network, early stopping and training loop |
| `verify_official.py` | Checks against the authors' files: ESM-2 pooling (v1), and the network with the released weights (v2) |
| `run_cv.py` | The cross-validation; first checks that the folds equal those of HELI-Cas |
| `paired_tests.py` | McNemar and DeLong tests against HELI-Cas |

## Run it

The environment `caspro` is described in [`../competitors/README.md`](../competitors/README.md).

```bash
cd evaluation/caspro_cv
git clone https://github.com/ChaoruiYan019/CasPro-ESM2 official
python run_cv.py --check-folds-only
python verify_official.py --official official --check v2
python verify_official.py --official official --check v1

python extract_esm.py --pooling mean_res --max-len 0
python extract_aatp.py --pssm-dir ../../training/features/supplementary_files/pssm    # PSSMs from the training feature extraction

for v in official restore_best refit; do
    python run_cv.py --variant $v --esm cache/esm2_t6_8M_mean_res_L0_330.npy
    python paired_tests.py --caspro results/$v
done
```

## Results (`results/<variant>/`)

`official`: the published early stopping (the variant in the main text). `restore_best`: the weights of the best epoch. `refit`: refit on the whole
training fold. Each folder has `summary.md` and `summary.json` (metrics), `paired_tests.json` and `run_config.json`. The predictions per protein
are in the Zenodo data package (`data/predictions/cross_validation/`).
