"""
Compute HMM domain features for the 330 training proteins with pyhmmer hmmsearch against
  1. Pfam-A (release 38.1)
  2. PGAP HMMs (release 19.0, includes TIGRFAMs)

  cd training && python compute_hmm_features.py      # databases in ../hmm_databases or $CAS_HMM_DB

Output: data/hmm_features.npy  shape (330, n_fam*3 + 5), data/hmm_family_ids.txt

Feature layout (per HMM family accession):
  [0 : n_fam]         presence (1/0)
  [n_fam : 2*n_fam]   best log10(E-value)    (0 = absent)
  [2*n_fam : 3*n_fam] best bit score         (0 = absent)
  [3*n_fam + 0]       total_hits
  [3*n_fam + 1]       unique_families
  [3*n_fam + 2]       coverage_ratio
  [3*n_fam + 3]       cas_specificity_score
  [3*n_fam + 4]       log10_cas_best_evalue
"""

import sys, os, math, time, argparse, pickle
import numpy as np
from pathlib import Path
from collections import defaultdict

import pyhmmer
from pyhmmer.plan7 import HMMFile
from pyhmmer.easel import TextSequenceBlock, Alphabet, TextSequence
from Bio import SeqIO

# ── Paths ─────────────────────────────────────────────────────────────────────
FASTA      = Path("../data/training_set/cas_sequences.fasta")
DB_DIR     = Path(os.environ.get(
    "CAS_HMM_DB",
    str(Path(__file__).resolve().parent.parent / "hmm_databases"),
))
PFAM_HMM   = DB_DIR / "Pfam-A.hmm"          # 2.0 GB
PGAP_HMM   = DB_DIR / "PGAP_combined.hmm"   # 2.6 GB
OUT_DIR    = Path("data")
CACHE_FILE = OUT_DIR / "hmm_scan_raw.pkl"

# ── Known Cas-associated family accessions ────────────────────────────────────
CAS_HMM_FAMILIES = {
    "PF01867",              # Cas1 integrase
    "PF09707",              # Cas2 endoribonuclease
    "PF09544",              # Cas5 RAMP
    "PF01881",              # Cas6 RAMP
    "PF05729",              # Cas7 RAMP
    "PF13842", "PF16595",   # Cas9 effector
    "PF09858",              # Cas10 large subunit
    "PF13395",              # Cas12 (Cpf1)
    "PF04398",              # RAMP superfamily
    "PF01966",              # HD domain (Cas3 nuclease)
    "PF01844",              # HNH endonuclease
    "PF02022",              # RuvC-like
    "PF05168",              # HEPN (Cas13)
    "PF05866",              # DinG / Cas3-related
    "PF09586",              # Cascade Csy complex
    "PF01930",              # Cas4 RecB-like
    "TIGR01587",            # Cas3 helicase core
    "TIGR01573",            # Cas2
    "TIGR01581",            # Cas1
    "TIGR01596",            # Cas4
    "TIGR02165",            # Cas3 HD domain
    "TIGR01874",            # CRISPR-assoc
    "TIGR02597",            # CRISPR-assoc
    "TIGR02621",            # CRISPR-assoc
    "TIGR03983",            # CRISPR-assoc
}


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--evalue", type=float, default=1e-5)
    p.add_argument("--out",    default=str(OUT_DIR / "hmm_features.npy"))
    p.add_argument("--cache",  action="store_true", help="Reuse cached scan results")
    return p.parse_args()


def load_sequences():
    records = list(SeqIO.parse(str(FASTA), "fasta"))
    seqs = ["".join(aa if aa in "ACDEFGHIKLMNPQRSTVWY" else "X"
                    for aa in str(r.seq).upper())
            for r in records]
    print(f"Loaded {len(seqs)} sequences")
    return seqs


def make_digital_block(sequences):
    alphabet = Alphabet.amino()
    block = TextSequenceBlock([
        TextSequence(name=f"seq{i}".encode(), sequence=s.encode())
        for i, s in enumerate(sequences)
    ]).digitize(alphabet)
    return block, alphabet


