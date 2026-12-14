"""
extract_aatp.py — AATP (420-d) for the 330 training proteins from their PSI-BLAST PSSMs.

PSSM files are <sanitize(fasta id)>.pssm (naming of app/cas_feature_extract.py). A missing
PSSM, or a PSSM whose residues differ from the sequence (after the X/B/Z/U/O/J -> A
replacement), aborts the run (no zero-filling).

Usage:
  python extract_aatp.py [--pssm-dir DIR]   -> cache/aatp_330.npy + .ids.txt
"""

import argparse
import re
import sys
from pathlib import Path

import numpy as np

from aatp import aatp, read_pssm
from common import DEFAULT_PSSM_DIR, cache_path, load_dataset, sanitize

# The extractor replaces X/B/Z/U/O/J by A before PSI-BLAST.
NONSTD = re.compile("[XBZUOJ]")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pssm-dir", type=Path, default=DEFAULT_PSSM_DIR)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    out = cache_path("aatp_330.npy")
    if out.exists() and not args.force:
        sys.exit(f"{out} exists (use --force to recompute)")

    ids, seqs, _ = load_dataset()
    rows, problems = [], []
    for sid, seq in zip(ids, seqs):
        p = args.pssm_dir / f"{sanitize(sid)}.pssm"
        if not p.exists():
            problems.append(f"missing {p}")
            continue
        residues, P = read_pssm(p)
        if residues != NONSTD.sub("A", seq):
            problems.append(f"{p.name}: PSSM residues (L={len(residues)}) != sequence (L={len(seq)})")
            continue
        rows.append(aatp(P))
    if problems:
        print("\n".join(problems[:20]))
        sys.exit(f"ERROR: {len(problems)} protein(s) without a usable PSSM — nothing written")

    X = np.array(rows, dtype=np.float32)
    assert X.shape == (len(ids), 420) and np.isfinite(X).all()
    np.save(out, X)
    out.with_suffix(".ids.txt").write_text("\n".join(ids) + "\n")
    print(f"Saved {X.shape} -> {out}  (PSSMs from {args.pssm_dir})")
    print(f"  AAC block range {X[:, :20].min():.2f}..{X[:, :20].max():.2f}, "
          f"TPC block range {X[:, 20:].min():.2f}..{X[:, 20:].max():.2f}")


if __name__ == "__main__":
    main()
