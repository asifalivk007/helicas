"""
5-fold cross-validation of the candidate models and choice of the deployed model type.

  cd training && python train.py | tee train.log

In every fold: ANOVA -> mRMR (k = 700) -> Boruta in two pipelines (A: all features together;
B: ProFeatX/iFeature, physicochemical and HMM blocks filtered separately), fusion of both sets with
two phmmer features (similarity to the Cas proteins of the training folds), then every candidate
classifier. All steps use the training fold only. The candidate with the highest mean macro-F1 over
the five folds is the recommended fixed model; it is trained and saved by save_deployment.py.

Input : data/{features,labels,physico_features,hmm_features}.npy, ../data/training_set/cas_sequences.fasta
Output: oof_predictions.tsv, oof_probs_all.tsv, oof_thresholds.json, results.tsv
"""

import json
import time
import warnings
import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

from prepare import (
    load_data, get_cv_splits, evaluate, print_results, TimeBudget,
)
from variants import add_variants
from fusion import pipe_columns, b_keep
from mrmr import mrmr_classif
from boruta import BorutaPy
from lightgbm import LGBMClassifier
from catboost import CatBoostClassifier
from sklearn.svm import LinearSVC, SVC
from sklearn.calibration import CalibratedClassifierCV
from sklearn.preprocessing import StandardScaler, PolynomialFeatures
from sklearn.feature_selection import VarianceThreshold, SelectKBest, f_classif
from sklearn.neighbors import KNeighborsClassifier

EXPERIMENT = "heli_cas_cv"

STAGE1_K          = 1000   # Pipeline A: global ANOVA
STAGE1_K_PROFEATX = 500    # Pipeline B: ProFeatX block
STAGE1_K_HMM      = 300    # Pipeline B: HMM block
STAGE2_K          = 700    # mRMR
N_PROFEATX        = 69805  # set at runtime from data/features.npy
N_PHYSICO         = 14
N_HMM             = 5387
BORUTA_ITER = 100
MIN_FEATS   = 10
THRESHOLD_GRID = np.linspace(0.10, 0.90, 81)
# Pre-specified decision threshold (balanced classes). None = tune on the validation fold
# instead, which makes every reported validation score optimistic.
FIXED_THRESHOLD = 0.5
# Members chosen by validation-fold F1: their CV score is not a held-out estimate,
# so they are not eligible as the fixed (deployed / reported) model type.
VAL_SELECTED = {"ens_top3", "ens_top5", "ens_top5_weighted"}

# ─────────────────────────────────────────────────────────────────────────────

def load_fasta_sequences(fasta_path):
    """Load protein sequences from FASTA in file order. Returns list of str."""
    from Bio import SeqIO
    seqs = [str(r.seq) for r in SeqIO.parse(fasta_path, "fasta")]
    return seqs