def scan_db_hmmsearch(db_path, digital_seqs, evalue_cutoff, db_name, cpus=8):
    """
    Scan all 330 sequences against an HMM database using hmmsearch.
    hmmsearch = iterate over HMM profiles, find matching sequences.
    Returns dict: seq_idx (int) -> list of (accession, name, score, evalue, env_from, env_to)
    """
    db_path = Path(db_path)
    if not db_path.exists():
        print(f"  WARNING: {db_name} not found at {db_path}, skipping", flush=True)
        return {}

    t0 = time.time()
    print(f"\nScanning against {db_name} ({db_path.stat().st_size/1e9:.1f} GB) ...", flush=True)

    results = defaultdict(list)
    n_hmms = 0
    n_hits = 0

    with HMMFile(str(db_path)) as hf:
        for top_hits in pyhmmer.hmmer.hmmsearch(hf, digital_seqs, cpus=cpus,
                                                 E=evalue_cutoff, domE=evalue_cutoff):
            # top_hits.query is the HMM profile
            q = top_hits.query
            q_acc  = q.accession if q.accession else ""
            q_name = q.name if isinstance(q.name, str) else q.name.decode()
            # Strip version suffix from accession (e.g. "PF01867.22" → "PF01867")
            fid = q_acc.split(".")[0] if q_acc else q_name

            n_hmms += 1
            if n_hmms % 2000 == 0:
                elapsed = time.time() - t0
                print(f"  {db_name}: {n_hmms} HMMs processed, {n_hits} hits  ({elapsed:.0f}s)", flush=True)

            for hit in top_hits:
                if hit.evalue > evalue_cutoff:
                    continue
                # hit.name is the sequence name (b"seq0" or "seq0")
                h_name = hit.name if isinstance(hit.name, str) else hit.name.decode()
                try:
                    seq_idx = int(h_name.replace("seq", ""))
                except ValueError:
                    continue
                for dom in hit.domains.included:
                    results[seq_idx].append((
                        fid,
                        q_name,
                        float(dom.score),
                        float(hit.evalue),
                        int(dom.env_from),
                        int(dom.env_to),
                    ))
                    n_hits += 1

    elapsed = time.time() - t0
    print(f"  Done: {n_hmms} HMMs, {n_hits} domain hits in {len(results)} sequences  ({elapsed:.0f}s)", flush=True)
    return dict(results)


def build_feature_matrix(all_hits, sequences, n_seqs):
    # Collect all unique family IDs
    fids = sorted({fid for hits in all_hits.values() for fid, *_ in hits if fid})
    fid2j = {fid: j for j, fid in enumerate(fids)}
    n_fam = len(fids)

    print(f"\nBuilding feature matrix: {n_seqs} seqs × {n_fam} families")
    print(f"  Layout: {n_fam}×3 + 5 = {n_fam*3+5} total features")

    presence   = np.zeros((n_seqs, n_fam), dtype=np.float32)
    best_loge  = np.zeros((n_seqs, n_fam), dtype=np.float32)
    best_score = np.zeros((n_seqs, n_fam), dtype=np.float32)
    best_ev    = np.ones((n_seqs,  n_fam), dtype=np.float64)

    total_hits = np.zeros(n_seqs, dtype=np.float32)
    uniq_fams  = np.zeros(n_seqs, dtype=np.float32)
    coverage   = np.zeros(n_seqs, dtype=np.float32)
    cas_score  = np.zeros(n_seqs, dtype=np.float32)
    cas_bev    = np.zeros(n_seqs, dtype=np.float32)

    for seq_idx, hits in all_hits.items():
        covered   = set()
        cas_evs   = []
        for fid, name, score, evalue, env_from, env_to in hits:
            if not fid or fid not in fid2j:
                continue
            j = fid2j[fid]
            presence[seq_idx, j] = 1.0
            if evalue < best_ev[seq_idx, j]:
                best_ev[seq_idx, j] = evalue
            if score > best_score[seq_idx, j]:
                best_score[seq_idx, j] = score
            covered.update(range(env_from, env_to + 1))
            total_hits[seq_idx] += 1
            if fid in CAS_HMM_FAMILIES:
                cas_score[seq_idx] += score
                cas_evs.append(evalue)

        uniq_fams[seq_idx]  = presence[seq_idx].sum()
        coverage[seq_idx]   = len(covered) / max(len(sequences[seq_idx]), 1)
        if cas_evs:
            cas_bev[seq_idx] = math.log10(min(cas_evs) + 1e-300)

    # log10 E-values where hits exist
    for i in range(n_seqs):
        for j in range(n_fam):
            if best_ev[i, j] < 1.0:
                best_loge[i, j] = math.log10(best_ev[i, j] + 1e-300)

    X = np.concatenate([
        presence,
        best_loge,
        best_score,
        total_hits.reshape(-1, 1),
        uniq_fams.reshape(-1, 1),
        coverage.reshape(-1, 1),
        cas_score.reshape(-1, 1),
        cas_bev.reshape(-1, 1),
    ], axis=1).astype(np.float32)
    return X, fids


