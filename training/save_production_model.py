"""
Reduce the fold artifacts of save_deployment.py to compact ones that take only the selected features.

  cd training && python save_production_model.py

Every selection step after StandardScaler only picks columns, so the chain
  (n, 75206) -> StandardScaler -> VarianceThreshold -> ANOVA -> mRMR -> Boruta
equals picking the final columns and scaling them with their own mean and scale. This script traces
those columns, stores their names and scaling parameters, and checks that fold 0 gives the same
probabilities as the full model on the training data (tolerance 1e-6).

Output: deployment_models/heli_cas/production_model_multifeature/{fold_0..4.joblib, metadata.json,
all_feature_names.json}; finalize_model.py turns this folder into model/.
"""

import os, sys, json
import numpy as np
import joblib
from pathlib import Path


# ── Paths ─────────────────────────────────────────────────────────────────────
AUTO        = Path(__file__).resolve().parent
FULL_DIR    = AUTO / "deployment_models" / "heli_cas"
OUT_DIR     = FULL_DIR / "production_model_multifeature"
DATA_DIR    = AUTO / "data"
TRAIN_TSV   = AUTO / "features" / "cas_sequences_combined_features.tsv"

OUT_DIR.mkdir(parents=True, exist_ok=True)

# ── Build the complete feature name list ─────────────────────────────────────

print("Building the feature name list...")

# 1. ProFeatX/iFeature column names from training TSV header
print(f"  Reading training TSV header: {TRAIN_TSV}")
with open(TRAIN_TSV) as f:
    header = f.readline().rstrip("\n").split("\t")
profeatx_cols = [c for c in header if c != "name"]  # drop 'name'
N_PF = np.load(DATA_DIR / "features.npy", mmap_mode="r").shape[1]
assert len(profeatx_cols) == N_PF, f"Expected {N_PF} ProFeatX cols, got {len(profeatx_cols)}"
print(f"  ProFeatX/iFeature: {len(profeatx_cols)} columns")

# 2. Physicochemical column names (14, fixed order matching compute_physicochemical.py)
physico_cols = [
    "physico_length",               "physico_molecular_weight",
    "physico_isoelectric_point",    "physico_gravy",
    "physico_instability_index",    "physico_aromaticity",
    "physico_helix_fraction",       "physico_turn_fraction",
    "physico_sheet_fraction",       "physico_charge_pH7",
    "physico_extinction_reduced",   "physico_extinction_oxidized",
    "physico_molar_extinction_ratio", "physico_avg_residue_weight",
]
assert len(physico_cols) == 14

# 3. HMM column names (5387 = 1794×3 + 5)
with open(DATA_DIR / "hmm_family_ids.txt") as f:
    fids = [line.strip() for line in f if line.strip()]
assert len(fids) == 1794, f"Expected 1794 HMM families, got {len(fids)}"
hmm_cols = (
    [f"hmm_presence_{fid}" for fid in fids] +
    [f"hmm_loge_{fid}"     for fid in fids] +
    [f"hmm_score_{fid}"    for fid in fids] +
    ["hmm_total_hits", "hmm_unique_families", "hmm_coverage",
     "hmm_cas_specificity_score", "hmm_log10_cas_best_evalue"]
)
assert len(hmm_cols) == 5387, f"Expected 5387 HMM cols, got {len(hmm_cols)}"

all_names = profeatx_cols + physico_cols + hmm_cols
assert len(all_names) == N_PF + 14 + 5387, f"Expected {N_PF + 14 + 5387}, got {len(all_names)}"
print(f"  Total: {len(all_names)} feature names")


# ── Tracing function ───────────────────────────────────────────────────────────

