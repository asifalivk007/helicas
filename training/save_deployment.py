"""
Train and save the deployed model: the same selection pipeline as train.py, with one fixed
model type (FIXED_MODEL_TYPE, the recommendation of train.py) in all five folds.

  cd training && python save_deployment.py

  ProFeatX/iFeature (69,805) + physicochemical (14) + HMM (5,387) = 75,206 features, + 2 phmmer features
  -> PipeA: ANOVA (k = 1000) -> mRMR (k = 700) -> Boruta
  -> PipeB: ANOVA per block (500 ProFeatX + 14 physicochemical + 300 HMM) -> mRMR (k = 700) -> Boruta
  -> PipeA + PipeB (each feature once) + phmmer -> StandardScaler -> FIXED_MODEL_TYPE

Output: deployment_models/heli_cas/fold_0.joblib ... fold_4.joblib and metadata.json. These artifacts
take the full feature vector; save_production_model.py reduces them to the selected features.
"""

import os, sys, json, time, warnings
import numpy as np
import pandas as pd
import joblib

warnings.filterwarnings("ignore")

from prepare import load_data, get_cv_splits, evaluate
from variants import CAT_NAMES, ITHR, add_variants
from fusion import pipe_columns, b_keep, keep_of
from mrmr import mrmr_classif
from boruta import BorutaPy
from lightgbm import LGBMClassifier
from catboost import CatBoostClassifier
from sklearn.svm import LinearSVC, SVC
from sklearn.calibration import CalibratedClassifierCV
from sklearn.preprocessing import StandardScaler, PolynomialFeatures
from sklearn.feature_selection import VarianceThreshold, SelectKBest, f_classif
from sklearn.neighbors import KNeighborsClassifier

# ── Config (must match train.py) ─────────────────────────────────────────────────
STAGE1_K          = 1000
STAGE1_K_PROFEATX = 500
STAGE1_K_HMM      = 300
STAGE2_K          = 700
N_PROFEATX        = 69805  # set at runtime from data/features.npy
N_PHYSICO         = 14
N_HMM             = 5387
BORUTA_ITER       = 100
MIN_FEATS         = 10
THRESHOLD_GRID    = np.linspace(0.10, 0.90, 81)
FIXED_THRESHOLD   = 0.5  # must equal train.py; None = tune on the validation fold
PHMMER_TOP_K      = 5    # sum of top-k bitscores for feature 1

# ── Fixed model type: the "Recommended fixed model" of train.py's ranking ─────
# (members of ens_top3/ens_top5/ens_top5_weighted are chosen on the validation fold: not allowed)
FIXED_MODEL_TYPE = "cat_d6_i200_l210+ithr"   # CV macro-F1 0.948, exact tie with ens_cat6+ithr; chosen by the pre-set tie rule


# ── phmmer helpers ────────────────────────────────────────────────────────────

def load_fasta_sequences(fasta_path):
    from Bio import SeqIO
    return [str(r.seq) for r in SeqIO.parse(fasta_path, "fasta")]


def compute_phmmer_features(query_seqs_str, db_seqs_str, is_self_query=None, top_k=5):
    """
    Compute 2 phmmer features for each query sequence against a DB of Cas+ seqs.

    query_seqs_str: list of str
    db_seqs_str:    list of str (training Cas+ sequences)
    is_self_query:  set of int (global indices of query seqs that ARE in the db) — for LOO
                    Pass None to disable LOO (e.g., for fresh test sequences)
    Returns: float32 array (n_query, 2)
      col 0: max bitscore of non-LOO hits
      col 1: sum of top-k bitscore of non-LOO hits
    """
    import pyhmmer
    from pyhmmer.easel import TextSequence, Alphabet, DigitalSequenceBlock

    alphabet = Alphabet.amino()

    # Digitize queries and DB
    all_q = []
    for qi, seq_str in enumerate(query_seqs_str):
        ts = TextSequence(name=str(qi).encode(), sequence=seq_str.encode())
        all_q.append(ts.digitize(alphabet))

    db_dig = []
    db_names = set()
    for di, seq_str in enumerate(db_seqs_str):
        ts = TextSequence(name=str(di).encode(), sequence=seq_str.encode())
        db_dig.append(ts.digitize(alphabet))
        db_names.add(str(di))
    db = DigitalSequenceBlock(alphabet, db_dig)

    scores = np.zeros((len(query_seqs_str), 2), dtype=np.float32)
    for hits in pyhmmer.hmmer.phmmer(iter(all_q), db, E=1000.0, cpus=8):
        qi = int(hits.query.name)
        reported = list(hits.reported)
        if is_self_query is not None and qi in is_self_query:
            # LOO: exclude self-hit by DB index (db contains training pos seqs by index)
            # The db was built from db_seqs_str — find the DB index of the self seq
            # For fold-level LOO: all_q includes the full 330 seqs; db has training pos seqs only.
            # The self-hit in db has the same amino acid sequence — find it by sequence match
            self_seq = query_seqs_str[qi]
            hit_scores = [h.score for h in reported
                          if db_seqs_str[int(h.name)] != self_seq]
        else:
            hit_scores = [h.score for h in reported]

        scores[qi, 0] = hit_scores[0] if hit_scores else 0.0
        scores[qi, 1] = sum(sorted(hit_scores, reverse=True)[:top_k])

    return scores


