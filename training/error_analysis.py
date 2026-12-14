"""
Which training proteins does the cross-validated model get wrong, and why?
Reads the out-of-fold files train.py writes (oof_predictions.tsv, oof_probs_all.tsv,
oof_thresholds.json); cross-validation only, no D1/D2 data.

  cd training && python error_analysis.py --fasta ../data/training_set/cas_sequences.fasta

Per misclassified protein: fold, true class, probability vs its fold's threshold, how many of
the ranked models also get it wrong, phmmer similarity to its fold's training Cas proteins,
length, gene family and how many proteins of that family and class are in its training folds.
Summaries by error type, model agreement, phmmer score, length and family size, plus near
misses (correct, within 0.10 of the threshold). Writes --out (default cv_errors.tsv).
"""
import argparse
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--fasta", required=True)
ap.add_argument("--oof_dir", default=".")
ap.add_argument("--out", default="cv_errors.tsv")
ap.add_argument("--near", type=float, default=0.10, help="near-miss margin around the threshold")
a = ap.parse_args()
d = Path(a.oof_dir)


def read_fasta(path):
    recs, h, s = [], None, []
    for line in open(path):
        line = line.rstrip()
        if line.startswith(">"):
            if h is not None:
                recs.append((h, "".join(s)))
            h, s = line[1:], []
        elif line:
            s.append(line)
    recs.append((h, "".join(s)))
    return recs


def family(header):
    """Gene family: GN= without a trailing copy number (cas1-2 -> cas1), else the entry-name prefix."""
    gn = re.search(r"\bGN=(\S+)", header)
    if gn:
        return re.sub(r"-\d+$", "", gn.group(1).lower())
    entry = header.split()[0].split("|")[-1]
    return entry.split("_")[0].lower()


recs = read_fasta(a.fasta)
oof = pd.read_csv(d / "oof_predictions.tsv", sep="\t")
allp = pd.read_csv(d / "oof_probs_all.tsv", sep="\t", index_col="index")
thr = json.load(open(d / "oof_thresholds.json"))
if len(recs) != len(oof):
    raise SystemExit(f"FASTA has {len(recs)} sequences, oof_predictions.tsv {len(oof)} rows")

oof["id"] = [h.split()[0] for h, _ in recs]
oof["description"] = [re.sub(r"\s+(OS|OX|GN|PE|SV)=.*", "", h.split(" ", 1)[1]) if " " in h else ""
                      for h, _ in recs]
oof["organism"] = [(re.search(r"OS=(.+?)(?: OX=|$)", h) or [None, ""])[1] for h, _ in recs]
oof["length"] = [len(s) for _, s in recs]
oof["family"] = [family(h) for h, _ in recs]
oof["class"] = np.where(oof["label"] == 1, "Cas", "non-Cas")
crispr = oof["description"].str.contains("CRISPR", case=False)
mis = oof[crispr != (oof["label"] == 1)]
if len(mis):
    print(f"WARNING: {len(mis)} label(s) disagree with the FASTA description (CRISPR <-> Cas): rows may be "
          f"misaligned: " + ", ".join(mis["id"].head(5)))
oof["error"] = np.select([(oof.pred == 0) & (oof.label == 1), (oof.pred == 1) & (oof.label == 0)],
                         ["FN", "FP"], "")
oof["margin"] = oof["prob"] - oof["threshold"]

# how many ranked models also misclassify each protein (each at its own per-fold threshold)
wrong = np.zeros(len(oof), dtype=int)
for m in allp.columns:
    t = np.array([thr["thresholds"][m][k] for k in oof["fold"]])
    wrong += ((allp[m].to_numpy() >= t).astype(int) != oof["label"].to_numpy())
oof["models_wrong"] = wrong
oof["models_wrong_frac"] = wrong / allp.shape[1]