def trace_pipe(cfg, all_names):
    """
    Trace which original columns survive a pipeline's full chain
    (VT → ANOVA → mRMR → Boruta) and return feature names + scaling params.

    Returns
    -------
    feature_names : list[str]  — feature name for each Boruta-surviving feature
    orig_indices  : ndarray    — original column index for each feature
    means         : ndarray    — scaler mean for each feature
    scales        : ndarray    — scaler scale for each feature
    """
    vt_support = cfg["vt"].get_support()            # bool (n_features,)
    post_vt_to_orig = np.where(vt_support)[0]       # post_vt_to_orig[i] = original col index
    n_post_vt = len(post_vt_to_orig)

    an = cfg["anova"]

    if an["type"] == "global":
        anova_support = an["skb"].get_support()     # bool (n_post_vt,)
        post_anova_post_vt = np.where(anova_support)[0]  # post-VT indices

    else:  # multiblock
        pfe = an["pf_end"]     # positional cut in post-VT space
        pye = an["phy_end"]    # positional cut in post-VT space

        # PF block (ANOVA-filtered)
        pf_support = an["skb_pf"].get_support()           # bool (pfe,)
        pf_post_vt  = np.where(pf_support)[0]             # post-VT indices within 0..pfe-1

        # Phy block (passthrough — no ANOVA)
        phy_post_vt = np.arange(pfe, pye)

        # HMM block (ANOVA-filtered)
        hmm_support = an["skb_hmm"].get_support()         # bool (n_post_vt - pye,)
        hmm_post_vt = pye + np.where(hmm_support)[0]     # post-VT indices within pye..end

        post_anova_post_vt = np.concatenate([pf_post_vt, phy_post_vt, hmm_post_vt])

    # mRMR: index selection into post-ANOVA
    mrmr_idx = np.array(cfg["mrmr_idx"])
    post_mrmr_post_vt = post_anova_post_vt[mrmr_idx]

    # Boruta: mask selection into post-mRMR
    boruta_mask = cfg["boruta_mask"]                    # bool (len(mrmr_idx),)
    boruta_idx  = np.where(boruta_mask)[0]
    final_post_vt = post_mrmr_post_vt[boruta_idx]

    # Map post-VT indices → original indices
    orig_indices = post_vt_to_orig[final_post_vt]

    # Get feature names and scaling parameters
    feature_names = [all_names[i] for i in orig_indices]
    scaler = cfg["scaler"]
    means  = scaler.mean_[orig_indices]
    scales = scaler.scale_[orig_indices]

    return feature_names, orig_indices, means, scales


# ── Process each fold ─────────────────────────────────────────────────────────

print("\nProcessing 5 folds...")
all_folds_meta = []
union_features = set()