def compute_phmmer_fold_scores(all_seqs_str, splits, y, top_k=5):
    """
    Compute per-fold phmmer Cas-profile scores for all 330 sequences.

    Returns float32 array of shape (n_folds, n_seqs, 2):
      [:, :, 0] = max bitscore of non-self hits vs training Cas+
      [:, :, 1] = sum of top-k bitscore of non-self hits vs training Cas+ (captures multi-hit signal)

    Leakage prevention: training Cas+ self-hits are excluded (LOO approximation).
    """
    import pyhmmer
    from pyhmmer.easel import TextSequence, Alphabet, DigitalSequenceBlock

    alphabet = Alphabet.amino()
    n = len(all_seqs_str)
    n_folds = len(splits)
    fold_scores = np.zeros((n_folds, n, 2), dtype=np.float32)  # (n_folds, n_seqs, 2 features)

    # Pre-digitize all 330 sequences once (name = str(global_index))
    all_digits = []
    for gi, seq_str in enumerate(all_seqs_str):
        ts = TextSequence(name=str(gi).encode(), sequence=seq_str.encode())
        all_digits.append(ts.digitize(alphabet))

    for fold_i, (tr_idx, val_idx) in enumerate(splits):
        y_tr = y[tr_idx]
        pos_global = set(tr_idx[y_tr == 1].tolist())
        pos_global_ordered = sorted(pos_global)

        # Build training Cas+ database
        db_seqs = [all_digits[gi] for gi in pos_global_ordered]
        db = DigitalSequenceBlock(alphabet, db_seqs)

        t0 = time.time()
        for hits in pyhmmer.hmmer.phmmer(iter(all_digits), db, E=1000.0, cpus=8):
            gi = int(hits.query.name)
            reported = list(hits.reported)
            if gi in pos_global:
                # LOO: exclude self-hit
                hit_scores = [h.score for h in reported if h.name != str(gi)]
            else:
                hit_scores = [h.score for h in reported]
            # Feature 0: max score
            fold_scores[fold_i, gi, 0] = hit_scores[0] if hit_scores else 0.0
            # Feature 1: sum of top-k scores
            fold_scores[fold_i, gi, 1] = sum(sorted(hit_scores, reverse=True)[:top_k])

        # Summary stats
        pos_arr  = fold_scores[fold_i, pos_global_ordered, 0]
        neg_tr   = [gi for gi in tr_idx if gi not in pos_global]
        neg_arr  = fold_scores[fold_i, neg_tr, 0]
        v_pos    = fold_scores[fold_i, [gi for gi in val_idx if y[gi]==1], 0]
        v_neg    = fold_scores[fold_i, [gi for gi in val_idx if y[gi]==0], 0]
        elapsed  = time.time() - t0
        print(
            f"  phmmer fold {fold_i}: "
            f"tr_pos={pos_arr.mean():.1f}±{pos_arr.std():.1f}  "
            f"tr_neg={neg_arr.mean():.1f}±{neg_arr.std():.1f}  "
            f"val_pos={v_pos.mean():.1f}  val_neg={v_neg.mean():.1f}  "
            f"({elapsed:.0f}s)",
            flush=True,
        )

    return fold_scores  # shape (n_folds, n_seqs, 2)


# ─────────────────────────────────────────────────────────────────────────────

def tune_threshold(probs, y_true, grid=THRESHOLD_GRID):
    if FIXED_THRESHOLD is not None:
        return FIXED_THRESHOLD, evaluate(y_true, (probs >= FIXED_THRESHOLD).astype(int))["macro_f1"]
    best_t, best_f1 = 0.5, -1.0
    for t in grid:
        preds = (probs >= t).astype(int)
        f1 = evaluate(y_true, preds)["macro_f1"]
        if f1 > best_f1:
            best_f1, best_t = f1, t
    return best_t, best_f1


