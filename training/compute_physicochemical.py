"""
Compute 14 physicochemical properties of the 330 training proteins (Biopython).

  cd training && python compute_physicochemical.py

Output: data/physico_features.npy  shape (330, 14), rows in FASTA order.
Columns: length, molecular weight, isoelectric point, GRAVY, instability index, aromaticity,
helix / turn / sheet fraction, charge at pH 7, molar extinction coefficient (reduced, oxidized),
their ratio (oxidized / (reduced + 1)), average residue weight.
"""

import sys
import numpy as np
from pathlib import Path
from Bio import SeqIO
from Bio.SeqUtils.ProtParam import ProteinAnalysis

FASTA = Path("../data/training_set/cas_sequences.fasta")
OUT   = Path("data/physico_features.npy")

LABELS = Path("data/labels.npy")


def compute_for_sequence(seq_str: str) -> list:
    """Compute 14 physicochemical properties. Returns list of floats."""
    # Replace non-standard amino acids with A (ProteinAnalysis can't handle them)
    std_aa = set("ACDEFGHIKLMNPQRSTVWY")
    clean = "".join(aa if aa.upper() in std_aa else "A" for aa in seq_str.upper())
    if len(clean) == 0:
        return [0.0] * 14

    pa = ProteinAnalysis(clean)

    try:
        mw = pa.molecular_weight()
    except Exception:
        mw = 0.0

    try:
        pi = pa.isoelectric_point()
    except Exception:
        pi = 7.0

    try:
        gravy = pa.gravy()
    except Exception:
        gravy = 0.0

    try:
        instab = pa.instability_index()
    except Exception:
        instab = 0.0

    try:
        arom = pa.aromaticity()
    except Exception:
        arom = 0.0

    try:
        helix, turn, sheet = pa.secondary_structure_fraction()
    except Exception:
        helix = turn = sheet = 0.0

    try:
        charge = pa.charge_at_pH(7.0)
    except Exception:
        charge = 0.0

    try:
        ext_red, ext_ox = pa.molar_extinction_coefficient()
    except Exception:
        ext_red = ext_ox = 0.0

    length = len(clean)
    ext_ratio = ext_ox / (ext_red + 1.0)
    avg_res_w = mw / max(length, 1)

    return [
        float(length),
        float(mw),
        float(pi),
        float(gravy),
        float(instab),
        float(arom),
        float(helix),
        float(turn),
        float(sheet),
        float(charge),
        float(ext_red),
        float(ext_ox),
        float(ext_ratio),
        float(avg_res_w),
    ]


def main():
    if not FASTA.exists():
        print(f"ERROR: FASTA not found: {FASTA}")
        sys.exit(1)

    records = list(SeqIO.parse(str(FASTA), "fasta"))
    print(f"Loaded {len(records)} sequences from {FASTA}")

    y = np.load(str(LABELS))
    print(f"Labels: {y.shape}, positives={y.sum()}, negatives={(y==0).sum()}")

    if len(records) != len(y):
        print(f"ERROR: FASTA has {len(records)} seqs but labels has {len(y)} entries")
        sys.exit(1)

    features = []
    for i, rec in enumerate(records):
        props = compute_for_sequence(str(rec.seq))
        features.append(props)
        if (i + 1) % 50 == 0:
            print(f"  Processed {i+1}/{len(records)}")

    X = np.array(features, dtype=np.float32)
    print(f"\nPhysicochemical feature matrix: {X.shape}")
    print(f"Feature stats (mean ± std per column):")
    feat_names = [
        "length", "mol_weight", "isoelec_pt", "gravy", "instability",
        "aromaticity", "helix_frac", "turn_frac", "sheet_frac",
        "charge_pH7", "ext_reduced", "ext_oxidized", "ext_ratio", "avg_res_w"
    ]
    for j, name in enumerate(feat_names):
        col = X[:, j]
        print(f"  {name:18s}: {col.mean():10.4f} ± {col.std():8.4f}  "
              f"[{col.min():.4f}, {col.max():.4f}]")

    # Check discriminative signal: mean per class
    print("\nPer-class means (Cas+ vs Non-Cas):")
    for j, name in enumerate(feat_names):
        pos_mean = X[y == 1, j].mean()
        neg_mean = X[y == 0, j].mean()
        print(f"  {name:18s}: Cas+={pos_mean:8.3f}  Non-Cas={neg_mean:8.3f}  "
              f"diff={abs(pos_mean - neg_mean):.3f}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    np.save(str(OUT), X)
    print(f"\nSaved: {OUT}  shape={X.shape}")


if __name__ == "__main__":
    main()