def print_stats(X, y, fids):
    n_fam = len(fids)
    print(f"\nHMM feature matrix: {X.shape}")

    pos_r = X[y == 1, :n_fam].mean(axis=0)
    neg_r = X[y == 0, :n_fam].mean(axis=0)
    diff  = np.abs(pos_r - neg_r)
    top25 = np.argsort(diff)[::-1][:25]

    print("\nTop 25 most discriminative HMM families:")
    print(f"  {'Family':25s} {'Cas+%':7s} {'Non-%':7s} {'|Diff|':7s}")
    for j in top25:
        fid  = fids[j]
        flag = " ← CAS" if fid in CAS_HMM_FAMILIES else ""
        print(f"  {fid:25s} {pos_r[j]*100:6.1f}% {neg_r[j]*100:6.1f}% {diff[j]*100:6.1f}%{flag}")

    print("\nSummary feature stats (Cas+ vs Non-Cas):")
    names = ["total_hits", "unique_fams", "coverage", "cas_score", "cas_log10e"]
    for k, nm in enumerate(names):
        col = n_fam * 3 + k
        pm = X[y == 1, col].mean(); nm2 = X[y == 0, col].mean()
        print(f"  {nm:20s}: Cas+={pm:10.3f}  Non-={nm2:10.3f}  diff={abs(pm-nm2):.3f}")


def main():
    args = parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    sequences = load_sequences()
    n_seqs = len(sequences)
    y = np.load("data/labels.npy")

    if args.cache and CACHE_FILE.exists():
        print(f"Loading cache: {CACHE_FILE}")
        with open(str(CACHE_FILE), "rb") as f:
            all_hits = pickle.load(f)
    else:
        digital_seqs, _ = make_digital_block(sequences)
        all_hits = defaultdict(list)

        for db_path, db_name in [(PFAM_HMM, "Pfam-A"), (PGAP_HMM, "PGAP/TIGRFAMs")]:
            hits = scan_db_hmmsearch(db_path, digital_seqs, args.evalue, db_name)
            for k, v in hits.items():
                all_hits[k].extend(v)

        with open(str(CACHE_FILE), "wb") as f:
            pickle.dump(dict(all_hits), f)
        print(f"\nCache saved: {CACHE_FILE}")

    X, fids = build_feature_matrix(dict(all_hits), sequences, n_seqs)
    print_stats(X, y, fids)

    # Save family list for interpretability
    fam_list = OUT_DIR / "hmm_family_ids.txt"
    with open(str(fam_list), "w") as f:
        for fid in fids:
            f.write(fid + "\n")
    print(f"Family list: {fam_list}")

    np.save(args.out, X)
    print(f"Saved: {args.out}  shape={X.shape}")


if __name__ == "__main__":
    main()