def compute_phmmer_fold_scores(all_seqs_str, splits, y, top_k=5):
    """
    Compute per-fold phmmer 2f scores with LOO for training Cas+ sequences.
    Returns: float32 array (n_folds, n_seqs, 2)
    """
    import pyhmmer
    from pyhmmer.easel import TextSequence, Alphabet, DigitalSequenceBlock

    alphabet = Alphabet.amino()
    n = len(all_seqs_str)
    n_folds = len(splits)
    fold_scores = np.zeros((n_folds, n, 2), dtype=np.float32)

    all_digits = []
    for gi, seq_str in enumerate(all_seqs_str):
        ts = TextSequence(name=str(gi).encode(), sequence=seq_str.encode())
        all_digits.append(ts.digitize(alphabet))

    for fold_i, (tr_idx, val_idx) in enumerate(splits):
        y_tr = y[tr_idx]
        pos_global = set(tr_idx[y_tr == 1].tolist())
        pos_global_ordered = sorted(pos_global)
        db_seqs = [all_digits[gi] for gi in pos_global_ordered]
        db = DigitalSequenceBlock(alphabet, db_seqs)

        t0 = time.time()
        for hits in pyhmmer.hmmer.phmmer(iter(all_digits), db, E=1000.0, cpus=8):
            gi = int(hits.query.name)
            reported = list(hits.reported)
            if gi in pos_global:
                hit_scores = [h.score for h in reported if h.name != str(gi)]
            else:
                hit_scores = [h.score for h in reported]
            fold_scores[fold_i, gi, 0] = hit_scores[0] if hit_scores else 0.0
            fold_scores[fold_i, gi, 1] = sum(sorted(hit_scores, reverse=True)[:top_k])

        pos_arr = fold_scores[fold_i, pos_global_ordered, 0]
        neg_tr  = [gi for gi in tr_idx if gi not in pos_global]
        neg_arr = fold_scores[fold_i, neg_tr, 0]
        v_pos   = fold_scores[fold_i, [gi for gi in val_idx if y[gi]==1], 0]
        v_neg   = fold_scores[fold_i, [gi for gi in val_idx if y[gi]==0], 0]
        elapsed = time.time() - t0
        print(f"  phmmer fold {fold_i}: "
              f"tr_pos={pos_arr.mean():.1f}±{pos_arr.std():.1f}  "
              f"tr_neg={neg_arr.mean():.1f}±{neg_arr.std():.1f}  "
              f"val_pos={v_pos.mean():.1f}  val_neg={v_neg.mean():.1f}  "
              f"({elapsed:.0f}s)", flush=True)

    return fold_scores


# ── helpers ───────────────────────────────────────────────────────────────────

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


def determine_space(name):
    """Map model name → feature space tag."""
    if name.startswith("polysq"):
        ntop = int(name.split("_")[0][6:])
        return f"polysq_{ntop}"
    return "boruta"


# ── fold saver ────────────────────────────────────────────────────────────────

