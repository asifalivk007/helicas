"""
aatp.py — AATP (420-d) from a PSI-BLAST ASCII PSSM, as used by CasPro-ESM2.

CasPro-ESM2's train_aatp.csv / test_aatp.csv are POSSUM's `aatp` (featureGenerator.aatp =
aac_pssm + tpc) on the raw integer log-odds part of the PSSM, with no sigmoid or z-scaling:
the first 20 columns of their train_aatp.csv are negative column means (e.g. -0.384) and the
TPC block spans about -30..39. This file re-implements those two POSSUM functions with numpy;
`selftest` checks the result against POSSUM's own code when it is available.

  AAC[j]    = (1/L) * sum_k P[k, j]
  TPC[i, j] = T[i, j] / sum_i' T[i', j],   T[i, j] = sum_{k=1}^{L-1} P[k, i] * P[k+1, j]
  AATP      = AAC (20) ++ TPC flattened row-major, i outer (400)

P is the L x 20 log-odds block (columns A R N D C Q E G H I L K M F P S T W Y V).
Note TPC normalises by the column sum over i (POSSUM's code), which the paper's Eq. 2 prints
ambiguously.
"""

import numpy as np


def read_pssm(path):
    """Return (residues string, L x 20 int log-odds array) from an ASCII PSSM."""
    residues, rows = [], []
    with open(path) as f:
        for line in f:
            parts = line.split()
            # Same row filter as POSSUM
            if len(parts) < 44 or not parts[0].isdigit():
                continue
            residues.append(parts[1])
            rows.append([int(v) for v in parts[2:22]])
    if not rows:
        raise ValueError(f"no PSSM rows in {path}")
    return "".join(residues), np.array(rows, dtype=np.float64)


def aatp(P):
    """P: L x 20 raw log-odds. Returns (420,) float64."""
    L = P.shape[0]
    aac = P.sum(axis=0) / L
    T = P[:-1].T @ P[1:]                      # T[i, j] = sum_k P[k, i] * P[k+1, j]
    col = T.sum(axis=0)                       # sum over i for each j
    with np.errstate(divide="ignore", invalid="ignore"):
        tpc = np.where(col != 0, T / col, 0.0)   # POSSUM would give inf/nan; never seen on real PSSMs
    return np.concatenate([aac, tpc.reshape(-1)])


def possum_aatp(pssm_path, possum_src):
    """Reference value from POSSUM's featureGenerator.aatp (for selftest only)."""
    import sys
    sys.path.insert(0, str(possum_src))
    try:
        from featureGenerator import aatp as _possum
    finally:
        sys.path.pop(0)
    rows = []
    with open(pssm_path) as f:
        for line in f:
            parts = line.split()
            if len(parts) < 44 or not parts[0].isdigit():
                continue
            rows.append([parts[1]] + parts[2:22] + parts[22:42])
    return np.array(_possum(np.array(rows))).ravel()


if __name__ == "__main__":
    # python aatp.py selftest <possum_src_dir> <pssm> [<pssm> ...]
    import sys
    if len(sys.argv) < 4 or sys.argv[1] != "selftest":
        sys.exit("usage: python aatp.py selftest <possum_src_dir> <pssm> [...]")
    worst = 0.0
    for p in sys.argv[3:]:
        ours = aatp(read_pssm(p)[1])
        ref = possum_aatp(p, sys.argv[2])
        d = float(np.max(np.abs(ours - ref)))
        worst = max(worst, d)
        print(f"{p}: shape={ours.shape} max|ours-possum|={d:.3e}")
    print("PASS" if worst < 1e-9 else "FAIL", f"worst={worst:.3e}")
