"""
Head-to-head comparison on the same sequences (Table 6): HELI-Cas, CasPro-ESM2 and CRISPRCasStack,
from the released prediction files (data/predictions/test_sets/).

  python evaluation/compare_methods.py [--out comparison.tsv]
  python evaluation/compare_methods.py --heli "my run" <D1 results.tsv> <D2 results.tsv>

Benchmarks (membership fixed before evaluation; lists in data/benchmark_subsets/):
  Cas118 in D1   the 60 D1 sequences identical to a Cas118 test sequence
  D1            206 (no duplicates)
  D2 dedup      126: identical sequences counted once
  D2 dedup, unseen by CasPro
                D2 dedup without the sequences in either CasPro-ESM2 training set (81)
  D2 all        128, as published (reference)
Of D1, only the Cas118 subset is unseen by the D1-trained CasPro-ESM2 (146 are in Cas300).
Metrics: ACC, SN, SP, PPV, macro-F1, MCC, ROC-AUC; 95% CI for MCC and AUC (stratified bootstrap,
2000 resamples, seed 42). Paired tests of HELI-Cas vs each CasPro-ESM2 model: McNemar
(exact binomial, two-sided) on correct/incorrect, DeLong on AUC.
"""
import argparse
import csv
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from evaluate import label_getter, metrics, read_id_list  # noqa: E402

DATA = HERE.parent / "data"
COMP = DATA / "predictions" / "test_sets"
SUBSETS = DATA / "benchmark_subsets"
COMPETITORS = {   # name -> {set: file}
    "CRISPRCasStack": {"D1": "crisprcasstack_D1.tsv", "D2": "crisprcasstack_D2.tsv"},
    "CasPro-ESM2 (D1-trained)": {"D1": "caspro_esm2_D1-trained_D1.tsv", "D2": "caspro_esm2_D1-trained_D2.tsv"},
    "CasPro-ESM2 (D2-trained)": {"D2": "caspro_esm2_D2-trained_D2.tsv"},
}


def read_predictions(path):
    """{sequence_id: (pred, prob)} from a predict_from_fasta.py result or a released prediction file."""
    out = {}
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            sid = r.get("sequence_id") or r.get("seq_id")
            pred = r.get("prediction") if "prediction" in r else r.get("pred_label")
            prob = r.get("probability") if "probability" in r else r.get("cas_prob")
            out[sid] = (int(pred), float(prob))
    return out


def benchmarks():
    d1 = DATA / "test_sets" / "D1.fasta"
    d2 = DATA / "test_sets" / "D2.fasta"
    ids = lambda f: [l[1:].split()[0] for l in open(f) if l.startswith(">")]
    d1_ids, d2_ids = ids(d1), ids(d2)
    c118 = read_id_list(SUBSETS / "Cas118_subset_of_D1.txt")
    d1_dup = read_id_list(SUBSETS / "D1_duplicates.txt")
    d2_dup = read_id_list(SUBSETS / "D2_duplicates.txt")
    seen = read_id_list(SUBSETS / "CasPro-ESM2_training_overlap.txt")
    return [("Cas118 in D1", "D1", [i for i in d1_ids if i in c118]),
            ("D1", "D1", [i for i in d1_ids if i not in d1_dup]),
            ("D2 dedup", "D2", [i for i in d2_ids if i not in d2_dup]),
            ("D2 dedup, unseen by CasPro", "D2", [i for i in d2_ids if i not in d2_dup and i not in seen]),
            ("D2 all", "D2", d2_ids)]


def bootstrap_ci(y, p, prob, n=2000, seed=42):
    rng = np.random.RandomState(seed)
    pos, neg = np.flatnonzero(y == 1), np.flatnonzero(y == 0)
    mcc, auc = [], []
    for _ in range(n):
        i = np.concatenate([rng.choice(pos, len(pos)), rng.choice(neg, len(neg))])
        m = metrics(y[i], p[i], prob[i])
        mcc.append(m["MCC"]); auc.append(m["ROC_AUC"])
    q = lambda v: (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5)))
    return q(mcc), q(auc)


def mcnemar(y, pa, pb):
    """Exact two-sided McNemar on discordant pairs. Returns (a right & b wrong, a wrong & b right, p)."""
    ca, cb = pa == y, pb == y
    b, c = int((ca & ~cb).sum()), int((~ca & cb).sum())
    n = b + c
    if n == 0:
        return b, c, 1.0
    k = min(b, c)
    p = 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return b, c, min(1.0, p)


