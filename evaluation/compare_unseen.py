#!/usr/bin/env python3
"""
HELI-Cas and the released (D1-trained) CasPro-ESM2 on benchmark proteins that neither model was trained on (Table S4).

  python evaluation/compare_unseen.py [--out unseen.tsv]

  Cas118 subset of D1     60 sequences
  D2, unseen              81 sequences
  both combined          140 (one protein is in both sets and is counted once)
  combined, < 40%        the combined sequences whose closest HELI-Cas training protein has less than 40% identity
                         (data/benchmark_subsets/D?_homology.tsv)

The first two sets were fixed before the evaluation; the two combined sets are an additional analysis made afterwards.
Metrics, confidence intervals and tests are those of compare_methods.py.
"""
import argparse
import csv
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare_methods as cm  # noqa: E402
from evaluate import label_getter, metrics  # noqa: E402


def sequences(path):
    out, name = {}, None
    for line in open(path):
        if line.startswith(">"):
            name = line[1:].split()[0]
            out[name] = ""
        else:
            out[name] += line.strip().upper()
    return out


ap = argparse.ArgumentParser()
ap.add_argument("--out", default=None, help="write the table as TSV")
a = ap.parse_args()

seq = {}
for d in ("D1", "D2"):
    seq.update(sequences(cm.DATA / "test_sets" / f"{d}.fasta"))
sets = {name: ids for name, _, ids in cm.benchmarks()}
cas118, d2 = sets["Cas118 in D1"], sets["D2 dedup, unseen by CasPro"]
both = cas118 + [i for i in d2 if seq[i] not in {seq[j] for j in cas118}]
identity = {}
for d in ("D1", "D2"):
    with open(cm.SUBSETS / f"{d}_homology.tsv", newline="") as fh:
        identity.update({r["test_id"]: float(r["identity"]) for r in csv.DictReader(fh, delimiter="\t")})
groups = [("Cas118 subset of D1", cas118), ("D2 unseen", d2), ("Both combined", both),
          ("Both combined, < 40% identity to training", [i for i in both if identity[i] < 0.40])]

read = lambda f: {**cm.read_predictions(cm.COMP / f.format("D1")), **cm.read_predictions(cm.COMP / f.format("D2"))}
methods = {"HELI-Cas": read("heli_cas_{}.tsv"), "CasPro-ESM2 (D1-trained)": read("caspro_esm2_D1-trained_{}.tsv")}
label = label_getter("D1_x.fasta")      # labels from the sequence names
rows = []
for name, ids in groups:
    y = np.array([label(i) for i in ids])
    got = {m: (np.array([p[i][0] for i in ids]), np.array([p[i][1] for i in ids])) for m, p in methods.items()}
    b, c, p_mc = cm.mcnemar(y, got["HELI-Cas"][0], got["CasPro-ESM2 (D1-trained)"][0])
    _, _, p_dl = cm.delong(y, got["HELI-Cas"][1], got["CasPro-ESM2 (D1-trained)"][1])
    print(f"\n=== {name}: N={len(ids)} ({int(y.sum())} Cas, {int((y == 0).sum())} non-Cas) ===")
    for m, (pred, prob) in got.items():
        v = metrics(y, pred, prob)
        (lo, hi), _ = cm.bootstrap_ci(y, pred, prob)
        print(f"  {m:26s} SN {v['recall']:.3f}  SP {v['specificity']:.3f}  MCC {v['MCC']:.3f} [{lo:.3f}, {hi:.3f}]  "
              f"AUC {v['ROC_AUC']:.3f}  errors {v['FP'] + v['FN']} (FN {v['FN']}, FP {v['FP']})")
        rows.append({"set": name, "N": len(ids), "Cas": int(y.sum()), "method": m, "FN": v["FN"], "FP": v["FP"],
                     "SN": v["recall"], "SP": v["specificity"], "MCC": v["MCC"], "MCC_lo": lo, "MCC_hi": hi,
                     "AUC": v["ROC_AUC"], "only_heli_correct": b, "only_caspro_correct": c, "p_mcnemar": p_mc, "p_delong": p_dl})
    print(f"  only HELI-Cas correct {b}, only CasPro-ESM2 correct {c}: McNemar p={p_mc:.3g}; DeLong p={p_dl:.3g}")
if a.out:
    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), delimiter="\t")
        w.writeheader()
        w.writerows(rows)
