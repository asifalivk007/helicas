"""
Turn the extractor output for the 330 training proteins into the input of train.py.

  python training/build_training_data.py --data training/data
      --tsv training/features/cas_sequences_combined_features.tsv
      --fasta data/training_set/cas_sequences.fasta

Writes features.npy (float32, rows in FASTA = labels order), feature_names.json and folds.csv
(uniprot,fold: the StratifiedKFold(5, shuffle, seed 42) split prepare.py uses) to --data.
Stops if the rows cannot be aligned to the FASTA exactly.
"""
import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedKFold

ap = argparse.ArgumentParser()
ap.add_argument("--tsv", required=True)
ap.add_argument("--fasta", required=True)
ap.add_argument("--data", required=True)
a = ap.parse_args()
data = Path(a.data)

san = lambda s: "".join(c if c.isalnum() or c in "-_" else "_" for c in s)
ids = [l[1:].split()[0] for l in open(a.fasta) if l.startswith(">")]
df = pd.read_csv(a.tsv, sep="\t", index_col=0)
want = [san(i) for i in ids]
missing = [w for w in want if w not in df.index]
if missing or len(df) != len(ids):
    sys.exit(f"TSV/FASTA mismatch: {len(df)} rows vs {len(ids)} sequences; missing {missing[:5]}")
df = df.loc[want]                                   # FASTA order (= labels order)

y = np.load(data / "labels.npy")
if len(y) != len(ids):
    sys.exit(f"labels.npy has {len(y)} entries, FASTA has {len(ids)}")

X = df.to_numpy(dtype=np.float64)
n_nan = int(np.isnan(X).sum()); n_inf = int(np.isinf(X).sum())
X = np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0)   # same treatment as inference (predict_from_fasta)
const = int((X.std(axis=0) == 0).sum())
np.save(data / "features.npy", X.astype(np.float32))
json.dump(list(df.columns), open(data / "feature_names.json", "w"))

skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)   # = prepare.get_cv_splits
fold = np.empty(len(y), dtype=int)
for k, (_, val) in enumerate(skf.split(X, y)):
    fold[val] = k
with open(data / "folds.csv", "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["uniprot", "fold"])
    for i, k in zip(ids, fold):
        w.writerow([i.split("|")[1] if "|" in i else i, int(k)])

print(f"features.npy: {X.shape} (NaN->0: {n_nan}, inf->0: {n_inf}, constant columns: {const})")
print(f"labels: {np.bincount(y)}  | folds: {np.bincount(fold)}")
mods = pd.Series([c.split('_', 1)[0] for c in df.columns]).value_counts()
print("features per module:", ", ".join(f"{m}={n}" for m, n in mods.items()))
print(f"wrote {data/'features.npy'}, feature_names.json, folds.csv")