def delong(y, s1, s2):
    """DeLong test for two correlated ROC AUCs. Returns (auc1, auc2, p)."""
    pos, neg = y == 1, y == 0
    m, n = pos.sum(), neg.sum()

    def comps(s):
        x, z = s[pos], s[neg]
        psi = (x[:, None] > z[None, :]) + 0.5 * (x[:, None] == z[None, :])
        return psi.mean(), psi.mean(axis=1), psi.mean(axis=0)
    a1, v10_1, v01_1 = comps(s1)
    a2, v10_2, v01_2 = comps(s2)
    s10 = np.cov(np.vstack([v10_1, v10_2]))
    s01 = np.cov(np.vstack([v01_1, v01_2]))
    var = (s10[0, 0] + s10[1, 1] - 2 * s10[0, 1]) / m + (s01[0, 0] + s01[1, 1] - 2 * s01[0, 1]) / n
    if var <= 0:
        return float(a1), float(a2), 1.0
    zval = (a1 - a2) / math.sqrt(var)
    return float(a1), float(a2), float(math.erfc(abs(zval) / math.sqrt(2)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--heli", nargs=3, action="append", default=[], metavar=("NAME", "D1_RESULTS", "D2_RESULTS"),
                    help="HELI-Cas predictions (default: the released ones)")
    ap.add_argument("--out", default=None, help="write the table as TSV")
    a = ap.parse_args()

    methods = {name: {s: read_predictions(COMP / f) for s, f in files.items()}
               for name, files in COMPETITORS.items()}
    heli_names = []
    for name, d1, d2 in a.heli or [("HELI-Cas", COMP / "heli_cas_D1.tsv", COMP / "heli_cas_D2.tsv")]:
        methods[name] = {"D1": read_predictions(d1), "D2": read_predictions(d2)}
        heli_names.append(name)
    label = label_getter("D1_x.fasta")   # labels from headers (D1_Cas_7 / D2_NonCas_3)

    rows = []
    for bench, src, ids in benchmarks():
        y = np.array([label(i) for i in ids])
        print(f"\n=== {bench}: N={len(ids)} ({int(y.sum())} Cas, {int(len(y) - y.sum())} non-Cas) ===")
        print(f"  {'method':28s} {'ACC':>6} {'SN':>6} {'SP':>6} {'PPV':>6} {'F1m':>6} {'MCC':>6} "
              f"{'MCC 95% CI':>15} {'AUC':>6} {'AUC 95% CI':>15}")
        got = {}
        for name, sets in methods.items():
            if src not in sets:
                continue
            pr = sets[src]
            missing = [i for i in ids if i not in pr]
            if missing:
                print(f"  {name:28s} missing {len(missing)} sequence(s), e.g. {missing[:3]} - skipped")
                continue
            p = np.array([pr[i][0] for i in ids]); s = np.array([pr[i][1] for i in ids])
            m = metrics(y, p, s); (ml, mh), (al, ah) = bootstrap_ci(y, p, s)
            got[name] = (p, s)
            print(f"  {name:28s} {m['accuracy']:6.3f} {m['recall']:6.3f} {m['specificity']:6.3f} "
                  f"{m['precision']:6.3f} {m['macro_F1']:6.3f} {m['MCC']:6.3f} [{ml:5.3f}, {mh:5.3f}] "
                  f"{m['ROC_AUC']:6.3f} [{al:5.3f}, {ah:5.3f}]")
            rows.append({"benchmark": bench, "N": len(ids), "method": name, "TP": m["TP"], "TN": m["TN"],
                         "FP": m["FP"], "FN": m["FN"], "ACC": m["accuracy"], "SN": m["recall"],
                         "SP": m["specificity"], "PPV": m["precision"], "macro_F1": m["macro_F1"],
                         "MCC": m["MCC"], "MCC_lo": ml, "MCC_hi": mh, "AUC": m["ROC_AUC"], "AUC_lo": al, "AUC_hi": ah})
        for h in heli_names:
            for c in [n for n in got if n.startswith("CasPro")]:
                if h not in got:
                    continue
                b, c_, pm = mcnemar(y, got[h][0], got[c][0])
                a1, a2, pd_ = delong(y, got[h][1], got[c][1])
                print(f"  {h} vs {c}: McNemar {b} vs {c_} discordant, p={pm:.3g};  "
                      f"DeLong AUC {a1:.3f} vs {a2:.3f}, p={pd_:.3g}")
    if a.out:
        with open(a.out, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]), delimiter="\t")
            w.writeheader(); w.writerows(rows)
        print(f"\nwrote {a.out}")


if __name__ == "__main__":
    main()