def run_fold(X_train, y_train, X_val, y_val, phmmer_tr=None, phmmer_val=None):
    import time as _t
    t0 = _t.time()

    def _pipeline(use_multiblock):
        """ANOVA → mRMR → Boruta. Returns (Xtr_b, Xv_b, tag, n_conf, n_tent)."""
        sc = StandardScaler()
        Xtr = sc.fit_transform(X_train); Xv = sc.transform(X_val)
        vt = VarianceThreshold(0.0)
        Xtr = vt.fit_transform(Xtr); Xv = vt.transform(Xv)
        total_f = Xtr.shape[1]

        if use_multiblock:
            # block ends among the columns VarianceThreshold kept (constant columns removed)
            keep    = vt.get_support()
            pf_end  = int(keep[:N_PROFEATX].sum())
            phy_end = int(keep[:N_PROFEATX + N_PHYSICO].sum())
            Xtr_pf, Xv_pf   = Xtr[:, :pf_end],       Xv[:, :pf_end]
            Xtr_phy, Xv_phy  = Xtr[:, pf_end:phy_end], Xv[:, pf_end:phy_end]
            Xtr_hmm, Xv_hmm  = Xtr[:, phy_end:],      Xv[:, phy_end:]
            k_pf  = min(STAGE1_K_PROFEATX, Xtr_pf.shape[1])
            k_hmm = min(STAGE1_K_HMM,      Xtr_hmm.shape[1])
            skb_pf  = SelectKBest(f_classif, k=k_pf)
            skb_hmm = SelectKBest(f_classif, k=k_hmm)
            Xtr = np.concatenate([skb_pf.fit_transform(Xtr_pf, y_train),
                                   Xtr_phy,
                                   skb_hmm.fit_transform(Xtr_hmm, y_train)], axis=1)
            Xv  = np.concatenate([skb_pf.transform(Xv_pf),
                                   Xv_phy,
                                   skb_hmm.transform(Xv_hmm)], axis=1)
            tag = f"mb[{k_pf}+{N_PHYSICO}+{k_hmm}]={Xtr.shape[1]}"
            anova = {"type": "multiblock", "skb_pf": skb_pf, "skb_hmm": skb_hmm,
                     "pf_end": pf_end, "phy_end": phy_end}
        else:
            k1  = min(STAGE1_K, total_f)
            skb = SelectKBest(f_classif, k=k1)
            Xtr = skb.fit_transform(Xtr, y_train); Xv = skb.transform(Xv)
            tag = f"global[{k1}]"
            anova = {"type": "global", "skb": skb}

        # mRMR
        k2  = min(STAGE2_K, Xtr.shape[1])
        df  = pd.DataFrame(Xtr, columns=[f"f{i}" for i in range(Xtr.shape[1])])
        sel = mrmr_classif(X=df, y=pd.Series(y_train), K=k2, show_progress=False)
        idx = [int(s[1:]) for s in sel]
        Xtr, Xv = Xtr[:, idx], Xv[:, idx]

        # Boruta
        est_b = LGBMClassifier(n_estimators=100, max_depth=5, num_leaves=31,
                               learning_rate=0.1, device_type="cpu", random_state=42, verbose=-1)
        bor = BorutaPy(est_b, n_estimators="auto", max_iter=BORUTA_ITER,
                       perc=100, alpha=0.10, two_step=True, random_state=42, verbose=0)
        bor.fit(Xtr, y_train)
        conf, tent = bor.support_, bor.support_weak_
        if conf.sum() >= MIN_FEATS:
            mask = conf
        elif (conf | tent).sum() >= MIN_FEATS:
            mask = conf | tent
        else:
            r = bor.ranking_
            top_idx = np.argsort(r)[:min(max(MIN_FEATS, 50), len(r))]
            mask = np.zeros(len(r), dtype=bool); mask[top_idx] = True
        cols = pipe_columns(vt, anova, idx, mask)   # original column of each output feature
        return Xtr[:, mask], Xv[:, mask], tag, int(conf.sum()), int(tent.sum()), cols

    # Pipeline A: global ANOVA
    XtrA, XvA, tagA, confA, tentA, colsA = _pipeline(use_multiblock=False)
    print(f"    PipeA {tagA}: Boruta conf={confA} tent={tentA} → {XtrA.shape[1]}f  ({_t.time()-t0:.0f}s)", flush=True)

    # Pipeline B: multi-block
    t1 = _t.time()
    XtrB, XvB, tagB, confB, tentB, colsB = _pipeline(use_multiblock=True)
    print(f"    PipeB {tagB}: Boruta conf={confB} tent={tentB} → {XtrB.shape[1]}f  ({_t.time()-t1:.0f}s)", flush=True)

    # Fuse A∪B Boruta features (each feature once; + optional phmmer Cas-profile scores), re-scale
    keepB = b_keep(colsA, colsB)
    parts_tr  = [XtrA, XtrB[:, keepB]]
    parts_val = [XvA,  XvB[:, keepB]]
    if phmmer_tr is not None:
        # phmmer_tr shape: (n_train, n_phmmer_features) where n_phmmer_features can be 1 or 2
        pf_tr = phmmer_tr.astype(np.float64)
        pf_val = phmmer_val.astype(np.float64)
        if pf_tr.ndim == 1:
            pf_tr = pf_tr.reshape(-1, 1); pf_val = pf_val.reshape(-1, 1)
        parts_tr.append(pf_tr)
        parts_val.append(pf_val)
    Xtr_b = np.concatenate(parts_tr,  axis=1)
    Xv_b  = np.concatenate(parts_val, axis=1)
    sc_fuse = StandardScaler()
    Xtr_b = sc_fuse.fit_transform(Xtr_b); Xv_b = sc_fuse.transform(Xv_b)
    n_phmmer = phmmer_tr.shape[1] if phmmer_tr is not None and phmmer_tr.ndim == 2 else (1 if phmmer_tr is not None else 0)
    phmmer_tag = f"+phmmer({n_phmmer}f)" if phmmer_tr is not None else ""
    print(f"    Fused A∪B{phmmer_tag}: {Xtr_b.shape[1]}f (PipeB features already in PipeA: {int((~keepB).sum())})  "
          f"({_t.time()-t0:.0f}s)", flush=True)

    # Feature engineering: poly on Boruta top-10 (LGBM importance order)
    lgbm_rank = LGBMClassifier(n_estimators=100, device_type="cpu",
                               random_state=42, verbose=-1)
    lgbm_rank.fit(Xtr_b, y_train)
    imp_ord = np.argsort(lgbm_rank.feature_importances_)[::-1]
    # Model zoo — fit_eval helper
    res = {}
    def fit_eval(name, clf, Xtr_m, Xv_m):
        try:
            clf.fit(Xtr_m, y_train)
            probs = clf.predict_proba(Xv_m)[:, 1]
            t, _ = tune_threshold(probs, y_val)
            preds = (probs >= t).astype(int)
            m = evaluate(y_val, preds, y_prob=probs)
            m["_probs"] = probs; m["_threshold"] = t
            res[name] = m
        except Exception as e:   # a failed candidate is reported, not silently dropped
            print(f"    FAILED {name}: {type(e).__name__}: {e}", flush=True)

    # ── Boruta features: RBF SVC — winners/runners-up from ablation ──────────
    for C in [0.5, 5.0, 10.0, 20.0]:
        fit_eval(f"rbf_C{C}", SVC(kernel="rbf", C=C, gamma="scale",
                                  probability=True, random_state=42), Xtr_b, Xv_b)
    fit_eval("rbf_g0.01_C20.0", SVC(kernel="rbf", C=20.0, gamma=0.01,
                                     probability=True, random_state=42), Xtr_b, Xv_b)

    # ── Boruta features: LinearSVC (calibrated) ───────────────────────────────
    for C in [0.1, 0.2, 0.5, 1.0]:
        fit_eval(f"lsvm_C{C}", CalibratedClassifierCV(
            LinearSVC(C=C, max_iter=5000, random_state=42), cv=3, method="sigmoid"), Xtr_b, Xv_b)

    # ── Boruta features: kNN (manhattan, euclidean) ───────────────────────────
    for k in [2, 3]:
        fit_eval(f"mhat_k{k}", KNeighborsClassifier(
            n_neighbors=k, weights="distance", metric="manhattan"), Xtr_b, Xv_b)
    fit_eval("knn_k9", KNeighborsClassifier(n_neighbors=9, weights="distance"), Xtr_b, Xv_b)

    # ── Cost-sensitive LinearSVC (C=0.5 only — fold 1 winners) ───────────────
    for w in [1.2, 1.5, 2.0]:
        fit_eval(f"lsvm_cw{w}_C0.5", CalibratedClassifierCV(
            LinearSVC(C=0.5, max_iter=5000, class_weight={0: 1.0, 1: w},
                      random_state=42), cv=3, method="sigmoid"), Xtr_b, Xv_b)

    # ── LightGBM (CPU) ────────────────────────────────────────────────────────
    for num_leaves in [10, 20, 31]:
        for min_data in [5, 10]:
            fit_eval(f"lgbm_nl{num_leaves}_md{min_data}",
                     LGBMClassifier(device_type="cpu", num_leaves=num_leaves,
                                    min_data_in_leaf=min_data, n_estimators=200,
                                    random_state=42, verbose=-1),
                     Xtr_b, Xv_b)

    # ── CatBoost (depth=6 only — depth=4 never wins) ─────────────────────────
    for iters in [200, 500]:
        for l2 in [3, 5, 10]:
            fit_eval(f"cat_d6_i{iters}_l2{l2}",
                     CatBoostClassifier(depth=6, iterations=iters,
                                        learning_rate=0.05, l2_leaf_reg=l2,
                                        random_state=42, verbose=0),
                     Xtr_b, Xv_b)

    # ── Polysq kNN (ntop=12 only, k=[12,15,18]) ───────────────────────────────
    nt = min(12, Xtr_b.shape[1])
    Xtr_nt = Xtr_b[:, imp_ord[:nt]]; Xv_nt = Xv_b[:, imp_ord[:nt]]
    poly_sq = PolynomialFeatures(degree=2, interaction_only=False, include_bias=False)
    Xtp_sq = poly_sq.fit_transform(Xtr_nt); Xvp_sq = poly_sq.transform(Xv_nt)
    sc_sq = StandardScaler()
    Xtp_sq = sc_sq.fit_transform(Xtp_sq); Xvp_sq = sc_sq.transform(Xvp_sq)
    for k in [12, 15, 18]:
        fit_eval(f"polysq12_cos_k{k}", KNeighborsClassifier(
            n_neighbors=k, weights="distance", metric="cosine", algorithm="brute"), Xtp_sq, Xvp_sq)
        fit_eval(f"polysq12_mhat_k{k}", KNeighborsClassifier(
            n_neighbors=k, weights="distance", metric="manhattan"), Xtp_sq, Xvp_sq)

    # ── Soft voting ensembles ─────────────────────────────────────────────────
    def try_ensemble(ens_name, model_names):
        avail = [n for n in model_names if n in res and "_probs" in res[n]]
        if len(avail) < 2:
            return
        avg_probs = np.mean([res[n]["_probs"] for n in avail], axis=0)
        t, _ = tune_threshold(avg_probs, y_val)
        preds = (avg_probs >= t).astype(int)
        m = evaluate(y_val, preds, y_prob=avg_probs)
        m["_probs"] = avg_probs; m["_threshold"] = t
        m["_members"] = avail
        res[ens_name] = m

    try_ensemble("ens_svm_knn",  ["rbf_C5.0", "lsvm_C0.1", "mhat_k2"])
    try_ensemble("ens_rbf_poly", ["rbf_C0.5", "rbf_C5.0", "polysq12_cos_k15"])
    try_ensemble("ens_diverse4", ["rbf_C5.0", "lsvm_C0.1", "lgbm_nl20_md5", "polysq12_cos_k15"])

    # Top-N dynamic
    ind_names = [n for n in res if not n.startswith("ens_") and "_probs" in res[n]]
    if len(ind_names) >= 3:
        top3 = sorted(ind_names, key=lambda n: res[n]["macro_f1"], reverse=True)[:3]
        try_ensemble("ens_top3", top3)
        top5 = sorted(ind_names, key=lambda n: res[n]["macro_f1"], reverse=True)[:5]
        try_ensemble("ens_top5", top5)

    # F1-weighted soft voting: top-5
    if len(ind_names) >= 3:
        top5w = sorted(ind_names, key=lambda n: res[n]["macro_f1"], reverse=True)[:5]
        avail_w = [n for n in top5w if n in res and "_probs" in res[n]]
        if len(avail_w) >= 2:
            weights = np.array([res[n]["macro_f1"] for n in avail_w])
            weights = weights / weights.sum()
            wavg_probs = np.sum([w * res[n]["_probs"] for w, n in zip(weights, avail_w)], axis=0)
            t, _ = tune_threshold(wavg_probs, y_val)
            preds = (wavg_probs >= t).astype(int)
            m = evaluate(y_val, preds, y_prob=wavg_probs)
            m["_probs"] = wavg_probs; m["_threshold"] = t
            res["ens_top5_weighted"] = m

    # Pre-specified CatBoost variants: ens_cat6 and inner-CV thresholds (variants.py)
    add_variants(res, try_ensemble, Xtr_b, y_train, y_val)

    # Pick best
    if not res:
        return {"macro_f1": 0.0, "mcc": 0.0, "accuracy": 0.0}
    best_name = max(res, key=lambda n: res[n]["macro_f1"])
    best = res[best_name].copy()
    best["best_model"] = best_name
    best["_all_model_f1s"] = {n: res[n]["macro_f1"] for n in res if "macro_f1" in res[n]}
    best["_all_model_metrics"] = {n: {k: res[n].get(k) for k in ("macro_f1", "mcc", "auc_roc", "accuracy", "_threshold")}
                                  for n in res}
    best["_all_model_probs"] = {n: res[n]["_probs"] for n in res if "_probs" in res[n]}
    print(f"    Best: {best_name} → f1={best['macro_f1']:.4f}", flush=True)
    return best


