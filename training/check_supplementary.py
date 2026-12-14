"""
Which proteins' supplementary files (flDPnn CSV, PSIPRED ss2, PSSM, SPINE-X) do not match
their sequence? Uses the extractor's own check (same residue cleaning).

  python training/check_supplementary.py data/training_set/cas_sequences.fasta training/features
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
from Bio import SeqIO
from cas_feature_extract import STD_AA, check_supplementary, sanitize

fasta, outdir = sys.argv[1], Path(sys.argv[2])
seqs = {}
for r in SeqIO.parse(fasta, "fasta"):
    raw = "".join(c for c in str(r.seq).upper() if c.isalpha())
    seqs[sanitize(r.id)] = "".join(c if c in STD_AA else "A" for c in raw)
supp = outdir / "supplementary_files"
dirs = {k: supp / k for k in ("csv", "ss2", "pssm", "spx")}
kinds = [k for k in dirs if dirs[k].is_dir() and any(dirs[k].iterdir())]
bad = check_supplementary(list(seqs), seqs, dirs, kinds)
print(f"{len(seqs)} sequences; checked: {kinds}")
for k in kinds:
    v = bad.get(k, [])
    print(f"\n{k}: {len(v)} problem(s)")
    for sid, why in v:
        print(f"   {sid:40s} {why}")
