"""
Evaluation of HELI-Cas predictions.

  evaluate.py subset --data DATA --n 25 --out subset.fasta
      Stratified, seeded subset (n per class; 'all' for every sequence), in FASTA order.
      DATA is data/training_set (cas_sequences.fasta + labels.csv) or a FASTA whose headers
      carry the class (data/test_sets/D1.fasta: D1_Cas_* / D1_NonCas_*).

  evaluate.py score --data DATA --results results.tsv [--features features.tsv
                    --fasta subset.fasta --model_dir model --folds training/data/folds.csv]
      Metrics of the majority vote against the true labels. With --features/--fasta/--model_dir
      the per-fold probabilities are recomputed from the dumped model inputs; with --folds
      (CSV: uniprot,fold) it also reports out-of-fold metrics for the training set.

Note: every training sequence was seen by 4 of the 5 fold models, so majority-vote metrics on the
training set are optimistic and only test that the pipeline reproduces the trained model. The
independent test sets are the fair test.
"""
import argparse
import csv
import random
import re
import sys
from pathlib import Path

import numpy as np


def read_fasta(path):
    recs, hdr, seq = [], None, []
    for line in open(path, encoding="utf-8"):
        line = line.rstrip("\r\n")
        if line.startswith(">"):
            if hdr is not None:
                recs.append((hdr, "".join(seq)))
            hdr, seq = line[1:], []
        elif line.strip():
            seq.append(line.strip())
    if hdr is not None:
        recs.append((hdr, "".join(seq)))
    return recs


def accession(seq_id):
    """sp|A0Q5Y3|CAS9_FRATN -> A0Q5Y3 ; also handles the sanitised sp_A0Q5Y3_CAS9_FRATN."""
    s = seq_id.split()[0]
    if "|" in s:
        return s.split("|")[1]
    parts = s.split("_")
    return parts[1] if len(parts) > 2 and parts[0] in ("sp", "tr") else s


def dataset_fasta(data):
    """--data is either a folder (cas_sequences.fasta + labels.csv) or a FASTA
    file whose headers carry the class (D1_Cas_7 / D1_NonCas_7)."""
    p = Path(data)
    return p / "cas_sequences.fasta" if p.is_dir() else p


def label_getter(data):
    """Return f(sequence_id) -> 1 (Cas) / 0 (Non-Cas)."""
    p = Path(data)
    if p.is_dir():
        with open(p / "labels.csv", newline="") as fh:
            table = {r["uniprot"]: int(r["label"]) for r in csv.DictReader(fh)}
        return lambda sid: table[accession(sid)]

    def from_header(sid):
        low = sid.lower()
        if re.search(r"non[-_ ]?cas", low):
            return 0
        if "cas" in low:
            return 1
        raise ValueError(f"cannot read a Cas/NonCas label from header '{sid}'")
    return from_header


def cmd_subset(a):
    recs = read_fasta(dataset_fasta(a.data))
    label = label_getter(a.data)
    if a.n == "all":
        keep = set(range(len(recs)))
    else:
        n = int(a.n)
        rng = random.Random(a.seed)
        keep = set()
        for cls in (0, 1):
            idx = [i for i, (h, _) in enumerate(recs) if label(h.split()[0]) == cls]
            keep.update(rng.sample(idx, min(n, len(idx))))
    with open(a.out, "w", encoding="utf-8") as fh:
        for i, (h, s) in enumerate(recs):
            if i in keep:
                fh.write(f">{h}\n" + "\n".join(s[j:j + 60] for j in range(0, len(s), 60)) + "\n")
    n1 = sum(label(recs[i][0].split()[0]) for i in keep)
    print(f"subset: {len(keep)} sequences ({n1} Cas, {len(keep) - n1} Non-Cas), seed {a.seed} -> {a.out}")


def metrics(y, p, prob=None):
    y, p = np.asarray(y), np.asarray(p)
    tp = int(((p == 1) & (y == 1)).sum()); tn = int(((p == 0) & (y == 0)).sum())
    fp = int(((p == 1) & (y == 0)).sum()); fn = int(((p == 0) & (y == 1)).sum())
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    spec = tn / (tn + fp) if tn + fp else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    npv = tn / (tn + fn) if tn + fn else 0.0
    f1_neg = 2 * npv * spec / (npv + spec) if npv + spec else 0.0
    den = np.sqrt(float((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn)))
    mcc = (tp * tn - fp * fn) / den if den else 0.0
    out = {"n": len(y), "TP": tp, "TN": tn, "FP": fp, "FN": fn,
           "accuracy": (tp + tn) / len(y), "precision": prec, "recall": rec,
           "specificity": spec, "F1": f1, "macro_F1": (f1 + f1_neg) / 2, "MCC": mcc}
    if prob is not None and 0 < sum(y) < len(y):
        prob = np.asarray(prob)
        pos, neg = prob[y == 1], prob[y == 0]
        out["ROC_AUC"] = float(((pos[:, None] > neg[None, :]).sum()
                                + 0.5 * (pos[:, None] == neg[None, :]).sum()) / (len(pos) * len(neg)))
    return out


def show(title, m):
    print(f"\n{title}")
    print(f"  n={m['n']}  TP={m['TP']} TN={m['TN']} FP={m['FP']} FN={m['FN']}")
    keys = ["accuracy", "precision", "recall", "specificity", "F1", "macro_F1", "MCC", "ROC_AUC"]
    print("  " + "  ".join(f"{k}={m[k]:.4f}" for k in keys if k in m))