def run_fold_save(fold_i, X_train, y_train, X_val, y_val,
                  phmmer_tr, phmmer_val, train_cas_seqs):
    """
    Run the feature selection and all candidate models of train.py, capture fitted artifacts.
    Returns artifact dict ready for joblib serialisation.
    """
    import time as _t
    t0 = _t.time()

    def _pipeline(use_multiblock):
        sc = StandardScaler()
        Xtr_s = sc.fit_transform(X_train); Xv_s = sc.transform(X_val)
        vt = VarianceThreshold(0.0)
        Xtr_s = vt.fit_transform(Xtr_s); Xv_s = vt.transform(Xv_s)
        total_f = Xtr_s.shape[1]

        if use_multiblock:
            # block ends among the columns VarianceThreshold kept (constant columns removed)
            keep    = vt.get_support()
            pf_end  = int(keep[:N_PROFEATX].sum())
            phy_end = int(keep[:N_PROFEATX + N_PHYSICO].sum())
            Xtr_pf, Xv_pf   = Xtr_s[:, :pf_end],       Xv_s[:, :pf_end]
            Xtr_phy, Xv_phy  = Xtr_s[:, pf_end:phy_end], Xv_s[:, pf_end:phy_end]
            Xtr_hmm, Xv_hmm  = Xtr_s[:, phy_end:],      Xv_s[:, phy_end:]
            k_pf  = min(STAGE1_K_PROFEATX, Xtr_pf.shape[1])
            k_hmm = min(STAGE1_K_HMM, Xtr_hmm.shape[1])
            skb_pf  = SelectKBest(f_classif, k=k_pf)
            skb_hmm = SelectKBest(f_classif, k=k_hmm)
            Xtr_s = np.concatenate([skb_pf.fit_transform(Xtr_pf, y_train),
                                    Xtr_phy,
                                    skb_hmm.fit_transform(Xtr_hmm, y_train)], axis=1)
            Xv_s  = np.concatenate([skb_pf.transform(Xv_pf),
                                    Xv_phy,
                                    skb_hmm.transform(Xv_hmm)], axis=1)
            anova_artifact = {"type": "multiblock", "skb_pf": skb_pf, "skb_hmm": skb_hmm,
                              "pf_end": pf_end, "phy_end": phy_end}
        else:
            k1  = min(STAGE1_K, total_f)
            skb = SelectKBest(f_classif, k=k1)
            Xtr_s = skb.fit_transform(Xtr_s, y_train); Xv_s = skb.transform(Xv_s)
            anova_artifact = {"type": "global", "skb": skb}

        # mRMR
        k2  = min(STAGE2_K, Xtr_s.shape[1])
        df  = pd.DataFrame(Xtr_s, columns=[f"f{i}" for i in range(Xtr_s.shape[1])])
        sel = mrmr_classif(X=df, y=pd.Series(y_train), K=k2, show_progress=False)
        mrmr_idx = [int(s[1:]) for s in sel]
        Xtr_s, Xv_s = Xtr_s[:, mrmr_idx], Xv_s[:, mrmr_idx]

        # Boruta
        est_b = LGBMClassifier(n_estimators=100, max_depth=5, num_leaves=31,
                               learning_rate=0.1, device_type="cpu", random_state=42, verbose=-1)
        bor = BorutaPy(est_b, n_estimators="auto", max_iter=BORUTA_ITER,
                       perc=100, alpha=0.10, two_step=True, random_state=42, verbose=0)
        bor.fit(Xtr_s, y_train)
        conf, tent = bor.support_, bor.support_weak_
        if conf.sum() >= MIN_FEATS:
            mask = conf
        elif (conf | tent).sum() >= MIN_FEATS:
            mask = conf | tent
        else:
            r = bor.ranking_
            top_idx = np.argsort(r)[:min(max(MIN_FEATS, 50), len(r))]
            mask = np.zeros(len(r), dtype=bool); mask[top_idx] = True
        return (Xtr_s[:, mask], Xv_s[:, mask], sc, vt, anova_artifact, mrmr_idx, mask,
                int(conf.sum()), int(tent.sum()))

    # Pipeline A: global ANOVA
    XtrA, XvA, scA, vtA, anovaA, mrmr_A, maskA, confA, tentA = _pipeline(use_multiblock=False)
    print(f"    PipeA: Boruta conf={confA} tent={tentA} → {XtrA.shape[1]}f  ({_t.time()-t0:.0f}s)", flush=True)

    # Pipeline B: multi-block
    t1 = _t.time()
    XtrB, XvB, scB, vtB, anovaB, mrmr_B, maskB, confB, tentB = _pipeline(use_multiblock=True)
    print(f"    PipeB: Boruta conf={confB} tent={tentB} → {XtrB.shape[1]}f  ({_t.time()-t1:.0f}s)", flush=True)

    # Fuse A∪B + phmmer 2f
    pf_tr  = phmmer_tr.astype(np.float64)
    pf_val = phmmer_val.astype(np.float64)
    if pf_tr.ndim == 1:
        pf_tr = pf_tr.reshape(-1, 1); pf_val = pf_val.reshape(-1, 1)
    # each feature once: PipeB columns that PipeA already selected are dropped
    keepB = b_keep(pipe_columns(vtA, anovaA, mrmr_A, maskA), pipe_columns(vtB, anovaB, mrmr_B, maskB))
    Xtr_b = np.concatenate([XtrA, XtrB[:, keepB], pf_tr],  axis=1)
    Xv_b  = np.concatenate([XvA,  XvB[:, keepB],  pf_val], axis=1)
    sc_fuse = StandardScaler()
    Xtr_b = sc_fuse.fit_transform(Xtr_b); Xv_b = sc_fuse.transform(Xv_b)
    n_A, n_B = XtrA.shape[1], XtrB.shape[1]
    print(f"    Fused A∪B+phmmer(2f): {Xtr_b.shape[1]}f (PipeB features already in PipeA: {int((~keepB).sum())})  "
          f"({_t.time()-t0:.0f}s)", flush=True)

    # Poly feature engineering (top-10 by LGBM importance)
    lgbm_rank = LGBMClassifier(n_estimators=100, device_type="cpu", random_state=42, verbose=-1)
    lgbm_rank.fit(Xtr_b, y_train)
    imp_ord = np.argsort(lgbm_rank.feature_importances_)[::-1]
    # polysq transforms
    polysq_transforms = {}
    polysq_data = {}
    for ntop in [12]:
        nt = min(ntop, Xtr_b.shape[1])
        Xtr_nt = Xtr_b[:, imp_ord[:nt]]; Xv_nt = Xv_b[:, imp_ord[:nt]]
        poly_sq = PolynomialFeatures(degree=2, interaction_only=False, include_bias=False)
        Xtp_sq = poly_sq.fit_transform(Xtr_nt); Xvp_sq = poly_sq.transform(Xv_nt)
        sc_sq = StandardScaler()
        Xtp_sq = sc_sq.fit_transform(Xtp_sq); Xvp_sq = sc_sq.transform(Xvp_sq)
        polysq_transforms[ntop] = (poly_sq, sc_sq)
        polysq_data[ntop] = (Xtp_sq, Xvp_sq)

    # Model zoo
    res = {}
    models_store = {}  # name → (fitted_clf, space_tag)

    def fit_eval(name, clf, Xtr_m, Xv_m):
        space = determine_space(name)
        try:
            clf.fit(Xtr_m, y_train)
            probs = clf.predict_proba(Xv_m)[:, 1]
            t, _ = tune_threshold(probs, y_val)
            preds = (probs >= t).astype(int)
            m = evaluate(y_val, preds, y_prob=probs)
            m["_probs"] = probs; m["_threshold"] = t
            res[name] = m
            models_store[name] = (clf, space)
        except Exception as e:   # a failed candidate is reported, not silently dropped
            print(f"    FAILED {name}: {type(e).__name__}: {e}", flush=True)

    # RBF SVC — keep only winners/runners-up from ablation
    for C in [0.5, 5.0, 10.0, 20.0]:
        fit_eval(f"rbf_C{C}", SVC(kernel="rbf", C=C, gamma="scale",
                                  probability=True, random_state=42), Xtr_b, Xv_b)
    fit_eval("rbf_g0.01_C20.0", SVC(kernel="rbf", C=20.0, gamma=0.01,
                                     probability=True, random_state=42), Xtr_b, Xv_b)
    # LinearSVC
    for C in [0.1, 0.2, 0.5, 1.0]:
        fit_eval(f"lsvm_C{C}", CalibratedClassifierCV(
            LinearSVC(C=C, max_iter=5000, random_state=42), cv=3, method="sigmoid"), Xtr_b, Xv_b)
    # kNN
    for k in [2, 3]:
        fit_eval(f"mhat_k{k}", KNeighborsClassifier(
            n_neighbors=k, weights="distance", metric="manhattan"), Xtr_b, Xv_b)
    fit_eval("knn_k9", KNeighborsClassifier(n_neighbors=9, weights="distance"), Xtr_b, Xv_b)
    # Cost-sensitive LinearSVC (C=0.5 only — winners in fold 1)
    for w in [1.2, 1.5, 2.0]:
        fit_eval(f"lsvm_cw{w}_C0.5", CalibratedClassifierCV(
            LinearSVC(C=0.5, max_iter=5000, class_weight={0: 1.0, 1: w},
                      random_state=42), cv=3, method="sigmoid"), Xtr_b, Xv_b)
    # LightGBM (CPU)
    for num_leaves in [10, 20, 31]:
        for min_data in [5, 10]:
            fit_eval(f"lgbm_nl{num_leaves}_md{min_data}",
                     LGBMClassifier(device_type="cpu", num_leaves=num_leaves,
                                    min_data_in_leaf=min_data, n_estimators=200,
                                    random_state=42, verbose=-1), Xtr_b, Xv_b)
    # CatBoost (depth=6 only — depth=4 never wins)
    for iters in [200, 500]:
        for l2 in [3, 5, 10]:
            fit_eval(f"cat_d6_i{iters}_l2{l2}",
                     CatBoostClassifier(depth=6, iterations=iters,
                                        learning_rate=0.05, l2_leaf_reg=l2,
                                        random_state=42, verbose=0), Xtr_b, Xv_b)
    # Polysq (ntop=12 only, k=[12,15,18] — covers fold 0 winner)
    Xtp_sq, Xvp_sq = polysq_data[12]
    for k in [12, 15, 18]:
        fit_eval(f"polysq12_cos_k{k}", KNeighborsClassifier(
            n_neighbors=k, weights="distance", metric="cosine", algorithm="brute"), Xtp_sq, Xvp_sq)
        fit_eval(f"polysq12_mhat_k{k}", KNeighborsClassifier(
            n_neighbors=k, weights="distance", metric="manhattan"), Xtp_sq, Xvp_sq)

    # Ensembles
    def try_ensemble(ens_name, model_names):
        avail = [n for n in model_names if n in res and "_probs" in res[n]]
        if len(avail) < 2:
            return
        avg_probs = np.mean([res[n]["_probs"] for n in avail], axis=0)
        t, _ = tune_threshold(avg_probs, y_val)
        preds = (avg_probs >= t).astype(int)
        m = evaluate(y_val, preds, y_prob=avg_probs)
        m["_probs"] = avg_probs; m["_threshold"] = t; m["_members"] = avail
        res[ens_name] = m

    try_ensemble("ens_svm_knn",  ["rbf_C5.0", "lsvm_C0.1", "mhat_k2"])
    try_ensemble("ens_rbf_poly", ["rbf_C0.5", "rbf_C5.0", "polysq12_cos_k15"])
    try_ensemble("ens_diverse4", ["rbf_C5.0", "lsvm_C0.1", "lgbm_nl20_md5", "polysq12_cos_k15"])

    ind_names = [n for n in res if not n.startswith("ens_") and "_probs" in res[n]]
    if len(ind_names) >= 3:
        top3 = sorted(ind_names, key=lambda n: res[n]["macro_f1"], reverse=True)[:3]
        try_ensemble("ens_top3", top3)
        top5 = sorted(ind_names, key=lambda n: res[n]["macro_f1"], reverse=True)[:5]
        try_ensemble("ens_top5", top5)
    if len(ind_names) >= 3:
        top5w = sorted(ind_names, key=lambda n: res[n]["macro_f1"], reverse=True)[:5]
        avail_w = [n for n in top5w if n in res and "_probs" in res[n]]
        if len(avail_w) >= 2:
            weights = np.array([res[n]["macro_f1"] for n in avail_w])
            weights = weights / weights.sum()
            wavg = np.sum([w * res[n]["_probs"] for w, n in zip(weights, avail_w)], axis=0)
            t, _ = tune_threshold(wavg, y_val)
            preds = (wavg >= t).astype(int)
            m = evaluate(y_val, preds, y_prob=wavg)
            m["_probs"] = wavg; m["_threshold"] = t
            m["_members"] = avail_w; m["_weights"] = weights.tolist()
            res["ens_top5_weighted"] = m

    # Pre-specified CatBoost variants: ens_cat6 and inner-CV thresholds (variants.py)
    add_variants(res, try_ensemble, Xtr_b, y_train, y_val)
    for n in CAT_NAMES:
        if n in models_store:
            models_store[n + ITHR] = models_store[n]

    # Pick fixed model type
    if FIXED_MODEL_TYPE is None:
        raise RuntimeError("FIXED_MODEL_TYPE is not set. Run train.py to identify the best fixed model.")
    if not res:
        raise RuntimeError(f"No models succeeded in fold {fold_i}")
    if FIXED_MODEL_TYPE not in res:
        available = sorted(res.keys(), key=lambda n: res[n]["macro_f1"], reverse=True)
        raise RuntimeError(f"FIXED_MODEL_TYPE '{FIXED_MODEL_TYPE}' not found in fold {fold_i}. "
                           f"Available (top-5): {available[:5]}")
    best_name = FIXED_MODEL_TYPE
    best = res[best_name]
    best_zoo = max(res, key=lambda n: res[n]["macro_f1"])
    print(f"    Fixed model: {best_name} → f1={best['macro_f1']:.4f}  "
          f"(zoo best: {best_zoo} f1={res[best_zoo]['macro_f1']:.4f})  "
          f"({_t.time()-t0:.0f}s total)", flush=True)

    # Package artifacts
    art = {
        "fold_idx":    fold_i,
        "experiment":  f"fixed_{FIXED_MODEL_TYPE}",
        "winner_name": best_name,
        "val_f1":      best["macro_f1"],
        "val_metrics": {k: v for k, v in best.items() if not k.startswith("_")},
        "threshold":   best["_threshold"],
        "threshold_rule": threshold_rule(),
        # phmmer inference DB: training Cas+ sequences (full strings for deployment)
        # At inference time: score new seq against these, no LOO needed
        "phmmer_db_seqs": train_cas_seqs,
        "phmmer_top_k":   PHMMER_TOP_K,
        # PipeA artifacts
        "pipe_a": {
            "scaler": scA, "vt": vtA,
            "anova": anovaA,   # {"type": "global", "skb": ...}
            "mrmr_idx": mrmr_A,
            "boruta_mask": maskA,
            "n_features_out": int(maskA.sum()),
        },
        # PipeB artifacts
        "pipe_b": {
            "scaler": scB, "vt": vtB,
            "anova": anovaB,   # {"type": "multiblock", "skb_pf": ..., "skb_hmm": ..., ...}
            "mrmr_idx": mrmr_B,
            "boruta_mask": maskB,
            "n_features_out": int(maskB.sum()),
        },
        # Fusion: [PipeA, PipeB[:, pipe_b_keep], phmmer 2f]
        "sc_fuse": sc_fuse,
        "pipe_b_keep": keepB,
        "n_pipe_a": n_A,
        "n_pipe_b": n_B,
        # Poly transforms (for polysq feature spaces)
        "imp_ord": imp_ord,
        "polysq_transforms": polysq_transforms,
    }

    # Winner model artifacts
    if best_name.startswith("ens_") and best_name != "ens_top5_weighted":
        members = best.get("_members", [])
        art["winner_type"] = "ensemble"
        art["ensemble_members"] = members
        art["ensemble_models"]  = {m: models_store[m][0] for m in members if m in models_store}
        art["ensemble_spaces"]  = {m: models_store[m][1] for m in members if m in models_store}
        art["model"] = None
    elif best_name == "ens_top5_weighted":
        members = best.get("_members", [])
        art["winner_type"] = "ensemble_weighted"
        art["ensemble_members"] = members
        art["ensemble_models"]  = {m: models_store[m][0] for m in members if m in models_store}
        art["ensemble_spaces"]  = {m: models_store[m][1] for m in members if m in models_store}
        art["ensemble_weights"] = best.get("_weights")
        art["model"] = None
    else:
        space = models_store.get(best_name, (None, "boruta"))[1]
        art["winner_type"] = "single"
        art["winner_space"] = space
        art["model"] = models_store[best_name][0]

    return art


