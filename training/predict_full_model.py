"""
Prediction with the full fold artifacts of save_deployment.py (input: all 75,206 features).
Used by save_production_model.py to check the reduced model; for predictions use model/predict.py.

    X = np.concatenate([X_profeatx, X_physico, X_hmm], axis=1)     # (n, 69805 + 14 + 5387)
    probs, preds = predict_majority("deployment_models/heli_cas", X, query_seqs=[(name, seq), ...])
"""

import os
import sys
import numpy as np
import joblib


# ─── phmmer feature computation ───────────────────────────────────────────────

def _compute_phmmer(query_seqs, db_seqs, top_k=5):
    """
    Compute 2 phmmer features per query: max_bitscore and sum_top{k}_bitscore
    vs a database of Cas+ training sequences.

    Parameters
    ----------
    query_seqs : list of (name, seq) tuples
    db_seqs    : list of plain sequence strings (from art["phmmer_db_seqs"])
    top_k      : int — number of top hits to sum

    Returns
    -------
    feat : ndarray (n, 2) — [max_bitscore, sum_top_k_bitscore]

    Requires pyhmmer.
    """
    import pyhmmer
    alph = pyhmmer.easel.Alphabet.amino()

    q_list = [pyhmmer.easel.TextSequence(name=n.encode(), sequence=s).digitize(alph)
              for n, s in query_seqs]
    db_list = [pyhmmer.easel.TextSequence(name=f"db{k}".encode(),
                                           sequence=s).digitize(alph)
               for k, s in enumerate(db_seqs)]

    feat = np.zeros((len(query_seqs), 2))
    q_idx = {n: i for i, (n, _) in enumerate(query_seqs)}

    for hits in pyhmmer.hmmer.phmmer(iter(q_list), db_list, E=1000.0, cpus=4):
        qn = hits.query.name
        if isinstance(qn, bytes):
            qn = qn.decode()
        qi = q_idx.get(qn, -1)
        if qi < 0:
            continue
        rep = list(hits.reported)
        if not rep:
            continue
        scores = sorted([h.score for h in rep], reverse=True)
        feat[qi, 0] = scores[0]
        feat[qi, 1] = sum(scores[:top_k])
    return feat


# ─── pipeline transforms ──────────────────────────────────────────────────────

def _apply_pipe(cfg, X):
    """Apply one pipeline (PipeA or PipeB): scaler → VT → ANOVA → mRMR → Boruta."""
    Xp = cfg["scaler"].transform(X)
    Xp = cfg["vt"].transform(Xp)
    an = cfg["anova"]
    if an["type"] == "global":
        Xp = an["skb"].transform(Xp)
    else:  # multiblock
        pfe = an["pf_end"]
        pye = an["phy_end"]
        Xp = np.concatenate([
            an["skb_pf"].transform(Xp[:, :pfe]),
            Xp[:, pfe:pye],
            an["skb_hmm"].transform(Xp[:, pye:]),
        ], axis=1)
    Xp = Xp[:, cfg["mrmr_idx"]]
    Xp = Xp[:, cfg["boruta_mask"]]
    return Xp


def _get_xin(art, Xfused, space):
    """Apply feature space transforms to fused Boruta features."""
    imp = art["imp_ord"]
    if space == "boruta":
        return Xfused
    if space.startswith("polysq_"):
        ntop = int(space.split("_")[1])
        poly_sq, sc_sq = art["polysq_transforms"][ntop]
        nt = min(ntop, Xfused.shape[1])
        Xp = Xfused[:, imp[:nt]]
        return sc_sq.transform(poly_sq.transform(Xp))
    raise ValueError(f"Unknown feature space: {space}")


# ─── loading ──────────────────────────────────────────────────────────────────

def load_fold(path):
    """Load serialised artifacts for one CV fold."""
    return joblib.load(path)


def load_all_folds(folder):
    """Load all 5 fold artifacts from the deployment subfolder."""
    folds = []
    for i in range(5):
        p = os.path.join(folder, f"fold_{i}.joblib")
        if not os.path.exists(p):
            raise FileNotFoundError(f"Missing: {p}")
        folds.append(load_fold(p))
    return folds


# ─── prediction ───────────────────────────────────────────────────────────────