def write_oof(fold_metrics, splits, y, phmmer_scores, top, ranked):
    """Out-of-fold predictions for error analysis (rows = FASTA order):
    oof_predictions.tsv — the recommended fixed model; oof_probs_all.tsv — every ranked model's
    probability; oof_thresholds.json — {model: threshold per fold}."""
    n = len(y)
    fold = np.empty(n, dtype=int)
    probs = {m: np.full(n, np.nan) for m in ranked}
    thr = {m: [None] * len(splits) for m in ranked}
    ph = np.zeros((n, 2))
    for k, ((_, val), fm) in enumerate(zip(splits, fold_metrics)):
        fold[val] = k
        ph[val] = phmmer_scores[k, val]
        for m in ranked:
            probs[m][val] = fm["_all_model_probs"][m]
            thr[m][k] = float(fm["_all_model_metrics"][m]["_threshold"])
    t_top = np.array([thr[top][k] for k in fold])
    pd.DataFrame({"index": np.arange(n), "fold": fold, "label": y, "prob": probs[top], "threshold": t_top,
                  "pred": (probs[top] >= t_top).astype(int), "phmmer_max": ph[:, 0], "phmmer_sumtop5": ph[:, 1]}
                 ).to_csv("oof_predictions.tsv", sep="\t", index=False)
    pd.DataFrame(probs).to_csv("oof_probs_all.tsv", sep="\t", index_label="index")
    with open("oof_thresholds.json", "w") as f:
        json.dump({"recommended": top, "thresholds": thr}, f, indent=1)
    print(f"  wrote oof_predictions.tsv ({top}), oof_probs_all.tsv ({len(ranked)} models), oof_thresholds.json")


