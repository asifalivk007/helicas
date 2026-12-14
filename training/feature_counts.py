"""
Number of features per source: computed for training, and used by the deployed model.

  python training/feature_counts.py --model model --log training/results/train.log
      --features training/features/cas_sequences_combined_features.tsv

Prints, per feature module: features computed for training and features in the deployed model
(union over the 5 folds), grouped into the categories of Table 2; and per fold, the Boruta
counts of both pipelines and the size of the fused set (from train.py's log).
"""
import argparse
import json
import re
from collections import Counter

import pandas as pd

GROUPS = {   # manuscript category -> modules
    "Evolutionary (PSSM-derived)": ["PSSM", "PSSMAAC", "BiPSSM", "PSSMAC", "PPSSM"],
    "Structure / disorder (SpineX, PSIPRED, flDPnn)": ["TA", "TAC", "TAB", "TAAC", "ASA", "SSEB", "SSEC",
                                                       "SSPB", "SSPAC", "Disorder", "DisorderB", "DisorderC"],
    "Sequence-order / autocorrelation": ["SOCNumber", "NMBroto", "Moran", "Geary", "QSO", "PAAC", "APAAC", "AAINDEX"],
    "Composition": ["AAC", "DPC", "TPC", "CKSAAP", "DDE", "EAAC", "AAPAS", "CMV", "GAAC", "EGAAC", "CKSAAGP",
                    "GDPC", "GTPC", "EBGW", "CTDC", "CTDT", "CTDD", "CT", "KSCT", "PseKRAAC", "Binary", "TVD",
                    "BLOSUM62", "ZS"],
    "Physicochemical (global)": ["physico"],
    "HMM domain (Pfam-A, PGAP)": ["hmm"],
}
module = lambda f: str(f).split("_", 1)[0]
group = lambda m: next((g for g, ms in GROUPS.items() if m in ms), "other")

ap = argparse.ArgumentParser()
ap.add_argument("--model", required=True)
ap.add_argument("--features", required=True)
ap.add_argument("--log", default=None)
a = ap.parse_args()

sel = json.load(open(f"{a.model}/all_feature_names.json"))["feature_names"]
cols = pd.read_csv(a.features, sep="\t", nrows=0).columns[1:]
inp = Counter(module(c) for c in cols)
inp["physico"] = 14; inp["hmm"] = 5387
got = Counter(module(f) for f in sel)

print(f"computed for training: {sum(inp.values()):,} features (+2 phmmer); "
      f"in the deployed model (union over folds): {len(sel)} (+2 phmmer)\n")
print(f"{'category / module':48s} {'input':>8s} {'model':>6s}")
for g in list(GROUPS) + ["other"]:
    ms = [m for m in inp if group(m) == g]
    if not ms:
        continue
    print(f"{g:48s} {sum(inp[m] for m in ms):8,d} {sum(got[m] for m in ms):6d}")
    for m in sorted(ms, key=lambda m: -got[m]):
        if got[m]:
            print(f"    {m:44s} {inp[m]:8,d} {got[m]:6d}")
print(f"{'phmmer':48s} {2:8d} {2:6d}")
print("\nmodel features:", ", ".join(sel))

if a.log:
    print("\nper fold (train.py log): Boruta PipeA / PipeB -> fused set")
    fold = None
    for line in open(a.log, encoding="utf-8", errors="replace"):
        m = re.search(r"=== Fold (\d+)", line)
        if m:
            fold = m.group(1)
        for key in ("PipeA", "PipeB", "Fused"):
            if line.strip().startswith(key):
                print(f"  fold {fold}: {line.strip()}")
