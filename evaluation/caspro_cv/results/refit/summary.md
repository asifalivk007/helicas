# CasPro-ESM2 CV on the 330 HELI-Cas proteins — variant `refit`

Mean ± sample SD. *Seed-averaged folds*: metric averaged over the seeds within each fold, then over the 5 folds (comparable to HELI-Cas's 5-fold numbers). *All runs*: 5 folds × 3 seeds.

| Metric | Seed-averaged folds (n=5) | All runs (n=15) |
|---|---|---|
| macro_f1 | 0.9321 ± 0.0288 | 0.9321 ± 0.0322 |
| mcc | 0.8678 ± 0.0535 | 0.8678 ± 0.0595 |
| auc_roc | 0.9813 ± 0.0096 | 0.9813 ± 0.0103 |
| acc | 0.9323 ± 0.0285 | 0.9323 ± 0.0318 |
| sn | 0.9354 ± 0.0613 | 0.9354 ± 0.0695 |
| sp | 0.9293 ± 0.0286 | 0.9293 ± 0.0374 |

Pooled OOF (330 proteins) per seed:

| Seed | macro_f1 | mcc | auc_roc | acc | sn | sp |
|---|---|---|---|---|---|---|
| 42 | 0.9303 | 0.8607 | 0.9805 | 0.9303 | 0.9394 | 0.9212 |
| 630 | 0.9273 | 0.8546 | 0.9733 | 0.9273 | 0.9212 | 0.9333 |
| 1337 | 0.9394 | 0.8789 | 0.9805 | 0.9394 | 0.9455 | 0.9333 |
| seed-mean prob | 0.9455 | 0.8909 | 0.9837 | 0.9455 | 0.9455 | 0.9455 |

Early-stopping epoch: 22.0 ± 6.3