for fold_idx in range(5):
    src_path = FULL_DIR / f"fold_{fold_idx}.joblib"
    print(f"\n  Fold {fold_idx}: {src_path.name}")

    art = joblib.load(src_path)

    # Trace PipeA
    names_a, orig_a, means_a, scales_a = trace_pipe(art["pipe_a"], all_names)
    # Trace PipeB
    names_b, orig_b, means_b, scales_b = trace_pipe(art["pipe_b"], all_names)
    if art.get("pipe_b_keep") is not None:          # fused set holds each feature once
        k = np.asarray(art["pipe_b_keep"])
        names_b = [nm for nm, kk in zip(names_b, k) if kk]
        orig_b, means_b, scales_b = orig_b[k], means_b[k], scales_b[k]

    print(f"    PipeA: {len(names_a)} Boruta features")
    print(f"    PipeB: {len(names_b)} Boruta features")
    union_features.update(names_a)
    union_features.update(names_b)

    # Build production artifact
    prod_art = {
        # PipeA compact transforms
        "pipe_a_feature_names": names_a,
        "pipe_a_orig_indices":  orig_a,
        "pipe_a_scaler_mean":   means_a.astype(np.float64),
        "pipe_a_scaler_scale":  scales_a.astype(np.float64),

        # PipeB compact transforms
        "pipe_b_feature_names": names_b,
        "pipe_b_orig_indices":  orig_b,
        "pipe_b_scaler_mean":   means_b.astype(np.float64),
        "pipe_b_scaler_scale":  scales_b.astype(np.float64),

        # Fusion / prediction (carried over unchanged)
        "sc_fuse":          art["sc_fuse"],
        "winner_type":      art["winner_type"],
        "threshold":        art["threshold"],
        "imp_ord":          art["imp_ord"],
        "polysq_transforms": art.get("polysq_transforms"),

        # phmmer
        "phmmer_db_seqs":   art["phmmer_db_seqs"],
        "phmmer_top_k":     art["phmmer_top_k"],

        # Classifier
        "model":            art.get("model"),
        "winner_name":      art.get("winner_name"),
        "winner_space":     art.get("winner_space", "boruta"),
        "ensemble_members": art.get("ensemble_members"),
        "ensemble_models":  art.get("ensemble_models"),
        "ensemble_spaces":  art.get("ensemble_spaces"),

        # Metadata
        "fold_idx":  fold_idx,
        "val_f1":    art.get("val_f1"),
        "experiment": art.get("experiment"),
        "n_pipe_a":  len(names_a),
        "n_pipe_b":  len(names_b),
    }

    out_path = OUT_DIR / f"fold_{fold_idx}.joblib"
    joblib.dump(prod_art, out_path)
    print(f"    Saved: {out_path}")

    all_folds_meta.append({
        "fold": fold_idx,
        "val_f1": float(art.get("val_f1", 0)),
        "threshold": float(art["threshold"]),
        "winner_type": art["winner_type"],
        "winner_name": art.get("winner_name", ""),
        "pipe_a_n_features": len(names_a),
        "pipe_b_n_features": len(names_b),
        "pipe_a_feature_names": names_a,
        "pipe_b_feature_names": names_b,
    })

# Save union feature list
union_sorted = sorted(union_features)
print(f"\nTotal unique features needed (union across folds): {len(union_sorted)}")
with open(OUT_DIR / "all_feature_names.json", "w") as f:
    json.dump({"n_features": len(union_sorted), "feature_names": union_sorted}, f, indent=2)

# Save metadata
with open(OUT_DIR / "metadata.json", "w") as f:
    json.dump({
        "description": f"Production model: compact artifacts for {len(union_sorted)}-feature inference (union over folds; no full feature vector needed)",
        "source_model": "heli_cas (deployment_models/heli_cas)",
        "val_macro_f1_mean": float(np.mean([m["val_f1"] for m in all_folds_meta])),
        "val_macro_f1_std":  float(np.std([m["val_f1"] for m in all_folds_meta], ddof=1)),   # sample SD, as in train.py
        "n_union_features": len(union_sorted),
        "feature_blocks": {
            "profeatx_ifeature": "column names from training TSV header",
            "physicochemical": "physico_* prefix, 14 features",
            "hmm": "hmm_presence/loge/score/{family_id} + 5 global",
        },
        "folds": all_folds_meta,
    }, f, indent=2)

print(f"Metadata written: {OUT_DIR / 'metadata.json'}")


# ── Verification: compare original vs production predictions ──────────────────

print("\n" + "="*60)
print("VERIFICATION: comparing original vs production predictions")
print("="*60)

# Load training data
print("Loading training data...")
X_pf  = np.load(DATA_DIR / "features.npy").astype(np.float64)       # (330, 69805)
X_phy = np.load(DATA_DIR / "physico_features.npy").astype(np.float64) # (330, 14)
X_hmm = np.load(DATA_DIR / "hmm_features.npy").astype(np.float64)    # (330, 5387)
X_full = np.concatenate([X_pf, X_phy, X_hmm], axis=1)               # (330, 75206)
print(f"  X_full shape: {X_full.shape}")

# Build features dict from the full data
# Map feature name → column index in X_full using all_names
name2idx_full = {name: i for i, name in enumerate(all_names)}
print(f"  Feature name→index map built ({len(name2idx_full)} entries)")

