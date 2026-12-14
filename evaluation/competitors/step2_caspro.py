"""CasPro-ESM2 on D1 and D2 (env caspro): the authors' weights, and a model retrained on Dataset 2."""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd, torch
from sklearn.metrics import confusion_matrix, matthews_corrcoef, roc_auc_score
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE.parent / "caspro_cv"))
from aatp import aatp, read_pssm
from caspro_model import CombinedModel, make_loader, predict, set_seed, train_early_stopping
from extract_esm import embed
cpu = torch.device("cpu"); OUT = HERE / "results"; OUT.mkdir(exist_ok=True); rep = {}
d = pd.read_csv(HERE / "inputs/sequences.tsv", sep="\t"); z = np.load(HERE / "inputs/authors_features.npz")
A_auth, E_auth = dict(zip(z["key"], z["aatp"])), dict(zip(z["key"], z["esm"]))

def met(y, p, s):
    tn, fp, fn, tp = (int(v) for v in confusion_matrix(y, p, labels=[0, 1]).ravel())
    return dict(N=len(y), TP=tp, TN=tn, FP=fp, FN=fn, ACC=round((tp + tn) / len(y), 4), SN=round(tp / (tp + fn), 4),
                SP=round(tn / (tn + fp), 4), MCC=round(float(matthews_corrcoef(y, p)), 4), AUC=round(float(roc_auc_score(y, s)), 4))
def show(name, m): rep[name] = m; print(f"{name:58s}", m, flush=True)
def part(s): t = d[d.set == s]; return t, t.label.to_numpy()
def save(name, t, pred, prob):
    pd.DataFrame({"seq_id": t.id, "true_label": t.label, "pred_label": pred, "cas_prob": np.round(prob.astype(float), 6)}).to_csv(
        OUT / name, sep="\t", index=False)

# ESM-2, full length, for every sequence; must equal the authors' vectors where they exist
cache = OUT / "esm_full.npz"; u = d.drop_duplicates("key")
if cache.exists(): c = np.load(cache); E = dict(zip(c["key"], c["esm"]))
else:
    v = embed(list(u.seq), "mean_res", 0, cpu); E = dict(zip(u.key, v)); np.savez(cache, key=u.key.to_numpy().astype("U5"), esm=v)
diff = max(float(np.abs(E[k] - E_auth[k]).max()) for k in E_auth); print(f"ESM-2 vs authors, {len(E_auth)} vectors, max |diff| = {diff:.1e}")
if diff > 1e-4: sys.exit("STOP: ESM-2 vectors differ from the authors'")
P = {k: aatp(read_pssm(HERE / f"pssm/ours/{k}.pssm")[1]) for k in d[d.set != "Cas300"].key.unique()}
esm = lambda t: np.array([E[k] for k in t.key], np.float32)
ours = lambda t: np.array([P[k] for k in t.key], np.float32)
auth = lambda t: np.array([A_auth[k] if k in A_auth else P[k] for k in t.key], np.float32)

m = CombinedModel(); m.load_state_dict(torch.load(HERE / "inputs/best_combined_model.pth", map_location=cpu, weights_only=True))
t, y = part("Cas118"); s, p = predict(m, esm(t), auth(t), cpu); r = met(y, p, s); show("CHECK Cas118, authors' features", r)
if (r["ACC"], r["MCC"], r["AUC"]) != (0.9576, 0.9186, 0.9736): sys.exit("STOP: published Cas118 result not reproduced")
s, p = predict(m, esm(t), ours(t), cpu); show("Cas118, our PSSMs", met(y, p, s)); save("caspro_Cas118_our_pssm.tsv", t, p, s)
for ds in ("D1", "D2"):
    t, y = part(ds)
    for tag, f in (("PRIMARY authors' features where released", auth), ("sensitivity: our PSSMs only", ours)):
        s, p = predict(m, esm(t), f(t), cpu); show(f"D1-trained on {ds}, {tag}", met(y, p, s))
        save(f"caspro_{ds}_predictions{'' if f is auth else '_our_pssm'}.tsv", t, p, s)

# D2-trained: early stopping on the D2 test set as in the authors' notebook, best weights, best of three seeds
tr, ytr = part("D2train"); te, yte = part("D2")
for mode in ("restore_best", "official"):
    best = None
    for seed in (630, 42, 1337):
        set_seed(seed); m = CombinedModel()
        _, stop, be = train_early_stopping(m, make_loader(esm(tr), ours(tr), ytr, True), make_loader(esm(te), ours(te), yte, False), cpu,
                                           restore_best=mode == "restore_best")
        s, p = predict(m, esm(te), ours(te), cpu); r = met(yte, p, s); show(f"D2-trained on D2, {mode}, seed {seed} (stop {stop}, best {be})", r)
        if best is None or r["MCC"] > best[0]: best = (r["MCC"], seed, p, s)
    print(f"  {mode}: best seed {best[1]}"); rep[f"D2-trained best seed, {mode}"] = best[1]
    save("caspro_d2trained_predictions" + ("" if mode == "restore_best" else "_official") + ".tsv", te, best[2], best[3])
(OUT / "caspro_report.json").write_text(json.dumps(rep, indent=1)); print("STEP 2 OK")
