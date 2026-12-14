"""
paired_tests.py — HELI-Cas vs CasPro-ESM2 on the same 330 out-of-fold predictions.

  McNemar  exact two-sided binomial test on the discordant pairs (b = HELI-Cas right / CasPro
           wrong, c = the reverse). HELI-Cas uses its own `pred` column (its locked inner-CV
           threshold); CasPro uses argmax (prob > 0.5 for the seed-mean file).
  DeLong   paired test of AUC-ROC on the OOF probabilities (fast DeLong, Sun & Xu 2014),
           with a 95 % CI for AUC(HELI-Cas) - AUC(CasPro).
Each CasPro seed is tested separately, plus the seed-mean probability. Pooled OOF predictions
come from 5 different models per method, so both tests are approximate.

Usage:
  python paired_tests.py --caspro results/official [--heli <oof_predictions.tsv>]
"""

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from run_cv import find_heli_oof


def mcnemar_exact(correct_a, correct_b):
    b = int((correct_a & ~correct_b).sum())
    c = int((~correct_a & correct_b).sum())
    n = b + c
    p = 1.0 if n == 0 else min(1.0, 2 * sum(math.comb(n, k) for k in range(min(b, c) + 1)) / 2 ** n)
    return {"b_heli_only_correct": b, "c_caspro_only_correct": c, "p": p}


def _midrank(x):
    order = np.argsort(x, kind="mergesort")
    z = x[order]
    ranks = np.empty(len(x))
    i = 0
    while i < len(z):
        j = i
        while j < len(z) and z[j] == z[i]:
            j += 1
        ranks[i:j] = 0.5 * (i + j - 1) + 1
        i = j
    out = np.empty(len(x))
    out[order] = ranks
    return out


def delong(y, p_a, p_b):
    """Paired DeLong test. Returns AUCs, difference a-b, its SE, 95 % CI, z and two-sided p."""
    pos, neg = y == 1, y == 0
    m, n = int(pos.sum()), int(neg.sum())
    preds = np.vstack([p_a, p_b]).astype(float)
    tx = np.array([_midrank(p[pos]) for p in preds])
    ty = np.array([_midrank(p[neg]) for p in preds])
    tz = np.array([_midrank(np.concatenate([p[pos], p[neg]])) for p in preds])
    aucs = tz[:, :m].sum(axis=1) / m / n - (m + 1.0) / 2.0 / n
    v01 = (tz[:, :m] - tx) / n
    v10 = 1.0 - (tz[:, m:] - ty) / m
    cov = np.cov(v01) / m + np.cov(v10) / n
    d = float(aucs[0] - aucs[1])
    se = float(math.sqrt(max(cov[0, 0] + cov[1, 1] - 2 * cov[0, 1], 0.0)))
    z = d / se if se > 0 else float("inf") if d else 0.0
    return {"auc_heli": float(aucs[0]), "auc_caspro": float(aucs[1]), "delta": d, "se": se,
            "ci95": [d - 1.959964 * se, d + 1.959964 * se], "z": z,
            "p": math.erfc(abs(z) / math.sqrt(2)) if math.isfinite(z) else 0.0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--caspro", type=Path, required=True, help="run_cv.py output dir")
    ap.add_argument("--heli", default=None, help="HELI-Cas oof_predictions.tsv")
    args = ap.parse_args()

    heli_path = find_heli_oof(args.heli)
    if heli_path is None:
        sys.exit("ERROR: HELI-Cas oof_predictions.tsv not found; pass --heli")
    h = pd.read_csv(heli_path, sep="\t").sort_values("index").reset_index(drop=True)
    y = h["label"].to_numpy().astype(int)
    heli_ok = h["pred"].to_numpy().astype(int) == y

    files = sorted(args.caspro.glob("oof_seed[0-9]*.tsv")) + [args.caspro / "oof_seedmean.tsv"]
    res = {"heli_oof": str(heli_path), "heli_acc": float(heli_ok.mean()), "n": len(y), "tests": {}}
    print(f"HELI-Cas: {heli_path}  pooled ACC={heli_ok.mean():.4f}")
    print(f"{'CasPro OOF':22s} {'ACC':>6s}  {'b':>3s} {'c':>3s} {'McNemar p':>10s}   "
          f"{'AUC H':>6s} {'AUC C':>6s} {'dAUC':>7s} {'95% CI':>17s} {'DeLong p':>9s}")
    for f in files:
        c = pd.read_csv(f, sep="\t").sort_values("index").reset_index(drop=True)
        if not ((c["index"] == h["index"]).all() and (c["label"].to_numpy() == y).all()):
            sys.exit(f"ERROR: {f} index/label order differs from HELI-Cas OOF")
        if c["prob"].isna().any():
            sys.exit(f"ERROR: {f} has missing probabilities")
        cas_ok = c["pred"].to_numpy().astype(int) == y
        mc = mcnemar_exact(heli_ok, cas_ok)
        dl = delong(y, h["prob"].to_numpy(), c["prob"].to_numpy())
        res["tests"][f.stem] = {"caspro_acc": float(cas_ok.mean()), "mcnemar": mc, "delong": dl}
        print(f"{f.stem:22s} {cas_ok.mean():6.4f}  {mc['b_heli_only_correct']:3d} {mc['c_caspro_only_correct']:3d} "
              f"{mc['p']:10.3g}   {dl['auc_heli']:6.4f} {dl['auc_caspro']:6.4f} {dl['delta']:+7.4f} "
              f"[{dl['ci95'][0]:+.4f},{dl['ci95'][1]:+.4f}] {dl['p']:9.3g}")
    out = args.caspro / "paired_tests.json"
    out.write_text(json.dumps(res, indent=2))
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