# Original predict (fold 0 only, for speed)
from predict_full_model import load_fold as load_fold_full, predict as predict_full

# Use a dummy phmmer (zeros) so we're testing the pipeline only
phmmer_zero = np.zeros((X_full.shape[0], 2))

print("\nRunning full deployment-pipeline fold_0 prediction...")
art_full = load_fold_full(str(FULL_DIR / "fold_0.joblib"))
probs_full, preds_full = predict_full(art_full, X_full, phmmer_feats=phmmer_zero)
print(f"  Original probs[:5]: {probs_full[:5].round(6)}")

# Production predict (fold 0)
prod_art_0 = joblib.load(OUT_DIR / "fold_0.joblib")

def predict_production_fold(art, name2idx_full, X_full, phmmer_feats):
    """Run production prediction for one fold."""
    # PipeA
    names_a = art["pipe_a_feature_names"]
    idx_a   = [name2idx_full[n] for n in names_a]
    Xa = X_full[:, idx_a]
    Xa = (Xa - art["pipe_a_scaler_mean"]) / art["pipe_a_scaler_scale"]

    # PipeB
    names_b = art["pipe_b_feature_names"]
    idx_b   = [name2idx_full[n] for n in names_b]
    Xb = X_full[:, idx_b]
    Xb = (Xb - art["pipe_b_scaler_mean"]) / art["pipe_b_scaler_scale"]

    # phmmer
    pf = np.asarray(phmmer_feats, dtype=np.float64)

    # Fuse
    Xfused = np.concatenate([Xa, Xb, pf], axis=1)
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
            imp   = art["imp_ord"]
            if space == "boruta":
                Xin = Xfused
            elif space.startswith("polysq_"):
                ntop = int(space.split("_")[1])
                poly_sq, sc_sq = art["polysq_transforms"][ntop]
                nt = min(ntop, Xfused.shape[1])
                Xin = sc_sq.transform(poly_sq.transform(Xfused[:, imp[:nt]]))
            else:
                raise ValueError(f"Unknown space: {space}")
            all_p.append(art["ensemble_models"][m].predict_proba(Xin)[:, 1])
        probs = np.mean(all_p, axis=0)
    else:
        space = art.get("winner_space", "boruta")
        imp   = art["imp_ord"]
        if space == "boruta":
            Xin = Xfused
        elif space.startswith("polysq_"):
            ntop = int(space.split("_")[1])
            poly_sq, sc_sq = art["polysq_transforms"][ntop]
            nt = min(ntop, Xfused.shape[1])
            Xin = sc_sq.transform(poly_sq.transform(Xfused[:, imp[:nt]]))
        else:
            raise ValueError(f"Unknown space: {space}")
        m = art["model"]
        if hasattr(m, "predict_proba"):
            probs = m.predict_proba(Xin)[:, 1]
        elif hasattr(m, "decision_function"):
            probs = 1.0 / (1.0 + np.exp(-m.decision_function(Xin)))
        else:
            probs = m.predict(Xin).astype(float)

    preds = (probs >= threshold).astype(int)
    return probs, preds

print("Running production fold_0 prediction...")
probs_prod, preds_prod = predict_production_fold(prod_art_0, name2idx_full, X_full, phmmer_zero)
print(f"  Production probs[:5]: {probs_prod[:5].round(6)}")

# Compare
max_diff = np.max(np.abs(probs_full - probs_prod))
all_preds_match = np.all(preds_full == preds_prod)
print(f"\n  Max probability difference: {max_diff:.2e}")
print(f"  All predictions match: {all_preds_match}")

if max_diff < 1e-6 and all_preds_match:
    print("\n  PASS: Production model is numerically equivalent to the full deployment pipeline")
else:
    print(f"\n  FAIL: Mismatch detected (max_diff={max_diff:.2e}, preds_match={all_preds_match})")
    print("  Check the tracing algorithm for errors.")

print(f"\nDone. Production model saved to: {OUT_DIR}")