# ── verification ──────────────────────────────────────────────────────────────

def _apply_pipe(art, X, which):
    """Apply PipeA or PipeB transforms to raw feature matrix X (75,206 features)."""
    cfg = art[which]
    Xp = cfg["scaler"].transform(X)
    Xp = cfg["vt"].transform(Xp)
    anova = cfg["anova"]
    if anova["type"] == "global":
        Xp = anova["skb"].transform(Xp)
    else:  # multiblock
        pf_end  = anova["pf_end"]
        phy_end = anova["phy_end"]
        Xp = np.concatenate([
            anova["skb_pf"].transform(Xp[:, :pf_end]),
            Xp[:, pf_end:phy_end],
            anova["skb_hmm"].transform(Xp[:, phy_end:]),
        ], axis=1)
    Xp = Xp[:, cfg["mrmr_idx"]]
    Xp = Xp[:, cfg["boruta_mask"]]
    return Xp


def _apply_space(art, X_boruta, space):
    """Apply polysq transforms to already-fused Boruta features."""
    if space == "boruta":
        return X_boruta
    imp = art["imp_ord"]
    if space.startswith("polysq_"):
        ntop = int(space.split("_")[1])
        poly_sq, sc_sq = art["polysq_transforms"][ntop]
        nt = min(ntop, X_boruta.shape[1])
        Xp = X_boruta[:, imp[:nt]]
        Xp = poly_sq.transform(Xp)
        Xp = sc_sq.transform(Xp)
        return Xp
    raise ValueError(f"Unknown feature space: {space}")


