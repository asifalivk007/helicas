"""
Feature-source and pipeline ablation (cross-validation only; D1 and D2 are not used).
Each variant reruns the full per-fold selection (ANOVA -> mRMR -> Boruta, pipelines A and B) and
the deployed classifier (CatBoost depth 6, 200 iterations, l2 10, inner-CV threshold) with one
part removed. The variant "full" must reproduce the deployed per-fold scores (printed as a check).

  python training/ablation.py --out training/results/ablation --jobs 3 --threads 5

Resumable: each (variant, fold) result is saved to <out>/tasks/ and skipped on a rerun.
Output: ablation_folds.tsv, ablation_oof.tsv, ablation_summary.tsv (mean +- SD, McNemar vs full).
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

AUTO = Path(__file__).resolve().parent
VARIANTS = {   # name: (drop ProFeatX modules, drop physico, drop HMM, use pipe A, use pipe B, phmmer)
    "full":               (set(),          False, False, True,  True,  True),
    "no_phmmer":          (set(),          False, False, True,  True,  False),
    "no_hmm":             (set(),          False, True,  True,  True,  True),
    "no_physicochemical": (set(),          True,  False, True,  True,  True),
    "no_pssm":            ({"pssm"},       False, False, True,  True,  True),
    "no_structure":       ({"structure"},  False, False, True,  True,  True),
    "sequence_only":      ({"pssm", "structure"}, False, True, True, True, False),
    "pipeline_a_only":    (set(),          False, False, True,  False, True),
    "pipeline_b_only":    (set(),          False, False, False, True,  True),
}
MODULES = {"pssm": {"PSSM", "PSSMAAC", "BiPSSM", "PSSMAC", "PPSSM"},
           "structure": {"TA", "TAC", "TAB", "TAAC", "ASA", "SSEB", "SSEC", "SSPB", "SSPAC",
                         "Disorder", "DisorderB", "DisorderC"}}   # as feature_counts.py (Table 2)
EXPECTED = {"pssm": 2760, "structure": 863}          # Table 2 of the manuscript

ap = argparse.ArgumentParser()
ap.add_argument("--out", required=True)
ap.add_argument("--variants", default=",".join(VARIANTS))
ap.add_argument("--jobs", type=int, default=3, help="(variant, fold) tasks run in parallel")
ap.add_argument("--threads", type=int, default=5, help="threads per task (LightGBM, CatBoost, mRMR)")
a = ap.parse_args()
out = Path(a.out).resolve(); (out / "tasks").mkdir(parents=True, exist_ok=True)
os.chdir(AUTO)
sys.path.insert(0, str(AUTO))

from prepare import load_data, get_cv_splits, evaluate  # noqa: E402
from save_deployment import (STAGE1_K, STAGE1_K_PROFEATX, STAGE1_K_HMM, STAGE2_K, BORUTA_ITER,  # noqa: E402
                                MIN_FEATS, compute_phmmer_fold_scores, load_fasta_sequences)
from variants import best_threshold  # noqa: E402


def select(Xtr, ytr, Xv, blocks, multiblock, T):
    """One selection pipeline (as save_deployment.run_fold_save) -> (Xtr_sel, Xv_sel, input columns)."""
    from boruta import BorutaPy
    from lightgbm import LGBMClassifier
    from mrmr import mrmr_classif
    from sklearn.feature_selection import SelectKBest, VarianceThreshold, f_classif
    from sklearn.preprocessing import StandardScaler
    sc = StandardScaler(); Xtr = sc.fit_transform(Xtr); Xv = sc.transform(Xv)
    vt = VarianceThreshold(0.0); Xtr = vt.fit_transform(Xtr); Xv = vt.transform(Xv)
    cols = np.flatnonzero(vt.get_support())          # input column of each remaining feature (cf. fusion.pipe_columns)
    if multiblock:
        keep = vt.get_support(); n_pf, n_phy, _ = blocks
        pf_end, phy_end = int(keep[:n_pf].sum()), int(keep[:n_pf + n_phy].sum())
        parts_tr, parts_v, parts_c = [], [], []
        for lo, hi, k in ((0, pf_end, STAGE1_K_PROFEATX), (pf_end, phy_end, None), (phy_end, Xtr.shape[1], STAGE1_K_HMM)):
            if hi <= lo:
                continue
            if k is None:
                parts_tr.append(Xtr[:, lo:hi]); parts_v.append(Xv[:, lo:hi]); parts_c.append(cols[lo:hi])
            else:
                skb = SelectKBest(f_classif, k=min(k, hi - lo))
                parts_tr.append(skb.fit_transform(Xtr[:, lo:hi], ytr)); parts_v.append(skb.transform(Xv[:, lo:hi]))
                parts_c.append(cols[lo:hi][skb.get_support()])
        Xtr, Xv, cols = np.concatenate(parts_tr, axis=1), np.concatenate(parts_v, axis=1), np.concatenate(parts_c)
    else:
        skb = SelectKBest(f_classif, k=min(STAGE1_K, Xtr.shape[1]))
        Xtr = skb.fit_transform(Xtr, ytr); Xv = skb.transform(Xv); cols = cols[skb.get_support()]
    k2 = min(STAGE2_K, Xtr.shape[1])
    sel = mrmr_classif(X=pd.DataFrame(Xtr, columns=[f"f{i}" for i in range(Xtr.shape[1])]), y=pd.Series(ytr),
                       K=k2, show_progress=False, n_jobs=T)
    idx = [int(s[1:]) for s in sel]
    Xtr, Xv, cols = Xtr[:, idx], Xv[:, idx], cols[idx]
    est = LGBMClassifier(n_estimators=100, max_depth=5, num_leaves=31, learning_rate=0.1, device_type="cpu",
                         random_state=42, verbose=-1, n_jobs=T)
    bor = BorutaPy(est, n_estimators="auto", max_iter=BORUTA_ITER, perc=100, alpha=0.10, two_step=True,
                   random_state=42, verbose=0)
    bor.fit(Xtr, ytr)
    conf, tent = bor.support_, bor.support_weak_
    if conf.sum() >= MIN_FEATS:
        mask = conf
    elif (conf | tent).sum() >= MIN_FEATS:
        mask = conf | tent
    else:
        mask = np.zeros(len(conf), dtype=bool); mask[np.argsort(bor.ranking_)[:min(50, len(conf))]] = True
    return Xtr[:, mask], Xv[:, mask], cols[mask]


def run_task(variant, f, X, y, splits, phm, colsets, T):
    from catboost import CatBoostClassifier
    from sklearn.model_selection import StratifiedKFold
    from sklearn.preprocessing import StandardScaler
    path = out / "tasks" / f"{variant}_fold{f}.json"
    if path.exists():
        return json.load(open(path))
    t0 = time.time()
    drop_mods, drop_phy, drop_hmm, use_a, use_b, use_phm = VARIANTS[variant]
    cols, blocks = colsets[(frozenset(drop_mods), drop_phy, drop_hmm)]
    tr, va = splits[f]
    Xs = X[:, cols]
    parts_tr, parts_v = [], []
    cols_a = None
    for use, multi in ((use_a, False), (use_b, True)):
        if not use:
            continue
        Xtr_s, Xv_s, cols_s = select(Xs[tr], y[tr], Xs[va], blocks, multi, T)
        if multi and cols_a is not None:   # each feature once, as fusion.b_keep: drop B columns A selected
            keep = ~np.isin(cols_s, cols_a)
            Xtr_s, Xv_s = Xtr_s[:, keep], Xv_s[:, keep]
        if not multi:
            cols_a = cols_s
        parts_tr.append(Xtr_s); parts_v.append(Xv_s)
    if use_phm:
        parts_tr.append(phm[f, tr].astype(np.float64)); parts_v.append(phm[f, va].astype(np.float64))
    Xtr_f, Xv_f = np.concatenate(parts_tr, axis=1), np.concatenate(parts_v, axis=1)
    sc = StandardScaler(); Xtr_f = sc.fit_transform(Xtr_f); Xv_f = sc.transform(Xv_f)
    mk = lambda: CatBoostClassifier(depth=6, iterations=200, learning_rate=0.05, l2_leaf_reg=10,
                                    random_state=42, verbose=0, thread_count=T)
    inner = np.zeros(len(tr))
    for itr, iva in StratifiedKFold(n_splits=5, shuffle=True, random_state=42).split(Xtr_f, y[tr]):
        inner[iva] = mk().fit(Xtr_f[itr], y[tr][itr]).predict_proba(Xtr_f[iva])[:, 1]
    thr = best_threshold(inner, y[tr])
    prob = mk().fit(Xtr_f, y[tr]).predict_proba(Xv_f)[:, 1]
    pred = (prob >= thr).astype(int)
    m = evaluate(y[va], pred, y_prob=prob)
    yv = y[va]
    m["sensitivity"] = float((pred[yv == 1] == 1).mean()); m["specificity"] = float((pred[yv == 0] == 0).mean())
    res = {"variant": variant, "fold": f, "n_features": int(Xtr_f.shape[1]), "threshold": thr,
           "metrics": {k: float(v) for k, v in m.items() if not k.startswith("_")},
           "idx": va.tolist(), "prob": prob.tolist(), "pred": pred.tolist(), "seconds": round(time.time() - t0)}
    json.dump(res, open(path, "w"))
    print(f"{variant:20s} fold {f}: {Xtr_f.shape[1]:3d} features  F1 {m['macro_f1']:.4f}  MCC {m['mcc']:.4f}  "
          f"thr {thr:.2f}  ({res['seconds']} s)", flush=True)
    return res


def main():
    from joblib import Parallel, delayed
    from scipy.stats import binomtest
    t0 = time.time()
    Xp, y = load_data()
    phy = np.load("data/physico_features.npy").astype(np.float32)
    hmm = np.load("data/hmm_features.npy").astype(np.float32)
    X = np.concatenate([Xp, phy, hmm], axis=1)
    n_pf, n_phy, n_hmm = Xp.shape[1], phy.shape[1], hmm.shape[1]
    with open(AUTO / "features" / "cas_sequences_combined_features.tsv") as fh:
        pf_names = [c for c in fh.readline().rstrip("\n").split("\t") if c != "name"]
    assert len(pf_names) == n_pf
    module = np.array([c.split("_", 1)[0] for c in pf_names])
    for key, mods in MODULES.items():
        n = int(np.isin(module, list(mods)).sum())
        print(f"{key}: {n} ProFeatX columns (expected {EXPECTED[key]})")
        assert n == EXPECTED[key], f"{key}: {n} columns, Table 2 says {EXPECTED[key]}"
    colsets = {}
    for drop_mods, drop_phy, drop_hmm, *_ in VARIANTS.values():
        key = (frozenset(drop_mods), drop_phy, drop_hmm)
        keep_pf = ~np.isin(module, [m for k in drop_mods for m in MODULES[k]])
        cols = np.concatenate([np.flatnonzero(keep_pf),
                               [] if drop_phy else n_pf + np.arange(n_phy),
                               [] if drop_hmm else n_pf + n_phy + np.arange(n_hmm)]).astype(int)
        colsets[key] = (cols, (int(keep_pf.sum()), 0 if drop_phy else n_phy, 0 if drop_hmm else n_hmm))
    seqs = load_fasta_sequences("../data/training_set/cas_sequences.fasta")
    splits = get_cv_splits(X, y)
    phm = compute_phmmer_fold_scores(seqs, splits, y)
    names = [v for v in a.variants.split(",") if v]
    tasks = [(v, f) for v in names for f in range(5)]
    res = Parallel(n_jobs=a.jobs, backend="loky")(
        delayed(run_task)(v, f, X, y, splits, phm, colsets, a.threads) for v, f in tasks)

    folds = pd.DataFrame([{"variant": r["variant"], "fold": r["fold"], "n_features": r["n_features"],
                           "threshold": r["threshold"], **r["metrics"]} for r in res])
    folds.to_csv(out / "ablation_folds.tsv", sep="\t", index=False)
    oof = pd.DataFrame([{"variant": r["variant"], "fold": r["fold"], "idx": i, "label": int(y[i]), "prob": p, "pred": q}
                        for r in res for i, p, q in zip(r["idx"], r["prob"], r["pred"])])
    oof.to_csv(out / "ablation_oof.tsv", sep="\t", index=False)
    full = oof[oof.variant == "full"].set_index("idx").sort_index()
    rows = []
    for v in names:
        fv = folds[folds.variant == v]
        row = {"variant": v, "n_features": f"{fv.n_features.min()}-{fv.n_features.max()}"}
        for k in ("macro_f1", "mcc", "auc_roc", "sensitivity", "specificity"):
            if k in fv:
                row[k] = f"{fv[k].mean():.3f} ± {fv[k].std(ddof=1):.3f}"
        o = oof[oof.variant == v].set_index("idx").sort_index()
        if v != "full" and len(full):
            ok_f, ok_v = full.pred == full.label, o.pred == o.label
            b, c = int((ok_f & ~ok_v).sum()), int((~ok_f & ok_v).sum())
            row.update(errors=int((~ok_v).sum()), full_right_variant_wrong=b, variant_right_full_wrong=c,
                       mcnemar_p=binomtest(b, b + c).pvalue if b + c else 1.0)
        else:
            row["errors"] = int((o.pred != o.label).sum())
        rows.append(row)
    summ = pd.DataFrame(rows)
    summ.to_csv(out / "ablation_summary.tsv", sep="\t", index=False)
    print(summ.to_string(index=False))
    deployed = [0.9545, 0.9242, 0.9848, 0.9242, 0.9545]
    if "full" in names:
        got = folds[folds.variant == "full"].sort_values("fold").macro_f1.round(4).tolist()
        print("check 'full' vs deployed per-fold F1:", got, "vs", deployed,
              "MATCH" if np.allclose(got, deployed, atol=1e-3) else "DIFFERENT (see log)")
    print(f"done in {time.time() - t0:.0f} s; wrote {out}")


if __name__ == "__main__":
    main()
