"""
predict.py: prediction with the five HELI-Cas fold models from the selected features.

Each fold model needs only the features that survived selection in its training fold
(109 different features over the five folds, listed in all_feature_names.json) plus the two
phmmer features, which are computed here from the query sequences.

    from predict import predict_majority
    features   = {"PSSMAC_10T": np.array([...]), ...}     # {name: array(n,)}
    query_seqs = [("seq1", "MKT..."), ...]                # for phmmer
    probs, preds = predict_majority(model_folder, features, query_seqs=query_seqs)

app/predict_from_fasta.py computes the features from a FASTA file and calls this module.
"""

import os
import sys
import numpy as np
import joblib


# ─── phmmer ───────────────────────────────────────────────────────────────────

def _compute_phmmer(query_seqs, db_seqs, top_k=5):
    """Compute phmmer features: [max_bitscore, sum_top_k_bitscore] vs Cas+ DB."""
    import pyhmmer
    alph = pyhmmer.easel.Alphabet.amino()
    q_list = [pyhmmer.easel.TextSequence(name=n.encode(), sequence=s).digitize(alph)
              for n, s in query_seqs]
    db_list = [pyhmmer.easel.TextSequence(name=f"db{k}".encode(),
                                           sequence=s).digitize(alph)
               for k, s in enumerate(db_seqs)]
    feat    = np.zeros((len(query_seqs), 2))
    q_idx   = {n: i for i, (n, _) in enumerate(query_seqs)}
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


# ─── feature space helpers ────────────────────────────────────────────────────

def _get_xin(art, Xfused, space):
    """Apply feature space transform to fused Boruta features."""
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
    """Load one production fold artifact."""
    return joblib.load(path)


def load_all_folds(folder):
    """Load all 5 production fold artifacts."""
    folds = []
    for i in range(5):
        p = os.path.join(folder, f"fold_{i}.joblib")
        if not os.path.exists(p):
            raise FileNotFoundError(f"Missing: {p}")
        folds.append(load_fold(p))
    return folds


# ─── prediction ───────────────────────────────────────────────────────────────

def predict(art, features, query_seqs=None, phmmer_feats=None):
    """
    Predict Cas probability using one production fold artifact.

    Parameters
    ----------
    art          : dict        — loaded from fold_N.joblib (production model)
    features     : dict        — {feature_name: np.ndarray(n,)} for all required names
    query_seqs   : list        — [(name, seq), ...] for phmmer computation
    phmmer_feats : ndarray (n, 2) — pre-computed phmmer features (skips pyhmmer)

    Returns
    -------
    probs : ndarray (n,)  — Cas probability [0, 1]
    preds : ndarray (n,)  — binary predictions (1 = Cas, 0 = non-Cas)
    """
    # Determine n from features
    first_val = next(iter(features.values()))
    n = len(first_val)

    # PipeA: select and scale
    names_a = art["pipe_a_feature_names"]
    Xa = np.column_stack([
        np.asarray(features[nm], dtype=np.float64) for nm in names_a
    ])                                                   # (n, n_a)
    Xa = (Xa - art["pipe_a_scaler_mean"]) / art["pipe_a_scaler_scale"]

    # PipeB: select and scale
    names_b = art["pipe_b_feature_names"]
    Xb = np.column_stack([
        np.asarray(features[nm], dtype=np.float64) for nm in names_b
    ])                                                   # (n, n_b)
    Xb = (Xb - art["pipe_b_scaler_mean"]) / art["pipe_b_scaler_scale"]

    # phmmer features
    if phmmer_feats is not None:
        pf = np.asarray(phmmer_feats, dtype=np.float64)
        if pf.shape != (n, 2):
            raise ValueError(f"phmmer_feats must be (n, 2), got {pf.shape}")
    elif query_seqs is not None:
        if len(query_seqs) != n:
            raise ValueError(f"query_seqs length ({len(query_seqs)}) != n ({n})")
        pf = _compute_phmmer(query_seqs, art["phmmer_db_seqs"], art["phmmer_top_k"])
    else:
        raise ValueError("Provide either query_seqs or phmmer_feats.")

    # Fuse + sc_fuse
    Xfused = np.concatenate([Xa, Xb, pf], axis=1)       # (n, n_a + n_b + 2)
    Xfused = art["sc_fuse"].transform(Xfused)

    # Predict
    wtype     = art["winner_type"]
    threshold = art["threshold"]

    if wtype == "ensemble":
        all_p = []
        for m in art["ensemble_members"]:
            if m not in art["ensemble_models"]:
                continue
            space = art["ensemble_spaces"][m]
            Xin   = _get_xin(art, Xfused, space)
            all_p.append(art["ensemble_models"][m].predict_proba(Xin)[:, 1])
        probs = np.mean(all_p, axis=0)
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


def predict_majority(folder, features, query_seqs=None, phmmer_feats=None):
    """
    Majority vote across all 5 folds.

    Parameters
    ----------
    folder       : str   — path to the model folder
    features     : dict  — {feature_name: np.ndarray(n,)}
    query_seqs   : list  — [(name, seq), ...] for phmmer (fold-specific DB used)
    phmmer_feats : ndarray (n, 2) — pre-computed phmmer (fold-agnostic approximation)

    Returns
    -------
    avg_probs : ndarray (n,)  — mean probability across folds
    preds     : ndarray (n,)  — majority-vote predictions (>=3/5 folds)
    """
    folds = load_all_folds(folder)
    all_probs, all_preds = [], []
    for art in folds:
        p, d = predict(art, features, query_seqs=query_seqs, phmmer_feats=phmmer_feats)
        all_probs.append(p)
        all_preds.append(d)
    avg_probs = np.mean(all_probs, axis=0)
    votes     = np.sum(all_preds, axis=0)
    preds     = (votes >= 3).astype(int)
    return avg_probs, preds


# ─── CLI ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import json
    folder = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(folder, "metadata.json")) as f:
        meta = json.load(f)
    print(f"Model      : {meta.get('source_model', 'production_model_multifeature')}")
    print(f"Mean F1    : {meta['val_macro_f1_mean']:.4f} \u00b1 {meta['val_macro_f1_std']:.4f}")
    print(f"Union feats: {meta['n_union_features']} (required across all 5 folds)")
    print(f"\nPer-fold summary:")
    for fold in meta["folds"]:
        print(f"  Fold {fold['fold']}: PipeA={fold['pipe_a_n_features']} PipeB={fold['pipe_b_n_features']} "
              f"F1={fold['val_f1']:.4f}  threshold={fold['threshold']}")
    with open(os.path.join(folder, "all_feature_names.json")) as f:
        feat_names = json.load(f)
    print(f"\nRequired feature names ({feat_names['n_features']} total):")
    for nm in feat_names["feature_names"]:
        print(f"  {nm}")
