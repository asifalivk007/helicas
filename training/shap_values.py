"""
Out-of-fold SHAP values of the deployed HELI-Cas model (one CatBoost per fold).

  python training/shap_values.py --out training/results/shap

Each training protein is explained by the fold model that held it out, on the fused, standardized
features that model sees. The script re-applies the saved fold artifacts of save_deployment.py with
the training code's own transforms and checks the probabilities against the out-of-fold predictions.

Output: shap_oof.tsv (long: fold, idx, id, label, prob, feature, value, shap) and
shap_summary.tsv (feature, folds using it, mean |SHAP| over the proteins of those folds).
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
ap = argparse.ArgumentParser()
ap.add_argument("--out", required=True)
ap.add_argument("--model", default=str(AUTO / "deployment_models" / "heli_cas"),
                help="folder with the full fold artifacts (fold_*.joblib) of save_deployment.py")
ap.add_argument("--meta", default=None, help="model metadata.json with per-fold feature names "
                "(default: <repo>/model/metadata.json)")
a = ap.parse_args()
out = Path(a.out).resolve(); out.mkdir(parents=True, exist_ok=True)
meta_path = Path(a.meta) if a.meta else AUTO.parent / "model" / "metadata.json"

os.chdir(AUTO)                                   # the training modules use relative data paths
sys.path.insert(0, str(AUTO))
import joblib  # noqa: E402
from catboost import Pool  # noqa: E402
from prepare import load_data, get_cv_splits  # noqa: E402
from save_deployment import (_apply_pipe, compute_phmmer_fold_scores,  # noqa: E402
                                load_fasta_sequences)
from fusion import keep_of  # noqa: E402

t0 = time.time()
Xp, y = load_data()
X = np.concatenate([Xp, np.load("data/physico_features.npy").astype(np.float32),
                    np.load("data/hmm_features.npy").astype(np.float32)], axis=1)
from Bio import SeqIO  # noqa: E402
recs = list(SeqIO.parse("../data/training_set/cas_sequences.fasta", "fasta"))
ids = [r.id.split("|")[2] if r.id.count("|") >= 2 else r.id for r in recs]
seqs = load_fasta_sequences("../data/training_set/cas_sequences.fasta")
assert len(seqs) == X.shape[0] == len(ids)
splits = get_cv_splits(X, y)
phm = compute_phmmer_fold_scores(seqs, splits, y)
meta = json.load(open(meta_path))
# Reference out-of-fold probabilities of the deployed model, to check the re-applied artifacts:
# the CV run's oof_probs_all.tsv (column of the deployed model), else the released predictions.
REF_COL = "cat_d6_i200_l210+ithr"
ref_all = None
if (AUTO / "oof_probs_all.tsv").exists():
    _r = pd.read_csv(AUTO / "oof_probs_all.tsv", sep="\t")
    if REF_COL in _r:
        ref_all = _r.set_index("index")[REF_COL]
REL = AUTO.parent / "data" / "predictions" / "cross_validation" / "heli_cas_oof.tsv"
if ref_all is None and REL.exists():
    ref_all = pd.read_csv(REL, sep="\t").set_index("index")["prob"]
if ref_all is None:
    print("WARNING: no reference out-of-fold probabilities found; probability check skipped", flush=True)

rows, summary = [], {}
for f, (tr, va) in enumerate(splits):
    art = joblib.load(Path(a.model) / f"fold_{f}.joblib")
    assert art["winner_type"] == "single", art["winner_type"]
    Xa = _apply_pipe(art, X[va], "pipe_a")
    Xb = _apply_pipe(art, X[va], "pipe_b")
    if keep_of(art) is not None:
        Xb = Xb[:, keep_of(art)]
    Xf = art["sc_fuse"].transform(np.concatenate([Xa, Xb, phm[f, va].astype(np.float64)], axis=1))
    fm = meta["folds"][f]
    names = list(fm["pipe_a_feature_names"]) + list(fm["pipe_b_feature_names"]) + ["phmmer_max", "phmmer_sumtop5"]
    assert len(names) == Xf.shape[1], f"fold {f}: {len(names)} names for {Xf.shape[1]} columns"
    model = art["model"]
    prob = model.predict_proba(Xf)[:, 1]
    ref = ref_all.loc[va].to_numpy() if ref_all is not None else None
    if ref is not None:
        assert np.allclose(prob, ref, atol=1e-6), \
            f"fold {f}: probabilities differ from the deployed OOF (max diff {np.abs(prob - ref).max():.2e})"
    sv = model.get_feature_importance(Pool(Xf), type="ShapValues")      # (n, n_feat + 1): last = base value
    for r, gi in enumerate(va):
        for j, name in enumerate(names):
            rows.append((f, int(gi), ids[gi], int(y[gi]), float(prob[r]), name, float(Xf[r, j]), float(sv[r, j])))
    for j, name in enumerate(names):
        s = summary.setdefault(name, {"folds": 0, "abs": []})
        s["folds"] += 1
        s["abs"].extend(np.abs(sv[:, j]).tolist())
    print(f"fold {f}: {len(va)} proteins x {len(names)} features, base value {sv[0, -1]:.3f}, "
          f"prob check {'OK' if ref is not None else 'skipped'}", flush=True)

pd.DataFrame(rows, columns=["fold", "idx", "id", "label", "prob", "feature", "value", "shap"]).to_csv(
    out / "shap_oof.tsv", sep="\t", index=False)
summ = pd.DataFrame([(n, s["folds"], float(np.mean(s["abs"]))) for n, s in summary.items()],
                    columns=["feature", "folds", "mean_abs_shap"]).sort_values("mean_abs_shap", ascending=False)
summ.to_csv(out / "shap_summary.tsv", sep="\t", index=False)
print(summ.head(20).to_string(index=False))
print(f"wrote {out}/shap_oof.tsv and shap_summary.tsv ({time.time() - t0:.0f}s)")
