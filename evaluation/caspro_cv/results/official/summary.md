# CasPro-ESM2 CV on the 330 HELI-Cas proteins — variant `official`

Mean ± sample SD. *Seed-averaged folds*: metric averaged over the seeds within each fold, then over the 5 folds (comparable to HELI-Cas's 5-fold numbers). *All runs*: 5 folds × 3 seeds.

| Metric | Seed-averaged folds (n=5) | All runs (n=15) |
|---|---|---|
| macro_f1 | 0.9154 ± 0.0343 | 0.9154 ± 0.0433 |
| mcc | 0.8390 ± 0.0586 | 0.8390 ± 0.0724 |
| auc_roc | 0.9791 ± 0.0107 | 0.9791 ± 0.0118 |
| acc | 0.9162 ± 0.0332 | 0.9162 ± 0.0416 |
| sn | 0.9152 ± 0.0508 | 0.9152 ± 0.1006 |
| sp | 0.9172 ± 0.0315 | 0.9172 ± 0.0543 |

Pooled OOF (330 proteins) per seed:

| Seed | macro_f1 | mcc | auc_roc | acc | sn | sp |
|---|---|---|---|---|---|---|
| 42 | 0.9273 | 0.8548 | 0.9816 | 0.9273 | 0.9394 | 0.9152 |
| 630 | 0.8937 | 0.7921 | 0.9700 | 0.8939 | 0.8424 | 0.9455 |
| 1337 | 0.9272 | 0.8568 | 0.9778 | 0.9273 | 0.9636 | 0.8909 |
| seed-mean prob | 0.9333 | 0.8667 | 0.9798 | 0.9333 | 0.9394 | 0.9273 |

Early-stopping epoch: 22.0 ± 6.3
