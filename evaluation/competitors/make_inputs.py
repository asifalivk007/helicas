"""
Collect the inputs of the competitor runs into inputs/ (nothing is computed here).

  git clone https://github.com/ChaoruiYan019/CasPro-ESM2
  git clone https://github.com/yrjia1015/CRISPRCasStack
  python make_inputs.py [folder with the two clones; default: this folder]
"""
import shutil, sys
from pathlib import Path
import numpy as np, pandas as pd
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "caspro_cv"))
from common import read_fasta
ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE; CP = ROOT / "CasPro-ESM2"; CS = ROOT / "CRISPRCasStack"
IND = HERE.parents[1] / "data/test_sets"; OUT = HERE / "inputs"; OUT.mkdir(exist_ok=True)
find = lambda f: next(CP / d / f for d in ("model", "features", "dataset", ".") if (CP / d / f).exists())
fa = lambda p: [(r[0], r[2].upper()) for r in read_fasta(p)]
off = lambda f: pd.read_csv(find(f)).to_numpy(np.float64)
lab = lambda i: 0 if "NonCas" in i else 1
y300 = np.load(find("y_train.npy"), allow_pickle=True).ravel().astype(int)
y118 = np.load(find("y_test.npy"), allow_pickle=True).ravel().astype(int)
rows = []
for name, recs, ys in (
        ("D1", fa(IND / "D1.fasta"), None), ("D2", fa(IND / "D2.fasta"), None),
        ("Cas118", fa(CP / "dataset/dataset1_test.fasta"), y118), ("Cas300", fa(CP / "dataset/dataset1_train.fasta"), y300),
        ("D2train", fa(CP / "dataset/dataset2_train.fasta"), [1] * 155 + [0] * 155)):
    for k, (i, s) in enumerate(recs):
        rows.append((name, i, lab(i) if ys is None else int(ys[k]), s))
d = pd.DataFrame(rows, columns=["set", "id", "label", "seq"])
key = {s: f"U{n:04d}" for n, s in enumerate(dict.fromkeys(d.seq), 1)}; d.insert(0, "key", d.seq.map(key))
conf = d.groupby("key").label.nunique(); print("sequences with conflicting labels:", list(conf[conf > 1].index))
d.to_csv(OUT / "sequences.tsv", sep="\t", index=False, lineterminator="\n")
o = d[d.set.isin(["Cas300", "Cas118"])]
np.savez_compressed(OUT / "authors_features.npz", key=np.concatenate([o[o.set == "Cas300"].key, o[o.set == "Cas118"].key]).astype("U5"),
    esm=np.vstack([off("Cas300_esm.csv"), off("Cas118_esm.csv")]), aatp=np.vstack([off("train_aatp.csv"), off("test_aatp.csv")]))
shutil.copy(find("best_combined_model.pth"), OUT)
(OUT / "css_model").mkdir(exist_ok=True); (OUT / "possum").mkdir(exist_ok=True)
for f in ("LGBM", "RF", "ERT", "GBDT", "CRISPRCasStack"): shutil.copy(CS / f"model/{f}.pkl", OUT / "css_model")
for f in ("featureGenerator.py", "matrixTransformer.py"): shutil.copy(CS / "src" / f, OUT / "possum")
need = d[d.set != "Cas300"].key.nunique(); css = d[d.set.isin(["D1", "D2", "Cas118"])].key.nunique()
print(d.groupby("set").label.agg(["size", "sum"])); print("unique", len(key), "| our PSSMs", need, "| CRISPRCasStack PSSMs", css,
      "| non-standard residues in", sum(bool(set(s) - set("ACDEFGHIKLMNPQRSTVWY")) for s in key), "| longest", max(map(len, key)))