def verify_fold(art, X_val_raw, y_val, phmmer_val):
    """Re-apply all transforms, run winner model, confirm F1 matches."""
    Xa = _apply_pipe(art, X_val_raw, "pipe_a")
    Xb = _apply_pipe(art, X_val_raw, "pipe_b")
    if keep_of(art) is not None:
        Xb = Xb[:, keep_of(art)]
    pf_v = phmmer_val.astype(np.float64)
    if pf_v.ndim == 1:
        pf_v = pf_v.reshape(-1, 1)
    Xfused = np.concatenate([Xa, Xb, pf_v], axis=1)
    Xfused = art["sc_fuse"].transform(Xfused)

    wtype = art["winner_type"]
    if wtype == "single":
        Xin = _apply_space(art, Xfused, art["winner_space"])
        probs = art["model"].predict_proba(Xin)[:, 1]
    elif wtype in ("ensemble", "ensemble_weighted"):
        members = art["ensemble_members"]
        all_probs = []
        for m in members:
            if m not in art["ensemble_models"]:
                continue
            space = art["ensemble_spaces"][m]
            Xin = _apply_space(art, Xfused, space)
            all_probs.append(art["ensemble_models"][m].predict_proba(Xin)[:, 1])
        if wtype == "ensemble_weighted":
            weights = art.get("ensemble_weights")
            probs = (np.sum([w * p for w, p in zip(weights, all_probs)], axis=0)
                     if weights else np.mean(all_probs, axis=0))
        else:
            probs = np.mean(all_probs, axis=0)
    else:
        raise ValueError(f"Unknown winner_type: {wtype}")

    preds = (probs >= art["threshold"]).astype(int)
    f1 = evaluate(y_val, preds)["macro_f1"]
    assert abs(f1 - art["val_f1"]) < 1e-5, \
        f"Verification FAILED fold {art['fold_idx']}: expected {art['val_f1']:.6f}, got {f1:.6f}"
    print(f"    VERIFIED fold {art['fold_idx']}: F1={f1:.4f}", flush=True)


