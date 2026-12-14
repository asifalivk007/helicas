# CasPro-ESM2 and CRISPRCasStack on D1 and D2

These scripts made the files `caspro_esm2_*` and `crisprcasstack_*` in `data/predictions/test_sets/`. The rules were fixed before the run, and the
results are reported whichever method they favor.

## What was run

1. **CasPro-ESM2, D1-trained.** The authors' released weights with full-length ESM-2 input. AATP features: the authors' released values for
   sequences of Cas300 and Cas118, our PSSMs for the rest. This is the choice most favorable to CasPro-ESM2. The published Cas118
   result (ACC 0.9576, MCC 0.9186, AUC 0.9736) must be reproduced first, or the script stops.
2. **CasPro-ESM2, D2-trained.** The same architecture trained on the training split of Dataset 2, with early stopping on the D2 test set as in
   the authors' notebook, best weights, best of three seeds by MCC. This favors CasPro-ESM2, because the test set is used to choose the model.
3. **CRISPRCasStack.** The released models with the package versions of its `requirements.txt` and the PSI-BLAST settings of its code
   (3 iterations). One change: its code passes the single sequence with `-in_msa`, which BLAST+ 2.15.0 rejects; we pass it with `-query`.

Sensitivity runs with our PSSMs for every sequence are in the two report files in `results/`.

Differences that remain: UniRef50 release 2026_01 and BLAST+ 2.15.0 instead of the authors' versions.

**CRISPRCasStack check.** The published Cas118 result (MCC 0.866) was not reproduced: 0.746 with its own settings, 0.763 with our PSSMs. The models,
package versions and feature order are the authors'; their feature values are not released, so the cause could not be found. The
article states this.

## Run it

```bash
cd evaluation/competitors
git clone https://github.com/ChaoruiYan019/CasPro-ESM2
git clone https://github.com/yrjia1015/CRISPRCasStack
python make_inputs.py                                   # collects the inputs in inputs/

conda create -y -n caspro --override-channels -c conda-forge python=3.11 numpy pandas scikit-learn
conda run -n caspro pip install torch --index-url https://download.pytorch.org/whl/cpu
conda run -n caspro pip install fair-esm
conda create -y -n crisprcasstack --override-channels -c conda-forge python=3.7 scikit-learn=0.22.1 lightgbm=3.2.1 \
    jax=0.3.4 jaxlib=0.3.2 pandas scipy joblib multipledispatch optuna tqdm
conda run -n crisprcasstack pip install --no-deps jax-unirep==2.1.0

bash run_all.sh test      # quick check of the environments
bash run_all.sh           # about 750 PSI-BLAST searches, several hours; restarting continues where it stopped
```

`run_all.sh` expects the conda environments in `~/miniconda3/envs/` (`helicas`, `caspro`, `crisprcasstack`) and the tools image and UniRef50 as in
[`../../containers/README.md`](../../containers/README.md).
