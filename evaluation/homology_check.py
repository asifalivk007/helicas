"""
Sequence identity between the training set and each independent test set, and
duplicates inside each test set, computed with real alignments.

  python evaluation/homology_check.py --train data/training_set/cas_sequences.fasta
      --test data/test_sets/D1.fasta data/test_sets/D2.fasta --out homology

For every test sequence: best training hit (global alignment, BLOSUM62, gap -10/-0.5),
identity = identical positions / length of the shorter sequence. Every pair is aligned; the
reported training protein is the one with the highest identity.

Writes, per test set:
  <set>_homology.tsv          test_id, label, best training hit, identity, coverage
  <set>_duplicates.txt        second copies of identical sequences within the set
Only duplicates are removed from evaluation (list fixed before HELI-Cas was evaluated).
Homologs of training proteins are kept.
"""
import argparse
from pathlib import Path

from Bio import Align
from Bio.Align import substitution_matrices


def read(fn):
    out, h, s = [], None, []
    for l in open(fn):
        l = l.strip()
        if l.startswith(">"):
            if h:
                out.append((h, "".join(s).upper()))
            h, s = l[1:].split()[0], []
        elif l:
            s.append(l)
    out.append((h, "".join(s).upper()))
    return out


def kmers(s, k=3):
    return {s[i:i + k] for i in range(len(s) - k + 1)}


ap = argparse.ArgumentParser()
ap.add_argument("--train", required=True)
ap.add_argument("--test", nargs="+", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--thresholds", nargs="+", type=float, default=[0.4, 0.9])
ap.add_argument("--prefilter", type=float, default=0.0,
                help="align only pairs that share at least this fraction of 3-mers (0 = align all; any filter misses homologs)")
a = ap.parse_args()
out = Path(a.out); out.mkdir(parents=True, exist_ok=True)

aligner = Align.PairwiseAligner()
aligner.substitution_matrix = substitution_matrices.load("BLOSUM62")
aligner.mode = "global"
aligner.open_gap_score, aligner.extend_gap_score = -10, -0.5
aligner.end_gap_score = 0          # free end gaps: fragments/domains are not penalised


def identity(x, y):
    aln = aligner.align(x, y)[0]
    ident = sum(1 for (a0, a1), (b0, b1) in zip(*aln.aligned) for i in range(a1 - a0) if x[a0 + i] == y[b0 + i])
    covered = sum(a1 - a0 for a0, a1 in aln.aligned[0])
    return ident / min(len(x), len(y)), covered / min(len(x), len(y))


train = read(a.train)
tk = [kmers(s) for _, s in train]
for test_fn in a.test:
    name = Path(test_fn).stem
    test = read(test_fn)
    rows = []
    for tid, ts in test:
        k = kmers(ts)
        best = ("-", 0.0, 0.0)
        for (rid, rs), rk in zip(train, tk):
            if a.prefilter and len(k & rk) / max(1, min(len(k), len(rk))) < a.prefilter:
                continue
            idn, cov = identity(ts, rs)
            if idn > best[1]:
                best = (rid, idn, cov)
        label = "NonCas" if "noncas" in tid.lower() else "Cas"
        rows.append((tid, label, *best))
    with open(out / f"{name}_homology.tsv", "w") as fh:
        fh.write("test_id\tlabel\tbest_training_hit\tidentity\tcoverage\n")
        for r in rows:
            fh.write(f"{r[0]}\t{r[1]}\t{r[2]}\t{r[3]:.3f}\t{r[4]:.3f}\n")
    seen, dups = {}, []
    for tid, ts in test:
        if ts in seen:
            dups.append((tid, seen[ts]))
        else:
            seen[ts] = tid
    (out / f"{name}_duplicates.txt").write_text("".join(f"{d}\t# identical to {o}\n" for d, o in dups))
    print(f"\n== {name}: {len(test)} sequences, {len(dups)} duplicate(s) within the set: {dups}")
    for t in a.thresholds:
        hits = [r for r in rows if r[3] >= t]
        cas = sum(r[1] == "Cas" for r in hits)
        print(f"   identity >= {t:.0%} to a training protein: {len(hits)} ({cas} Cas, {len(hits) - cas} NonCas)")
    top = sorted(rows, key=lambda r: -r[3])[:8]
    print("   highest:", ", ".join(f"{r[0]}~{r[2].split('|')[-1]} {r[3]:.2f}" for r in top))
