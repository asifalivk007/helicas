"""CRISPRCasStack with its released models and package versions (env crisprcasstack, Python 3.7)."""
import json, sys, warnings
from pathlib import Path
import joblib, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
import lightgbm, sklearn
from jax_unirep import get_reps
from sklearn.metrics import confusion_matrix, matthews_corrcoef, roc_auc_score
HERE = Path(__file__).resolve().parent; OUT = HERE / "results"; OUT.mkdir(exist_ok=True)
sys.path.insert(0, str(HERE / "inputs/possum"))
from featureGenerator import aatp as f_aatp, pse_pssm as f_pse
print("sklearn", sklearn.__version__, "lightgbm", lightgbm.__version__, flush=True)
d = pd.read_csv(HERE / "inputs/sequences.tsv", sep="\t"); d = d[d.set.isin(["D1", "D2", "Cas118"])]; u = d.drop_duplicates("key")
M = {f: joblib.load(HERE / f"inputs/css_model/{f}.pkl") for f in ("LGBM", "GBDT", "RF", "ERT", "CRISPRCasStack")}
# the 23 inputs, in the order of CRISPRCasStackproteme.py
SPEC = [("u", 808), ("a", 384), ("u", 1163), ("t", 3629), ("a", 390), ("a", 38), ("p", 4), ("u", 1472), ("u", 14), ("a", 397), ("u", 307),
        ("a", 158), ("p", 38), ("a", 62), ("u", 221), ("a", 402), ("t", 3998), ("t", 7218), ("a", 4), ("u", 1552), ("u", 607), ("t", 7490), ("a", 55)]

cache = OUT / "unirep.npz"
if cache.exists(): c = np.load(cache); U = dict(zip(c["key"], c["rep"]))
else:
    U = {}
    for i, (k, s) in enumerate(zip(u.key, u.seq), 1):
        U[k] = np.asarray(get_reps(s)[0][0])
        if i % 20 == 0 or i == len(u): print(f"  UniRep {i}/{len(u)}", flush=True)
    np.savez(cache, key=np.array(list(U), "U5"), rep=np.array(list(U.values())))

def pssm(path):
    rows = [q for q in (l.split() for l in open(path)) if len(q) >= 44 and q[0].isdigit()]
    return np.array([[q[1]] + q[2:42] for q in rows])
def feats(kind, k):
    x = pssm(HERE / "pssm" / kind / (k + ".pssm")); pr = x[:, 21:].astype(float)
    g = {"a": np.array(f_aatp(x)).ravel(), "p": np.array(f_pse(x, 1)).ravel(), "u": U[k],
         "t": (np.einsum("im,in,ir->mnr", pr[:-2], pr[1:-1], pr[2:], optimize=True) / 1e6).ravel()}
    return [g[a][i] for a, i in SPEC]
def run(X):
    q = np.hstack([M[f].predict_proba(X) for f in ("LGBM", "GBDT", "RF", "ERT")])
    return np.round(M["CRISPRCasStack"].predict_proba(q)[:, 1], 3)
rep = {"published Cas118": dict(ACC=0.941, SN=0.966, SP=0.915, MCC=0.866)}; print("published Cas118:", rep["published Cas118"])
for kind in ("css", "ours"):
    X = np.array([feats(kind, k) for k in u.key], float); S = dict(zip(u.key, run(X)))
    if kind == "css": np.savez(OUT / "css_features.npz", key=u.key.to_numpy().astype("U5"), x=X)
    for ds in ("Cas118", "D1", "D2"):
        t = d[d.set == ds]; y = t.label.to_numpy(); s = np.array([S[k] for k in t.key]); p = (s > 0.5).astype(int)
        tn, fp, fn, tp = (int(v) for v in confusion_matrix(y, p, labels=[0, 1]).ravel())
        r = dict(N=len(y), TP=tp, TN=tn, FP=fp, FN=fn, ACC=round((tp + tn) / len(y), 4), SN=round(tp / (tp + fn), 4), SP=round(tn / (tn + fp), 4),
                 MCC=round(float(matthews_corrcoef(y, p)), 4), AUC=round(float(roc_auc_score(y, s)), 4))
        name = f"{ds}, {'PRIMARY authors settings' if kind == 'css' else 'sensitivity: our PSSMs'}"; rep[name] = r; print(f"{name:44s}", r, flush=True)
        pd.DataFrame({"seq_id": t.id, "true_label": y, "pred_label": p, "cas_prob": s}).to_csv(
            OUT / f"crisprcastack_{ds}_predictions{'' if kind == 'css' else '_our_pssm'}.tsv", sep="\t", index=False)
(OUT / "crisprcasstack_report.json").write_text(json.dumps(rep, indent=1)); print("STEP 3 OK")