def per_fold_probs(features_tsv, fasta, model_dir):
    sys.path.insert(0, str(model_dir))
    from predict import load_all_folds, predict  # model/predict.py
    import pandas as pd
    df = pd.read_csv(features_tsv, sep="\t", index_col=0)
    seqs = {h.split()[0]: s.upper() for h, s in read_fasta(fasta)}
    ids = list(df.index)
    feats = {c: np.nan_to_num(df[c].to_numpy(dtype=np.float64), nan=0.0, posinf=0.0, neginf=0.0)
             for c in df.columns}
    folds = load_all_folds(str(model_dir))
    for art in folds:  # features the dump lacks (as predict_from_fasta does): zeros
        for nm in list(art["pipe_a_feature_names"]) + list(art["pipe_b_feature_names"]):
            feats.setdefault(nm, np.zeros(len(ids)))
    qs = [(i, seqs[i]) for i in ids]
    probs, preds = [], []
    for art in folds:
        pr, pd_ = predict(art, feats, query_seqs=qs)
        probs.append(pr); preds.append(pd_)
    return ids, np.array(probs), np.array(preds)


def read_id_list(path):
    """IDs from an exclusion list (first token per line; '#' starts a comment)."""
    p = Path(path)
    if not p.exists():
        return set()
    return {l.split("#")[0].split()[0] for l in p.read_text().splitlines() if l.split("#")[0].strip()}


def report_variants(a, ids, y, pred, prob):
    """PRIMARY result for an independent test set: identical sequences counted once
    (data/benchmark_subsets/<set>_duplicates.txt, fixed before evaluation). Homologs of
    training proteins are kept. The as-published figure above is for reference only."""
    ex_dir = Path(a.exclusions_dir) if a.exclusions_dir else None
    stem = Path(dataset_fasta(a.data)).stem
    dup_file = ex_dir / f"{stem}_duplicates.txt" if ex_dir else None
    if not dup_file or not dup_file.exists():
        return
    dups = read_id_list(dup_file)
    keep = [i for i, sid in enumerate(ids) if sid.split()[0] not in dups]
    print()
    print("=" * 78)
    show(f"PRIMARY — de-duplicated set ({len(dups)} duplicate(s) removed; homologs kept)",
         metrics([y[i] for i in keep], [pred[i] for i in keep], [prob[i] for i in keep]))
    print("    removed: " + (", ".join(sorted(dups)) if dups else "none (no duplicates in this set)"))


def cmd_score(a):
    label = label_getter(a.data)
    rows = list(csv.DictReader(open(a.results, newline=""), delimiter="\t"))
    ids = [r["sequence_id"] for r in rows]
    y = [label(i) for i in ids]
    pred = [1 if (r.get("label") == "Cas" or r.get("prediction") in ("1", "Cas")) else 0 for r in rows]
    prob = [float(r["probability"]) for r in rows]
    show("All sequences as submitted (for an independent set: as published — reference)", metrics(y, pred, prob))

    wrong = [(i, yy, pp, pr) for i, yy, pp, pr in zip(ids, y, pred, prob) if yy != pp]
    print(f"\n  misclassified: {len(wrong)}")
    for i, yy, pp, pr in wrong:
        print(f"    {i:40s} true={'Cas' if yy else 'Non-Cas':8s} prob={pr:.4f}")
    near = sorted(zip(ids, y, prob), key=lambda t: abs(t[2] - 0.5))[:5]
    print("  closest to 0.5: " + ", ".join(f"{accession(i)}={p:.3f}" for i, _, p in near))

    report_variants(a, ids, y, pred, prob)

    if a.features and a.fasta and a.model_dir:
        fids, P, D = per_fold_probs(a.features, a.fasta, a.model_dir)
        yf = np.array([label(i) for i in fids])
        votes = D.sum(axis=0)
        same = np.array_equal((votes >= 3).astype(int), np.array(pred)) if fids == ids else None
        print(f"\n  recomputed from dumped features: majority vote identical to results.tsv: {same}")
        for k in range(P.shape[0]):
            show(f"Fold {k} model alone (all subset sequences)", metrics(yf, D[k], P[k]))
        if a.folds:
            fold_of = {r["uniprot"]: int(r["fold"]) for r in csv.DictReader(open(a.folds, newline=""))}
            idx = [j for j, i in enumerate(fids) if accession(i) in fold_of]
            if idx:
                oof_p = np.array([P[fold_of[accession(fids[j])], j] for j in idx])
                oof_d = np.array([D[fold_of[accession(fids[j])], j] for j in idx])
                show("OUT-OF-FOLD (each sequence scored only by the fold that held it out) — "
                     "comparable to the published CV score", metrics(yf[idx], oof_d, oof_p))
                for k in sorted(set(fold_of.values())):
                    sel = [n for n, j in enumerate(idx) if fold_of[accession(fids[j])] == k]
                    if sel:
                        m = metrics(yf[idx][sel], oof_d[sel])
                        print(f"    fold {k}: n={m['n']:3d}  macro_F1={m['macro_F1']:.4f}  MCC={m['MCC']:.4f}")
        else:
            print("\n  (no --folds given: out-of-fold metrics skipped — provide the CV split to "
                  "compare with the published val macro-F1)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("subset")
    s.add_argument("--data", required=True); s.add_argument("--n", default="25")
    s.add_argument("--seed", type=int, default=42); s.add_argument("--out", required=True)
    c = sub.add_parser("score")
    c.add_argument("--data", required=True); c.add_argument("--results", required=True)
    c.add_argument("--features"); c.add_argument("--fasta"); c.add_argument("--model_dir")
    c.add_argument("--folds", help="CSV with columns uniprot,fold (training CV split)")
    c.add_argument("--exclusions_dir", default=str(Path(__file__).resolve().parents[1] / "data" / "benchmark_subsets"),
                   help="folder with <set>_duplicates.txt (homology_check.py)")
    a = ap.parse_args()
    cmd_subset(a) if a.cmd == "subset" else cmd_score(a)


if __name__ == "__main__":
    main()