# ─────────────────────────────────────────────────────────────────────────────

def main():
    global N_PROFEATX  # set from the loaded ProFeatX shape so multiblock ANOVA
                        # block boundaries match the data
    t0 = time.time()
    X_profeatx, y = load_data()                    # (330, 69805)
    X_physico = np.load("data/physico_features.npy").astype(np.float32)  # (330, 14)
    X_hmm     = np.load("data/hmm_features.npy").astype(np.float32)      # (330, 5387)
    X = np.concatenate([X_profeatx, X_physico, X_hmm], axis=1)
    N_PROFEATX = X_profeatx.shape[1]
    print(f"Combined features: {X.shape}  "
          f"(ProFeatX {X_profeatx.shape[1]} + Physico {X_physico.shape[1]} + HMM {X_hmm.shape[1]})"
          f"  |  N_PROFEATX set from features.npy: {N_PROFEATX}", flush=True)
    splits = get_cv_splits(X, y)

    # Precompute per-fold phmmer Cas-profile scores (all 5 folds in one pass)
    fasta_path = "../data/training_set/cas_sequences.fasta"
    print(f"\nLoading FASTA sequences from {fasta_path}...", flush=True)
    all_seqs = load_fasta_sequences(fasta_path)
    print(f"Loaded {len(all_seqs)} sequences (expected 330)", flush=True)
    assert len(all_seqs) == X.shape[0], (
        f"FASTA/feature mismatch: {len(all_seqs)} seqs vs {X.shape[0]} feature rows"
    )
    print("\nComputing per-fold phmmer Cas-profile scores (LOO approx for train Cas+)...", flush=True)
    phmmer_scores = compute_phmmer_fold_scores(all_seqs, splits, y)

    fold_metrics = []
    for fold_i, (tr_idx, val_idx) in enumerate(splits):
        print(f"\n=== Fold {fold_i} ===", flush=True)
        X_tr, X_val = X[tr_idx], X[val_idx]
        y_tr, y_val = y[tr_idx], y[val_idx]
        # phmmer_scores shape: (n_folds, n_seqs, n_phmmer_features)
        phmmer_tr  = phmmer_scores[fold_i, tr_idx]   # (n_train, n_phmmer_features)
        phmmer_val = phmmer_scores[fold_i, val_idx]   # (n_val, n_phmmer_features)
        metrics = run_fold(X_tr, y_tr, X_val, y_val, phmmer_tr, phmmer_val)
        print(f"  Fold {fold_i}: macro_f1={metrics['macro_f1']:.4f}  "
              f"model={metrics.get('best_model','?')}", flush=True)
        fold_metrics.append(metrics)

    elapsed = time.time() - t0
    print("\n(per-fold best of the model zoo, chosen on that fold's validation set: "
          "optimistic, not for reporting)")
    print_results(fold_metrics, elapsed)

    # ── Cross-fold model ranking: best fixed model type ──────
    thr = (f"threshold {FIXED_THRESHOLD}, '+ithr': inner CV on the training fold" if FIXED_THRESHOLD is not None
           else "threshold tuned per fold")
    all_names = set()
    for m in fold_metrics:
        all_names.update(m.get("_all_model_f1s", {}).keys())
    rows = []
    for name in sorted(all_names - VAL_SELECTED):
        f1s = [m.get("_all_model_f1s", {}).get(name) for m in fold_metrics]
        valid = [f for f in f1s if f is not None]
        if len(valid) == 5:
            rows.append((np.mean(valid), np.std(valid), min(valid), name, f1s))
    rows.sort(key=lambda r: (-r[0], r[1], -r[2], r[3]))   # mean F1 desc, then std asc, min desc, name
    print(f"\n=== Cross-fold model ranking (top-30, appeared in all 5 folds; {thr}) ===")
    print(f"  excluded (members chosen on the validation fold): {', '.join(sorted(VAL_SELECTED))}")
    print(f"  {'Model':42s}  {'Mean F1':>8}  {'Std':>6}  {'Min':>6}  Per-fold F1s")
    for mean_f1, std_f1, min_f1, name, f1s in rows[:30]:
        fold_str = "  ".join(f"{f:.4f}" for f in f1s)
        print(f"  {name:42s}  {mean_f1:.4f}    {std_f1:.4f}  {min_f1:.4f}  {fold_str}")
    if rows:
        top = rows[0][3]
        print(f"\n  *** Recommended fixed model: {top} (mean F1={rows[0][0]:.4f}) ***")
        print(f"\n=== CV of the fixed model {top} ({thr}; mean ± sample SD over 5 folds) ===")
        per = [m["_all_model_metrics"][top] for m in fold_metrics]
        for k, lab in (("macro_f1", "macro-F1"), ("mcc", "MCC"), ("auc_roc", "AUC"), ("accuracy", "accuracy")):
            v = np.array([p[k] for p in per], dtype=float)
            print(f"  {lab:9s} {v.mean():.4f} ± {v.std(ddof=1):.4f}   per fold: "
                  + "  ".join(f"{x:.4f}" for x in v))
        print("  threshold per fold: " + "  ".join(f"{p['_threshold']:.2f}" for p in per))
        write_oof(fold_metrics, splits, y, phmmer_scores, top,
                  [n for *_, n, _ in rows])
    print(flush=True)

    f1_mean  = np.mean([m["macro_f1"] for m in fold_metrics])
    f1_std   = np.std( [m["macro_f1"] for m in fold_metrics])
    mcc_mean = np.mean([m["mcc"] for m in fold_metrics])
    auc_mean = np.mean([m.get("auc_roc", 0.0) for m in fold_metrics])
    notes = (f"ProFeatX({N_PROFEATX})+Physico(14)+HMM(5387)+phmmer(2)={N_PROFEATX + 5403} → "
             f"dual-pipeline mRMR k=700 + phmmer 2f (max+sumtop5 LOO)")
    with open("results.tsv", "a") as f:
        f.write(f"{EXPERIMENT}\t{f1_mean:.4f}\t{f1_std:.4f}\t"
                f"{mcc_mean:.4f}\t{auc_mean:.4f}\t{elapsed:.1f}\t{notes}\n")


if __name__ == "__main__":
    main()