# proteins of the same family and class in the training folds of each protein's fold
same = []
for i, r in oof.iterrows():
    same.append(int(((oof["family"] == r["family"]) & (oof["label"] == r["label"]) & (oof["fold"] != r["fold"])).sum()))
oof["family_in_train"] = same

err = oof[oof.error != ""].sort_values(["error", "margin"])
tp = int(((oof.pred == 1) & (oof.label == 1)).sum()); tn = int(((oof.pred == 0) & (oof.label == 0)).sum())
fp = int((oof.error == "FP").sum()); fn = int((oof.error == "FN").sum())
print(f"model: {thr['recommended']}   ({allp.shape[1]} ranked models used for the agreement count)")
print(f"out-of-fold: TP={tp} TN={tn} FP={fp} FN={fn}  -> {fp + fn} errors of {len(oof)} "
      f"(accuracy {(tp + tn) / len(oof):.4f})")
print("errors per fold:", {int(k): int(v) for k, v in oof[oof.error != ""].groupby("fold").size().items()})

cols = ["error", "fold", "id", "family", "length", "prob", "threshold", "models_wrong",
        "phmmer_max", "family_in_train", "description"]
with pd.option_context("display.width", 250, "display.max_colwidth", 45, "display.max_rows", 200):
    print("\n=== misclassified proteins ===")
    print(err[cols].to_string(index=False, float_format=lambda x: f"{x:.3f}"))

n_mod = allp.shape[1]
hard = err[err.models_wrong_frac >= 0.75]; border = err[err.models_wrong_frac < 0.25]
print(f"\n=== agreement: of {len(err)} errors, {len(hard)} are wrong in >=75% of the {n_mod} models "
      f"(hard: likely the features/data), {len(border)} in <25% (borderline: this model only)")

print("\n=== phmmer max bitscore vs the fold's training Cas proteins (median) ===")
for cls, lab in (("Cas", 1), ("non-Cas", 0)):
    sub = oof[oof.label == lab]
    ok, bad = sub[sub.error == ""], sub[sub.error != ""]
    print(f"  {cls:8s} correct {ok.phmmer_max.median():7.1f} (n={len(ok)})   "
          f"misclassified {bad.phmmer_max.median() if len(bad) else float('nan'):7.1f} (n={len(bad)})")
cas = oof[oof.label == 1]
no_hom = cas[cas.phmmer_max <= 0]
print(f"  Cas proteins with no phmmer hit to the training Cas set: {len(no_hom)}, "
      f"of which misclassified: {int((no_hom.error != '').sum())}")

print("\n=== length (median aa) ===")
for cls, lab in (("Cas", 1), ("non-Cas", 0)):
    sub = oof[oof.label == lab]
    print(f"  {cls:8s} correct {sub[sub.error == ''].length.median():6.0f}   "
          f"misclassified {sub[sub.error != ''].length.median() if (sub.error != '').any() else float('nan'):6.0f}")

print("\n=== family size in the training folds (same family and class) ===")
for lab_, name in ((1, "Cas"), (0, "non-Cas")):
    sub = oof[oof.label == lab_]
    for lo, hi, txt in ((0, 0, "0 (family unseen)"), (1, 2, "1-2"), (3, 10 ** 6, ">=3")):
        g = sub[(sub.family_in_train >= lo) & (sub.family_in_train <= hi)]
        if len(g):
            print(f"  {name:8s} {txt:18s} n={len(g):3d}  error rate {(g.error != '').mean():.3f}")
print("  error families:", ", ".join(f"{f} ({n})" for f, n in err.family.value_counts().items()))

near = oof[(oof.error == "") & (oof.margin.abs() < a.near)]
print(f"\n=== near misses: {len(near)} correct predictions within {a.near} of the threshold "
      f"({int((near.label == 1).sum())} Cas, {int((near.label == 0).sum())} non-Cas)")

oof.drop(columns=["index"]).to_csv(a.out, sep="\t", index=False)
print(f"\nwrote {a.out} (all {len(oof)} proteins; filter column 'error')")
