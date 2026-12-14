"""
Do the features computed at prediction time equal the features the model was trained on?

Compares a feature dump (predict_from_fasta.py --dump_features, run on sequences of the training
set) with the training feature table. Only columns present in both are compared (the ProFeatX /
iFeature / PSSM / SPINE-X / flDPnn features; physico_* and hmm_* were computed separately in training).

  python evaluation/compare_with_training.py DUMPED_features.tsv training/features/cas_sequences_combined_features.tsv
"""
import argparse
import sys

import numpy as np
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("server")
ap.add_argument("training")
ap.add_argument("--rtol", type=float, default=1e-3, help="relative tolerance per value")
a = ap.parse_args()

def to_acc(i):
    """sp|ACC|NAME, sp_ACC_NAME or ACC -> ACC."""
    i = str(i)
    if "|" in i:
        return i.split("|")[1]
    p = i.split("_")
    return p[1] if len(p) > 2 and p[0] in ("sp", "tr") else i


S = pd.read_csv(a.server, sep="\t", index_col=0)
S.index = [to_acc(i) for i in S.index]
train_cols = pd.read_csv(a.training, sep="\t", nrows=0).columns
name_col = train_cols[0]
shared = [c for c in S.columns if c in set(train_cols)]
only_server = [c for c in S.columns if c not in set(train_cols)]
T = pd.read_csv(a.training, sep="\t", usecols=[name_col] + shared, index_col=name_col)
T.index = [to_acc(i) for i in T.index]
acc = [i for i in S.index if i in T.index]
if not acc:
    sys.exit("no accessions in common — run the prediction on sequences of data/training_set")

print(f"sequences compared: {len(acc)}  | features compared: {len(shared)}  "
      f"| server-only (computed separately in training): {len(only_server)}")
rows = []
for c in shared:
    s = S.loc[acc, c].to_numpy(dtype=float)
    t = T.loc[acc, c].to_numpy(dtype=float)
    diff = np.abs(s - t)
    rel = diff / np.maximum(1e-12, np.maximum(np.abs(s), np.abs(t)))
    bad = int(((rel > a.rtol) & (diff > 1e-9)).sum())
    corr = np.corrcoef(s, t)[0, 1] if np.std(s) > 0 and np.std(t) > 0 else np.nan
    rows.append((c, bad, float(diff.max()), float(np.nanmax(rel)), corr))
rows.sort(key=lambda r: (-r[1], -r[3]))
n_bad = sum(1 for r in rows if r[1])
print(f"\nfeatures with any value off by more than {a.rtol:.0e} (relative): {n_bad} of {len(rows)}")
print(f"{'feature':38s} {'#seqs off':>9s} {'max |diff|':>12s} {'max rel':>9s} {'corr':>7s}")
for c, bad, mx, mr, corr in rows[: max(15, n_bad)]:
    print(f"{c:38s} {bad:9d} {mx:12.4g} {mr:9.3g} {corr:7.4f}")
print("\nIdentical (0 off) means server == training for that feature; large, consistent "
      "differences point to a train/serve mismatch in that feature's tool.")
