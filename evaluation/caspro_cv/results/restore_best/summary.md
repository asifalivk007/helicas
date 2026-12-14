# CasPro-ESM2 CV on the 330 HELI-Cas proteins — variant `restore_best`

Mean ± sample SD. *Seed-averaged folds*: metric averaged over the seeds within each fold, then over the 5 folds (comparable to HELI-Cas's 5-fold numbers). *All runs*: 5 folds × 3 seeds.

| Metric | Seed-averaged folds (n=5) | All runs (n=15) |
|---|---|---|
| macro_f1 | 0.9321 ± 0.0222 | 0.9321 ± 0.0251 |
| mcc | 0.8687 ± 0.0399 | 0.8687 ± 0.0467 |
| auc_roc | 0.9774 ± 0.0118 | 0.9774 ± 0.0130 |
| acc | 0.9323 ± 0.0219 | 0.9323 ± 0.0249 |
| sn | 0.9535 ± 0.0420 | 0.9535 ± 0.0456 |
| sp | 0.9111 ± 0.0532 | 0.9111 ± 0.0578 |

Pooled OOF (330 proteins) per seed:

| Seed | macro_f1 | mcc | auc_roc | acc | sn | sp |
|---|---|---|---|---|---|---|
| 42 | 0.9333 | 0.8672 | 0.9759 | 0.9333 | 0.9515 | 0.9152 |
| 630 | 0.9272 | 0.8568 | 0.9747 | 0.9273 | 0.9636 | 0.8909 |
| 1337 | 0.9364 | 0.8729 | 0.9743 | 0.9364 | 0.9455 | 0.9273 |
| seed-mean prob | 0.9303 | 0.8619 | 0.9796 | 0.9303 | 0.9576 | 0.9030 |

Early-stopping epoch: 22.0 ± 6.3
