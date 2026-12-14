"""
Diff two feature dumps (predict_from_fasta.py --dump_features) for the
sequences they share, e.g. one sequence run alone vs. inside a batch.

  python evaluation/compare_features.py alone.tsv batch.tsv [--tol 1e-9]
"""
import argparse
import sys

import numpy as np
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("a"); ap.add_argument("b")
ap.add_argument("--tol", type=float, default=1e-9, help="relative tolerance")
ap.add_argument("--summary", action="store_true", help="per-module counts instead of every value")
args = ap.parse_args()

A = pd.read_csv(args.a, sep="\t", index_col=0)
B = pd.read_csv(args.b, sep="\t", index_col=0)
shared = [i for i in A.index if i in B.index]
cols = sorted(set(A.columns) | set(B.columns))
if not shared:
    sys.exit("no sequence IDs in common")
if args.summary:   # e.g. two extractor runs: differences per module
    from collections import defaultdict
    common = [c for c in cols if c in A.columns and c in B.columns]
    per = defaultdict(lambda: [0, 0, 0.0])          # module -> [columns, differing values, max rel diff]
    for c in common:
        a = A.loc[shared, c].to_numpy(float); b = B.loc[shared, c].to_numpy(float)
        rel = np.abs(a - b) / np.maximum(1e-12, np.maximum(np.abs(a), np.abs(b)))
        bad = ~((rel <= args.tol) | (np.isnan(a) & np.isnan(b)) | (np.abs(a - b) <= 1e-12))
        m = c.split("_", 1)[0]
        per[m][0] += 1; per[m][1] += int(bad.sum()); per[m][2] = max(per[m][2], float(np.nanmax(rel)))
    print(f"{len(shared)} shared sequences, {len(common)} shared columns; "
          f"only in A: {len(set(A.columns) - set(B.columns))}, only in B: {len(set(B.columns) - set(A.columns))}")
    print(f"{'module':12s} {'columns':>8s} {'values differing':>17s} {'max rel diff':>13s}")
    for m in sorted(per, key=lambda k: (-per[k][1], k)):
        c, n, r = per[m]
        print(f"{m:12s} {c:8d} {n:17d} {r:13.3g}")
    print("identical modules:", sum(1 for v in per.values() if v[1] == 0), "of", len(per))
    sys.exit(0)

n_diff = 0
for sid in shared:
    print(f"== {sid}")
    for c in cols:
        va = A.at[sid, c] if c in A.columns else np.nan
        vb = B.at[sid, c] if c in B.columns else np.nan
        same = (np.isnan(va) and np.isnan(vb)) or (not np.isnan(va) and not np.isnan(vb)
                                                   and abs(va - vb) <= args.tol * max(1.0, abs(va), abs(vb)))
        if not same:
            n_diff += 1
            print(f"   {c:40s} {va:>14.6g}  vs  {vb:>14.6g}")
print(f"\n{n_diff} differing feature value(s) across {len(shared)} shared sequence(s), {len(cols)} features")