def threshold_rule():
    """How the fixed model's decision threshold is set (recorded in the artifacts)."""
    if FIXED_MODEL_TYPE and FIXED_MODEL_TYPE.endswith(ITHR):
        return "inner 5-fold CV on the training fold"
    return "fixed 0.5" if FIXED_THRESHOLD is not None else "tuned on the validation fold"


def fold_summary(art):
    vm = art.get("val_metrics", {})
    return {"fold": art["fold_idx"], "winner": art["winner_name"], "f1": round(art["val_f1"], 6),
            "mcc": round(float(vm.get("mcc", np.nan)), 6), "auc": round(float(vm.get("auc_roc", np.nan)), 6),
            "accuracy": round(float(vm.get("accuracy", np.nan)), 6), "threshold": round(art["threshold"], 4)}


# ── main ──────────────────────────────────────────────────────────────────────

def main():
    t0 = time.time()
    global N_PROFEATX   # from the data, as in train.py
    if FIXED_MODEL_TYPE is None:
        raise RuntimeError("Set FIXED_MODEL_TYPE (train.py's recommended fixed model) before running")
    if FIXED_MODEL_TYPE in ("ens_top3", "ens_top5", "ens_top5_weighted"):
        raise RuntimeError(f"{FIXED_MODEL_TYPE}: members are chosen on the validation fold")
    out_dir = "deployment_models/heli_cas"
    os.makedirs(out_dir, exist_ok=True)

    # Load features
    print("Loading features ...", flush=True)
    X_profeatx, y = load_data()
    N_PROFEATX = X_profeatx.shape[1]
    X_physico = np.load("data/physico_features.npy").astype(np.float32)
    X_hmm     = np.load("data/hmm_features.npy").astype(np.float32)
    X = np.concatenate([X_profeatx, X_physico, X_hmm], axis=1)
    print(f"  Features: {X.shape}  (ProFeatX {X_profeatx.shape[1]} + "
          f"Physico {X_physico.shape[1]} + HMM {X_hmm.shape[1]})", flush=True)

    # Load FASTA sequences for phmmer
    fasta_path = "../data/training_set/cas_sequences.fasta"
    print(f"Loading FASTA sequences from {fasta_path}...", flush=True)
    all_seqs = load_fasta_sequences(fasta_path)
    assert len(all_seqs) == X.shape[0], f"FASTA/feature mismatch: {len(all_seqs)} vs {X.shape[0]}"
    print(f"  Loaded {len(all_seqs)} sequences", flush=True)

    # CV splits (same as training)
    splits = get_cv_splits(X, y)

    # Precompute per-fold phmmer scores (all 5 folds)
    print("\nComputing per-fold phmmer Cas-profile scores (LOO approx)...", flush=True)
    phmmer_scores = compute_phmmer_fold_scores(all_seqs, splits, y)

    fold_results = []

    for fold_i, (tr_idx, val_idx) in enumerate(splits):
        fold_path = os.path.join(out_dir, f"fold_{fold_i}.joblib")

        # Resume: skip already-completed folds
        if os.path.exists(fold_path):
            art_ex = joblib.load(fold_path)
            print(f"\n--- Fold {fold_i} (SKIPPED — already saved, F1={art_ex['val_f1']:.4f}) ---")
            if (art_ex.get("winner_name") != FIXED_MODEL_TYPE or art_ex.get("threshold_rule") != threshold_rule()
                    or "pipe_b_keep" not in art_ex):
                raise RuntimeError(f"{fold_path} was made with {art_ex.get('winner_name')} / threshold rule "
                                   f"{art_ex.get('threshold_rule')} / deduplicated fusion: {'pipe_b_keep' in art_ex}: "
                                   f"delete {out_dir}/fold_*.joblib and rerun")
            fold_results.append(fold_summary(art_ex))
            continue

        print(f"\n=== Fold {fold_i} ===", flush=True)
        X_tr, X_val   = X[tr_idx], X[val_idx]
        y_tr, y_val   = y[tr_idx], y[val_idx]
        phmmer_tr  = phmmer_scores[fold_i, tr_idx]
        phmmer_val = phmmer_scores[fold_i, val_idx]

        # phmmer DB for this fold = training Cas+ sequences (for deployment inference)
        y_tr_fold = y[tr_idx]
        train_cas_seqs = [all_seqs[gi] for gi in tr_idx[y_tr_fold == 1]]

        art = run_fold_save(fold_i, X_tr, y_tr, X_val, y_val,
                            phmmer_tr, phmmer_val, train_cas_seqs)

        # Save
        joblib.dump(art, fold_path, compress=3)
        size_kb = os.path.getsize(fold_path) / 1024
        print(f"  Saved: fold_{fold_i}.joblib ({size_kb:.0f} KB)", flush=True)

        # Verify immediately
        art_loaded = joblib.load(fold_path)
        verify_fold(art_loaded, X_val, y_val, phmmer_val)

        fold_results.append(fold_summary(art))

    elapsed = time.time() - t0
    f1_vals = [r["f1"] for r in fold_results]
    print(f"\nAll 5 folds done ({FIXED_MODEL_TYPE}, threshold: {threshold_rule()}; per fold "
          + " ".join(f"{r['threshold']:.2f}" for r in fold_results) + ").  "
          f"elapsed={elapsed:.0f}s", flush=True)
    cv = {}
    for k, lab in (("f1", "macro-F1"), ("mcc", "MCC"), ("auc", "AUC"), ("accuracy", "accuracy")):
        v = np.array([r[k] for r in fold_results], dtype=float)
        cv[k] = {"mean": round(float(v.mean()), 6), "sd": round(float(v.std(ddof=1)), 6),
                 "per_fold": [round(float(x), 6) for x in v]}
        print(f"  {lab:9s} {v.mean():.4f} ± {v.std(ddof=1):.4f} (sample SD)   per fold: "
              + "  ".join(f"{x:.4f}" for x in v), flush=True)

    # metadata.json
    meta = {
        "pipeline":         "heli_cas",
        "experiment":       f"fixed_{FIXED_MODEL_TYPE}",
        "fixed_model_type": FIXED_MODEL_TYPE,
        "description":      (f"ProFeatX({N_PROFEATX}) + Physicochemical({N_PHYSICO}) + HMM-domain({N_HMM}) + "
                             f"phmmer-2f(2) = {N_PROFEATX + N_PHYSICO + N_HMM + 2} features; "
                             f"dual-pipeline mRMR k={STAGE2_K}; "
                             f"fixed model type: {FIXED_MODEL_TYPE} across all 5 folds"),
        "threshold_rule":   threshold_rule(),
        "n_folds":          5,
        "cv":               "StratifiedKFold(n_splits=5, shuffle=True, random_state=42)",
        "overall_f1_mean":  round(float(np.mean(f1_vals)), 6),
        "overall_f1_std":   round(float(np.std(f1_vals, ddof=1)), 6),
        "cv_metrics":       cv,
        "feature_config": {
            "n_profeatx":   N_PROFEATX,
            "n_physico":    N_PHYSICO,
            "n_hmm":        N_HMM,
            "n_phmmer_2f":  2,
            "stage1_k_global":   STAGE1_K,
            "stage1_k_profeatx": STAGE1_K_PROFEATX,
            "stage1_k_hmm":      STAGE1_K_HMM,
            "stage2_k_mrmr":     STAGE2_K,
            "boruta_iter":       BORUTA_ITER,
        },
        "folds":     fold_results,
        "created":   time.strftime("%Y-%m-%d"),
        "elapsed_sec": round(elapsed, 1),
    }
    with open(os.path.join(out_dir, "metadata.json"), "w") as f:
        json.dump(meta, f, indent=2)
    print(f"Wrote metadata.json  (mean_F1={meta['overall_f1_mean']:.4f})", flush=True)
    print(f"Output: {os.path.abspath(out_dir)}/", flush=True)


if __name__ == "__main__":
    main()
