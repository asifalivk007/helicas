"""
Pre-specified model variants shared by train.py (CV) and save_deployment.py (deployment),
fixed before any D1/D2 result was seen:

  * the six CatBoost configs of the model zoo (depth 6; 200/500 iterations; l2 3/5/10);
  * ens_cat6        — plain average of all six (members named here, not chosen on validation);
  * <name>+ithr     — CatBoost config or ens_cat6 with its decision threshold chosen by an
                      inner 5-fold CV inside the training fold only: out-of-fold probabilities
                      on the training proteins, macro-F1-best grid threshold (ties: closest to
                      0.5), then applied unchanged to the validation proteins / new queries.

The inner CV reuses the features selected on the whole training fold (selection is not
repeated inside), so the inner probabilities are slightly optimistic; the outer validation
fold stays untouched.
"""
import numpy as np
from catboost import CatBoostClassifier
from sklearn.model_selection import StratifiedKFold

from prepare import evaluate

CAT_CONFIGS = [(iters, l2) for iters in (200, 500) for l2 in (3, 5, 10)]
CAT_NAMES = [f"cat_d6_i{iters}_l2{l2}" for iters, l2 in CAT_CONFIGS]
ENS_CAT = "ens_cat6"
INNER_FOLDS = 5
INNER_GRID = np.linspace(0.10, 0.90, 81)
ITHR = "+ithr"


def make_cat(iters, l2):
    return CatBoostClassifier(depth=6, iterations=iters, learning_rate=0.05, l2_leaf_reg=l2,
                              random_state=42, verbose=0)


def best_threshold(probs, y, grid=INNER_GRID):
    """Grid threshold with the highest macro-F1; ties go to the one closest to 0.5."""
    f1 = [evaluate(y, (probs >= t).astype(int))["macro_f1"] for t in grid]
    top = max(f1)
    return float(min((t for t, f in zip(grid, f1) if f == top), key=lambda t: abs(t - 0.5)))


def inner_thresholds(X_train, y_train):
    """{CatBoost name or ens_cat6: threshold} from out-of-fold probabilities on the training fold."""
    oof = {n: np.zeros(len(y_train)) for n in CAT_NAMES}
    skf = StratifiedKFold(n_splits=INNER_FOLDS, shuffle=True, random_state=42)
    for itr, iva in skf.split(X_train, y_train):
        for n, (iters, l2) in zip(CAT_NAMES, CAT_CONFIGS):
            clf = make_cat(iters, l2).fit(X_train[itr], y_train[itr])
            oof[n][iva] = clf.predict_proba(X_train[iva])[:, 1]
    oof[ENS_CAT] = np.mean([oof[n] for n in CAT_NAMES], axis=0)
    return {n: best_threshold(p, y_train) for n, p in oof.items()}


def add_variants(res, try_ensemble, X_train, y_train, y_val):
    """Add ens_cat6 (threshold from try_ensemble) and the +ithr variants to the zoo results."""
    if not all(n in res for n in CAT_NAMES):
        return
    try_ensemble(ENS_CAT, CAT_NAMES)
    for n, t in inner_thresholds(X_train, y_train).items():
        probs = res[n]["_probs"]
        m = evaluate(y_val, (probs >= t).astype(int), y_prob=probs)
        m["_probs"] = probs
        m["_threshold"] = t
        if "_members" in res[n]:
            m["_members"] = res[n]["_members"]
        res[n + ITHR] = m
