"""
common.py: paths, data loading and metrics shared by the CasPro-ESM2 cross-validation scripts.

Protein order is the order of data/training_set/labels.csv (column `index`), which is the row
order of the HELI-Cas out-of-fold predictions. The FASTA is checked to be in the same order.
"""

import csv
import os
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DATA_DIR = REPO / "data" / "training_set"
FASTA = DATA_DIR / "cas_sequences.fasta"
LABELS = DATA_DIR / "labels.csv"
CACHE = HERE / "cache"
PREPARE_DIR = REPO / "training"

# PSSMs written by app/cas_feature_extract.py for the training set (training/README.md).
DEFAULT_PSSM_DIR = REPO / "training" / "features" / "supplementary_files" / "pssm"

METRICS = ["macro_f1", "mcc", "auc_roc", "acc", "sn", "sp"]


def sanitize(sid):
    # Same rule as app/cas_feature_extract.py:sanitize, which named the PSSM files.
    return "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in sid)


def read_fasta(path):
    """Return [(id, header, seq)] in file order; id is the first whitespace token of the header."""
    records, header, chunks = [], None, []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line.startswith(">"):
                if header is not None:
                    records.append((header.split()[0], header, "".join(chunks)))
                header, chunks = line[1:], []
            elif line:
                chunks.append(line)
    if header is not None:
        records.append((header.split()[0], header, "".join(chunks)))
    return records


def load_dataset(fasta=FASTA, labels=LABELS):
    """Return ids, seqs, y (int array) in labels.csv order; abort if FASTA order disagrees."""
    records = read_fasta(fasta)
    with open(labels, newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != len(records):
        sys.exit(f"ERROR: {len(records)} FASTA records vs {len(rows)} label rows")
    for i, (row, (sid, _, _)) in enumerate(zip(rows, records)):
        if int(row["index"]) != i or row["uniprot"] not in sid:
            sys.exit(f"ERROR: row {i}: labels.csv uniprot={row['uniprot']} index={row['index']} "
                     f"but FASTA record {i} is {sid}")
    ids = [r[0] for r in records]
    seqs = [r[2] for r in records]
    y = np.array([int(r["label"]) for r in rows], dtype=int)
    return ids, seqs, y


def get_cv_splits(X, y):
    """HELI-Cas folds: training/prepare.py:get_cv_splits (unchanged)."""
    sys.path.insert(0, str(PREPARE_DIR))
    sys.dont_write_bytecode, old = True, sys.dont_write_bytecode
    try:
        import prepare
    finally:
        sys.path.pop(0)
        sys.dont_write_bytecode = old
    return prepare.get_cv_splits(X, y)


def compute_metrics(y_true, y_pred, y_prob):
    from sklearn.metrics import confusion_matrix, f1_score, matthews_corrcoef, roc_auc_score
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    return {
        "macro_f1": f1_score(y_true, y_pred, average="macro"),
        "mcc": matthews_corrcoef(y_true, y_pred),
        "auc_roc": roc_auc_score(y_true, y_prob),
        "acc": (tp + tn) / (tp + tn + fp + fn),
        "sn": tp / (tp + fn) if tp + fn else 0.0,
        "sp": tn / (tn + fp) if tn + fp else 0.0,
        "tp": int(tp), "tn": int(tn), "fp": int(fp), "fn": int(fn),
    }


def cache_path(name):
    os.makedirs(CACHE, exist_ok=True)
    return CACHE / name
