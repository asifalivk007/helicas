# Deviations from CasPro-ESM2 (paper + official code)

Reference: Yan et al., Int. J. Biol. Macromol. 308 (2025) 142309. Official code:
`ChaoruiYan019/CasPro-ESM2`, `model/CasPro-ESM2.ipynb`, the only training code in the repo.
Everything not listed here follows the notebook exactly: architecture, Adam lr 0.001,
CrossEntropyLoss, batch 32 shuffled, max 30 epochs, patience 5 / delta 0.001, per-batch-mean
monitor loss, `set_seed`, argmax decision, no feature scaling.

Items 7 and 9 were settled by gates V1 and V2 (`verify_official.py`; output in
`results/verify_official_v{1,2}.json`).

## Deliberate (protocol)

1. **Early-stopping monitor.** The official code monitors the loss on the test set, which is then
   also scored. Here the monitor is a stratified 15 % inner split of each outer-training fold
   (`random_state` = seed). The 66 validation proteins of a fold are predicted once, after
   training. Cost: the network trains on ~224 instead of 264 proteins. The `refit` variant
   retrains on all 264 for the stop epoch found by the official run, to show the effect.
2. **Data and folds.** The 330 HELI-Cas training proteins with HELI-Cas's outer folds
   (`prepare.get_cv_splits`, StratifiedKFold 5, random_state 42), not the paper's Dataset 1/2 or its own CV split.
3. **Seeds.** 42, 630, 1337 per fold (the notebook uses 630 only). Mean ± sample SD reported; the
   paper reports no variance.
4. **Missing inputs.** A protein without a usable PSSM aborts the run.

## Forced by missing information

5. **PSSM generation.** The paper does not state its PSI-BLAST settings. We reuse the HELI-Cas
   PSSMs: PSI-BLAST vs UniRef50 (the release used for HELI-Cas), 3 iterations, E 0.001,
   inclusion 0.005, comp_based_stats 2 (`app/cas_feature_extract.py`). POSSUM's standard is
   UniRef50 / 3 iterations / E 0.001, so this should be the same setting up to database release
   and the inclusion threshold. Non-standard residues (one X, in P05884) were replaced by A
   before PSI-BLAST (extractor rule). ESM-2 receives the original sequence.
6. **AATP formula.** The paper's Eq. 2 is printed ambiguously. The official `train_aatp.csv` values
   (AAC block = negative column means, TPC range about -30..39) match POSSUM's `aatp` on the raw
   log-odds, so that is used. TPC is normalized by the column sum over i. `aatp.py` equals
   POSSUM's code exactly (max |diff| = 0).
7. **ESM-2 pooling and length handling (resolved, gate V1).** The repo ships the 320-d
   per-protein vectors (`Cas300_esm.csv`) but not the script that made them. Gate V1 recomputed
   all 300 with `esm2_t6_8M_UR50D`, final layer (6), and compared four candidates. Only the mean
   over residue tokens (BOS/EOS excluded) of the **full, untruncated** sequence reproduces the
   file: max |diff| 5.3e-06 (sequences ≤ 1022 aa) and 5.7e-06 (the 27 longer ones), each row
   nearest to its own official row. Truncation at 1022 aa fails on the long sequences (0.34) and
   BOS/EOS-inclusive means fail on all (0.038). So this is no longer a deviation: the 330 are
   embedded the same way (`--pooling mean_res --max-len 0`), including the 30 longer than 1022 aa.
   Note: the official model has no per-residue input: its CNN slides over
   the 320 embedding dimensions of one pooled vector per protein, so per-protein pooling is the
   faithful choice.

## Official behavior kept on purpose

8. **Early stopping restores nothing.** The notebook's `EarlyStopping` stores `model.state_dict()`
   without copying it. Those tensors share storage with the live parameters, so the "best model"
   loaded at the stop is the current model. The final weights are those of the stopping epoch
   (or epoch 30). The primary variant `official` keeps this. `restore_best` (real copy, what the
   paper text implies) is reported as a sensitivity analysis.

## Platform

9. **Platform (resolved, gate V2).** Training on CPU (Linux, PyTorch 2.15.0+cpu,
   scikit-learn 1.9.1, pandas 3.1.0, env `caspro`). The notebook ran on macOS CPU with an older
   PyTorch. Gate V2 shows the difference does not matter here:
   (i) our `CombinedModel` loaded with the official `best_combined_model.pth` reproduces the
   paper's Dataset-1 test metrics to 4 dp (ACC 0.9576, SP 0.9153, SN 1.0000, MCC 0.9186,
   AUC 0.9736);
   (ii) retraining with seed 630 and the notebook protocol matches the notebook's printed train
   and validation losses at every epoch to 4 dp (max |diff| 0.0000), stops after the same
   epoch (22), and gives the same test metrics. The model, training loop, early stopping
   (including its aliasing) and seeding are therefore the official ones, run for run.