def predict(art, X_new, query_seqs=None, phmmer_feats=None):
    """
    Predict Cas probability for new samples using one fold's artifacts.

    Parameters
    ----------
    art          : dict       — loaded from fold_N.joblib
    X_new        : ndarray (n, 75206) — concatenated [ProFeatX(69805), Physico(14), HMM(5387)]
    query_seqs   : list of (name, seq) tuples — raw sequences for phmmer computation.
                   Required if phmmer_feats is None.
    phmmer_feats : ndarray (n, 2) — pre-computed [max_bitscore, sum_top5_bitscore].
                   If provided, query_seqs is ignored.

    Returns
    -------
    probs : ndarray (n,)  — Cas probability scores [0, 1]
    preds : ndarray (n,)  — binary predictions (1 = Cas, 0 = non-Cas)
    """
    X_new = np.asarray(X_new, dtype=np.float64)
    n = X_new.shape[0]

    # Compute or validate phmmer features
    if phmmer_feats is not None:
        pf = np.asarray(phmmer_feats, dtype=np.float64)
        if pf.shape != (n, 2):
            raise ValueError(f"phmmer_feats must be (n, 2), got {pf.shape}")
    elif query_seqs is not None:
        if len(query_seqs) != n:
            raise ValueError(f"query_seqs length ({len(query_seqs)}) != X_new rows ({n})")
        db_seqs = art["phmmer_db_seqs"]
        top_k   = art["phmmer_top_k"]
        pf = _compute_phmmer(query_seqs, db_seqs, top_k=top_k)
    else:
        raise ValueError("Provide either query_seqs (raw FASTA sequences) "
                         "or phmmer_feats (pre-computed 2-column array).")

    # Apply dual pipeline
    Xa = _apply_pipe(art["pipe_a"], X_new)
    Xb = _apply_pipe(art["pipe_b"], X_new)
    if art.get("pipe_b_keep") is not None:   # PipeB features PipeA did not select
        Xb = Xb[:, art["pipe_b_keep"]]

    # Fuse + phmmer features
    Xfused = np.concatenate([Xa, Xb, pf], axis=1)
    Xfused = art["sc_fuse"].transform(Xfused)

    # Predict
    wtype = art["winner_type"]
    threshold = art["threshold"]

    if wtype == "ensemble":
        all_probs = []
        for m in art["ensemble_members"]:
            if m not in art["ensemble_models"]:
                continue
            space = art["ensemble_spaces"][m]
            Xin = _get_xin(art, Xfused, space)
            all_probs.append(art["ensemble_models"][m].predict_proba(Xin)[:, 1])
        probs = np.mean(all_probs, axis=0)

    else:
        space = art.get("winner_space", "boruta")
        Xin   = _get_xin(art, Xfused, space)
        m     = art["model"]
        if hasattr(m, "predict_proba"):
            probs = m.predict_proba(Xin)[:, 1]
        elif hasattr(m, "decision_function"):
            probs = 1.0 / (1.0 + np.exp(-m.decision_function(Xin)))
        else:
            probs = m.predict(Xin).astype(float)

    preds = (probs >= threshold).astype(int)
    return probs, preds


def predict_majority(folder, X_new, query_seqs=None, phmmer_feats=None):
    """
    Predict using majority vote across all 5 CV folds.

    Parameters
    ----------
    folder       : str        — path to deployment_models/heli_cas/
    X_new        : ndarray (n, 75206)
    query_seqs   : list of (name, seq) tuples  — for phmmer (required if phmmer_feats is None)
    phmmer_feats : ndarray (n, 2) — pre-computed phmmer features (fold-agnostic approximation)

    Returns
    -------
    avg_probs : ndarray (n,)  — mean probability across folds
    preds     : ndarray (n,)  — majority-vote binary predictions (>=3/5 folds)

    Note: phmmer features are fold-specific at training time (LOO approximation), but
    at inference time a single phmmer run against all training Cas+ is used per fold.
    The fold-specific training Cas+ DB (art["phmmer_db_seqs"]) handles this correctly.
    """
    X_new = np.asarray(X_new, dtype=np.float64)
    folds = load_all_folds(folder)

    all_probs = []
    all_preds = []
    for art in folds:
        p, d = predict(art, X_new, query_seqs=query_seqs, phmmer_feats=phmmer_feats)
        all_probs.append(p)
        all_preds.append(d)

    avg_probs = np.mean(all_probs, axis=0)
    votes     = np.sum(all_preds, axis=0)
    preds     = (votes >= 3).astype(int)   # majority of 5
    return avg_probs, preds


# ─── CLI convenience ──────────────────────────────────────────────────────────

if __name__ == "__main__":
    import json
    folder = os.path.dirname(os.path.abspath(__file__))

    with open(os.path.join(folder, "metadata.json")) as f:
        meta = json.load(f)

    print(f"Pipeline : {meta['pipeline']}")
    print(f"Exp      : {meta['experiment']}")
    print(f"Mean F1  : {meta['overall_f1_mean']:.4f} \u00b1 {meta['overall_f1_std']:.4f}")
    print(f"Features : {meta['description']}")
    print(f"\nPer-fold winners:")
    for fold in meta["folds"]:
        print(f"  Fold {fold['fold']}: {fold['winner']:30s}  F1={fold['f1']:.4f}  "
              f"threshold={fold['threshold']}")
    print(f"\nUsage:")
    print(f"  from predict_full_model import load_fold, predict, predict_majority")
    print(f"  X_new shape: (n, 75206)  — [ProFeatX(69805) | Physico(14) | HMM(5387)]")
    print(f"  query_seqs : list of (name, seq) tuples for phmmer")
