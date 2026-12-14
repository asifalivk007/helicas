"""
predict_from_fasta.py: Cas / non-Cas prediction from a FASTA file with the HELI-Cas model.

Steps
-----
  1. ProFeatX/iFeature, evolutionary-profile, structure and disorder features
     (cas_feature_extract.py: only the modules the model uses)
  2. Physicochemical features (Biopython)
  3. Global HMM features (pyhmmer hmmsearch against Pfam-A and PGAP)
  4. phmmer similarity to the training Cas proteins, and prediction with the five fold
     models (majority vote)

Usage
-----
  python app/predict_from_fasta.py query.fasta --output results.tsv --threads 8

Output columns: sequence_id, prediction (1 = Cas), label, probability (mean of the five fold
models), fold_votes (number of fold models that vote Cas; three or more = Cas).

Requirements: the Python environment of environment.yml, and the containers, databases and
SPINE-X / flDPnn folders described in containers/README.md, all under --base_dir
(default: the repository root). Sequences must have at least 85 residues.
"""

import os
import sys
import argparse
import math
import time
import logging
import tempfile
import shutil
from pathlib import Path
from collections import defaultdict

import numpy as np
import pandas as pd
from Bio import SeqIO
from Bio.SeqUtils.ProtParam import ProteinAnalysis

# ── Defaults ──────────────────────────────────────────────────────────────────

DEFAULT_BASE_DIR  = str(Path(__file__).resolve().parent.parent)
DEFAULT_MODEL_DIR = str(Path(__file__).resolve().parent.parent / "model")
DEFAULT_HMM_DIR   = str(Path(__file__).resolve().parent.parent / "hmm_databases")
DEFAULT_THREADS   = 4

logger = logging.getLogger(__name__)


# ── Step 1: Feature extraction ────────────────────────────────────────────────

def extraction_settings(model_dir):
    """(pos_len, tools_sif) recorded in the model's metadata.json."""
    import json as _json
    with open(Path(model_dir) / "metadata.json") as fh:
        meta = _json.load(fh)
    return int(meta["pos_len"]), meta.get("tools_sif")


def run_feature_extraction(fasta_path, work_dir, base_dir, threads, logger, model_dir,
                           blast_db=None, blastdb_dir=None):
    """
    Run cas_feature_extract.py, the program the training features were computed with, for the
    modules the model needs and with the model's fixed pos_len. Returns the path of the
    combined feature TSV.
    """
    pos_len, tools_sif = extraction_settings(model_dir)
    script = Path(__file__).resolve().parent / "cas_feature_extract.py"
    extra = ["--modules", "@" + str(Path(model_dir) / "all_feature_names.json"), "--pos_len", str(pos_len)]
    if tools_sif:   # the container image the model's training features came from
        sif = Path(base_dir) / "containers" / tools_sif
        if not sif.exists():
            raise FileNotFoundError(f"model was trained with container {tools_sif}, not found: {sif}")
        extra += ["--tools_sif", str(sif)]

    import subprocess
    cmd = [
        sys.executable, str(script),
        str(fasta_path),
        str(work_dir),
        "--base_dir", str(base_dir),
        "--threads", str(threads),
    ] + extra
    if blast_db:
        cmd += ["--blast_db", str(blast_db)]
    if blastdb_dir:
        cmd += ["--blastdb_dir", str(blastdb_dir)]
    logger.info(f"Running feature extraction: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        logger.error(f"Feature extraction stdout:\n{result.stdout}")
        logger.error(f"Feature extraction stderr:\n{result.stderr}")
        raise RuntimeError(f"Feature extraction failed (exit code {result.returncode})")
    logger.info("Feature extraction complete.")

    # Find the combined TSV output
    tsv_path = Path(work_dir) / (Path(fasta_path).stem + "_combined_features.tsv")
    if not tsv_path.exists():
        raise FileNotFoundError(f"Expected combined features TSV not found: {tsv_path}")
    return tsv_path


def filter_tsv_to_required(tsv_path, model_dir, logger):
    """
    Stream the combined TSV and write a version containing only the model-required
    feature columns.  Operates line-by-line so the full file is never loaded into
    memory.  Returns the path to the filtered TSV.
    """
    import json as _json

    feat_json = Path(model_dir) / "all_feature_names.json"
    if not feat_json.exists():
        return tsv_path          # no filter available — fall back to full TSV

    with open(str(feat_json)) as fj:
        required = set(_json.load(fj)["feature_names"])

    with open(str(tsv_path)) as fh:
        header_line = fh.readline().rstrip('\n')

    header = header_line.split('\t')
    keep_idx = [0] + [i for i, c in enumerate(header) if c in required]
    logger.info(f"  Pre-filtering TSV: {len(keep_idx)-1} required columns of {len(header)-1} total.")

    filtered_path = tsv_path.with_name(tsv_path.stem + "_selected.tsv")
    with open(str(tsv_path)) as fin, open(str(filtered_path), 'w') as fout:
        for line in fin:
            fields = line.rstrip('\n').split('\t')
            fout.write('\t'.join(fields[i] for i in keep_idx) + '\n')

    logger.info(f"  Filtered TSV written: {filtered_path.name} ({len(keep_idx)-1} cols)")
    return filtered_path


# ── Step 2: Physicochemical features ──────────────────────────────────────────

_STD_AA = set("ACDEFGHIKLMNPQRSTVWY")

def compute_physico_for_sequence(seq_str):
    """Compute 14 physicochemical properties. Returns dict."""
    clean = "".join(aa if aa.upper() in _STD_AA else "A" for aa in seq_str.upper())
    if not clean:
        return {n: 0.0 for n in _PHYSICO_NAMES}
    pa = ProteinAnalysis(clean)
    try:    mw    = pa.molecular_weight()
    except: mw    = 0.0
    try:    pi    = pa.isoelectric_point()
    except: pi    = 7.0
    try:    gravy = pa.gravy()
    except: gravy = 0.0
    try:    inst  = pa.instability_index()
    except: inst  = 0.0
    try:    arom  = pa.aromaticity()
    except: arom  = 0.0
    try:    h, t, s = pa.secondary_structure_fraction()
    except: h = t = s = 0.0
    try:    charge = pa.charge_at_pH(7.0)
    except: charge = 0.0
    try:    er, eo = pa.molar_extinction_coefficient()
    except: er = eo = 0.0
    L = len(clean)
    return {
        "physico_length":                float(L),
        "physico_molecular_weight":       float(mw),
        "physico_isoelectric_point":      float(pi),
        "physico_gravy":                  float(gravy),
        "physico_instability_index":      float(inst),
        "physico_aromaticity":            float(arom),
        "physico_helix_fraction":         float(h),
        "physico_turn_fraction":          float(t),
        "physico_sheet_fraction":         float(s),
        "physico_charge_pH7":             float(charge),
        "physico_extinction_reduced":     float(er),
        "physico_extinction_oxidized":    float(eo),
        "physico_molar_extinction_ratio": float(eo / (er + 1.0)),
        "physico_avg_residue_weight":     float(mw / max(L, 1)),
    }

_PHYSICO_NAMES = list(compute_physico_for_sequence("A").keys())


def compute_physico_features(seq_ids, seq_strs, logger):
    """Compute physicochemical features for all sequences. Returns dict {name: array(n,)}."""
    logger.info(f"Computing physicochemical features for {len(seq_strs)} sequences...")
    rows = [compute_physico_for_sequence(s) for s in seq_strs]
    return {name: np.array([r[name] for r in rows], dtype=np.float64)
            for name in _PHYSICO_NAMES}


# ── Step 3: HMM global features ───────────────────────────────────────────────

CAS_HMM_FAMILIES = {
    "PF01867", "PF09707", "PF09544", "PF01881", "PF05729",
    "PF13842", "PF16595", "PF09858", "PF13395", "PF04398",
    "PF01966", "PF01844", "PF02022", "PF05168", "PF05866",
    "PF09586", "PF01930",
    "TIGR01587", "TIGR01573", "TIGR01581", "TIGR01596",
    "TIGR02165", "TIGR01874", "TIGR02597", "TIGR02621", "TIGR03983",
}

# Number of sequences in the training HMM scan (compute_hmm_features.py ran
# hmmsearch over the full 330-sequence training FASTA as one block). Passed as
# hmmsearch's Z so inference E-values match the scale the model was trained on.
HMM_TRAINING_Z = 330


def compute_hmm_global_features(seq_ids, seq_strs, hmm_dir, evalue=1e-5, cpus=8,
                                  logger=None):
    """
    Compute 5 global HMM features per sequence:
      hmm_total_hits, hmm_unique_families, hmm_coverage,
      hmm_cas_specificity_score, hmm_log10_cas_best_evalue

    Returns dict {name: array(n,)}.
    """
    import pyhmmer
    from pyhmmer.plan7 import HMMFile
    from pyhmmer.easel import TextSequenceBlock, Alphabet, TextSequence

    if logger:
        logger.info(f"Computing HMM global features for {len(seq_strs)} sequences...")

    hmm_dir = Path(hmm_dir)
    pfam_path = hmm_dir / "Pfam-A.hmm"
    pgap_path = hmm_dir / "PGAP_combined.hmm"

    # Build digital sequence block
    alph = Alphabet.amino()
    clean_seqs = [
        "".join(aa if aa in "ACDEFGHIKLMNPQRSTVWY" else "X" for aa in s.upper())
        for s in seq_strs
    ]
    digital = TextSequenceBlock([
        TextSequence(name=f"seq{i}".encode(), sequence=s)
        for i, s in enumerate(clean_seqs)
    ]).digitize(alph)

    n = len(seq_strs)
    total_hits   = np.zeros(n, dtype=np.float32)
    uniq_fams    = np.zeros(n, dtype=np.float32)
    coverage     = np.zeros(n, dtype=np.float32)
    cas_score    = np.zeros(n, dtype=np.float32)
    cas_best_ev  = np.ones(n, dtype=np.float64)   # 1.0 = absent (log10(1)=0)

    # Track covered residues per sequence for coverage ratio
    covered_res = [set() for _ in range(n)]
    seen_fams   = [set() for _ in range(n)]

    def scan_one_db(db_path, db_name):
        if not db_path.exists():
            if logger:
                logger.warning(f"HMM database not found: {db_path}, skipping")
            return
        if logger:
            logger.info(f"  Scanning {db_name}...")
        with HMMFile(str(db_path)) as hf:
            # Z fixes the E-value scale to the training scan, which searched all
            # HMM_TRAINING_Z training sequences in one block. Without it pyhmmer
            # uses Z = sequences in this run (1 for a web job), making E-values
            # ~330x smaller than in training and batch-size dependent.
            for top_hits in pyhmmer.hmmer.hmmsearch(hf, digital, cpus=cpus,
                                                     E=evalue, domE=evalue,
                                                     Z=HMM_TRAINING_Z):
                q = top_hits.query
                q_acc = q.accession.decode() if isinstance(q.accession, (bytes, bytearray)) else (q.accession or "")
                q_name = q.name.decode() if isinstance(q.name, (bytes, bytearray)) else q.name
                fid = q_acc.split(".")[0] if q_acc else q_name

                for hit in top_hits:
                    if hit.evalue > evalue:
                        continue
                    h_name = hit.name if isinstance(hit.name, str) else hit.name.decode()
                    try:
                        si = int(h_name.replace("seq", ""))
                    except ValueError:
                        continue
                    for dom in hit.domains.included:
                        total_hits[si]  += 1
                        seen_fams[si].add(fid)
                        covered_res[si].update(range(int(dom.env_from), int(dom.env_to) + 1))
                        if fid in CAS_HMM_FAMILIES:
                            cas_score[si] += float(dom.score)
                            if hit.evalue < cas_best_ev[si]:
                                cas_best_ev[si] = hit.evalue

    scan_one_db(pfam_path, "Pfam-A")
    scan_one_db(pgap_path, "PGAP/TIGRFAMs")

    for i in range(n):
        uniq_fams[i] = len(seen_fams[i])
        coverage[i]  = len(covered_res[i]) / max(len(clean_seqs[i]), 1)

    # log10 of best Cas E-value (0 where no Cas HMM hit)
    log10_cas_ev = np.where(
        cas_best_ev < 1.0,
        np.log10(cas_best_ev + 1e-300),
        0.0
    ).astype(np.float32)

    if logger:
        logger.info(f"  HMM global features computed.")

    return {
        "hmm_total_hits":            total_hits.astype(np.float64),
        "hmm_unique_families":       uniq_fams.astype(np.float64),
        "hmm_coverage":              coverage.astype(np.float64),
        "hmm_cas_specificity_score": cas_score.astype(np.float64),
        "hmm_log10_cas_best_evalue": log10_cas_ev.astype(np.float64),
    }


# ── Step 4: Assemble features dict ────────────────────────────────────────────

def _sanitize_id(sid):
    """Same rule cas_feature_extract.sanitize uses for per-sequence file names."""
    return "".join(c if c.isalnum() or c in ('-', '_') else '_' for c in str(sid))


def build_features_dict(tsv_path, physico_dict, hmm_dict, logger, model_dir=None, fasta_ids=None):
    """
    Merge extracted TSV features with physicochemical and HMM global features.
    Returns (seq_ids, dict {feature_name: np.ndarray(n,)}).

    physico_dict / hmm_dict are in FASTA order. The TSV rows carry sanitized IDs; when
    fasta_ids is given they are matched to the FASTA by ID before the blocks are combined,
    and the returned seq_ids are the original FASTA IDs.
    """
    from collections import defaultdict
    import json as _json

    logger.info(f"Loading extraction TSV: {tsv_path}")

    # Load required feature names for physico/HMM filtering
    required = None
    if model_dir is not None:
        feat_json = Path(model_dir) / "all_feature_names.json"
        if feat_json.exists():
            with open(feat_json) as fj:
                required = set(_json.load(fj)["feature_names"])

    # TSV is already pre-filtered to required columns by filter_tsv_to_required()
    df = pd.read_csv(str(tsv_path), sep="\t")
    name_col = df.columns[0]  # 'name' or '#'
    seq_ids_raw = df[name_col].tolist()
    n_raw = len(seq_ids_raw)
    logger.info(f"  {n_raw} sequences, {df.shape[1]-1} extracted features")

    # ── Handle ProFeatX/iFeature ID mismatch ─────────────────────────────────
    # ProFeatX sanitizes FASTA IDs (replaces '|' → '_') while iFeature keeps
    # the original IDs.  The outer-join combine step produces TWO rows per
    # sequence when the IDs differ.  Detect and merge such row pairs by
    # comparing normalised (sanitized) forms, then use the original (pipe-
    # containing) ID as the canonical name so it matches the input FASTA.
    norm_ids = [sid.replace('|', '_') for sid in seq_ids_raw]
    groups: dict = defaultdict(list)
    for i, n_id in enumerate(norm_ids):
        groups[n_id].append(i)

    if any(len(v) > 1 for v in groups.values()):
        logger.info("  Detected ID-mismatch rows (ProFeatX vs iFeature); merging.")
        merged_rows = []
        for _, idxs in groups.items():
            if len(idxs) == 1:
                merged_rows.append(df.iloc[idxs[0]].copy())
            else:
                # Prefer the ID that contains '|' (original FASTA ID) as canonical
                originals = [i for i in idxs if '|' in seq_ids_raw[i]]
                canonical_id = seq_ids_raw[originals[0]] if originals else seq_ids_raw[idxs[0]]
                merged = df.iloc[idxs[0]].copy()
                for i in idxs[1:]:
                    other = df.iloc[i]
                    mask = merged.isna() & ~other.isna()
                    merged[mask] = other[mask]
                merged[name_col] = canonical_id
                merged_rows.append(merged)
        df = pd.DataFrame(merged_rows).reset_index(drop=True)
        logger.info(f"  After merge: {len(df)} sequences.")

    if fasta_ids is not None:
        row_of = {}
        for i, rid in enumerate(df[name_col].tolist()):
            row_of.setdefault(_sanitize_id(rid), i)
        missing = [fid for fid in fasta_ids if _sanitize_id(fid) not in row_of]
        if missing:
            raise RuntimeError(f"Extracted features missing for {len(missing)} sequence(s): {missing[:5]}")
        if len({_sanitize_id(f) for f in fasta_ids}) != len(fasta_ids):
            raise RuntimeError("Two FASTA IDs collapse to the same sanitised name; make IDs unique.")
        df = df.iloc[[row_of[_sanitize_id(fid)] for fid in fasta_ids]].reset_index(drop=True)
        df[name_col] = list(fasta_ids)

    seq_ids = df[name_col].tolist()

    features = {}

    # ProFeatX / iFeature features from TSV
    for col in df.columns:
        if col == name_col:
            continue
        features[col] = df[col].values.astype(np.float64)

    # Physicochemical features (only required ones)
    for name, arr in physico_dict.items():
        if required is None or name in required:
            features[name] = arr

    # HMM global features (only required ones)
    for name, arr in hmm_dict.items():
        if required is None or name in required:
            features[name] = arr

    logger.info(f"  Total features assembled: {len(features)}")
    return seq_ids, features


# ── Step 5: Predict ───────────────────────────────────────────────────────────

def predict_from_features(model_dir, seq_ids, features, seq_strs, logger):
    """
    Run production model prediction (majority vote, 5 folds).

    Returns DataFrame with columns: sequence_id, prediction, probability, fold_votes.
    """
    sys.path.insert(0, str(model_dir))
    from predict import predict_majority as _predict_majority

    query_seqs = list(zip(seq_ids, seq_strs))
    logger.info(f"Running production model prediction ({len(seq_ids)} sequences)...")

    # Check all required features are present
    import json
    feat_file = Path(model_dir) / "all_feature_names.json"
    if feat_file.exists():
        with open(feat_file) as f:
            required = json.load(f)["feature_names"]
        missing = [nm for nm in required if nm not in features]
        if missing:
            logger.warning(f"  {len(missing)} required features missing from input "
                           f"(will appear as zeros): {missing[:5]}{'...' if len(missing)>5 else ''}")
            for nm in missing:
                features[nm] = np.zeros(len(seq_ids), dtype=np.float64)

    # Non-finite values are set to 0, as in the training matrix (build_training_data.py).
    for nm in list(features.keys()):
        arr = features[nm]
        if not np.all(np.isfinite(arr)):
            features[nm] = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)

    avg_probs, preds = _predict_majority(str(model_dir), features, query_seqs=query_seqs)

    # Also get per-fold votes for reporting
    from predict import load_all_folds, predict as _predict_fold
    folds = load_all_folds(str(model_dir))
    fold_votes = np.zeros(len(seq_ids), dtype=int)
    for art in folds:
        _, fold_preds = _predict_fold(art, features, query_seqs=query_seqs)
        fold_votes += fold_preds

    results = pd.DataFrame({
        "sequence_id": seq_ids,
        "prediction":  preds,
        "label":       ["Cas" if p == 1 else "Non-Cas" for p in preds],
        "probability": avg_probs.round(4),
        "fold_votes":  fold_votes,
    })
    logger.info(f"  Predictions: {preds.sum()} Cas, {(preds==0).sum()} Non-Cas")
    return results


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="End-to-end Cas protein prediction from FASTA.",
        formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("fasta", help="Input FASTA file (one or more sequences)")
    parser.add_argument("--output",     default="predictions.tsv",
                        help="Output TSV file (default: predictions.tsv)")
    parser.add_argument("--model_dir",  default=None,
                        help="Model folder (default: model/ in the repository)")
    parser.add_argument("--base_dir",   default=DEFAULT_BASE_DIR,
                        help=f"Project base directory (default: {DEFAULT_BASE_DIR})")
    parser.add_argument("--hmm_dir",    default=DEFAULT_HMM_DIR,
                        help=f"HMM database directory (default: {DEFAULT_HMM_DIR})")
    parser.add_argument("--work_dir",   default=None,
                        help="Working directory for intermediate files (default: tmp)")
    parser.add_argument("--threads",    type=int, default=DEFAULT_THREADS,
                        help=f"Parallel threads for extraction (default: {DEFAULT_THREADS})")
    parser.add_argument("--keep_work",  action="store_true",
                        help="Keep intermediate working directory after completion")
    parser.add_argument("--log",        default="INFO",
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
                        help="Logging level (default: INFO)")
    parser.add_argument("--blast_db",   default=None,
                        help="Container-internal path to PSI-BLAST DB (e.g. /opt/psipred/blastdb/another_db.fasta). "
                             "Defaults to full UniRef50.")
    parser.add_argument("--dump_features", default=None, metavar="TSV",
                        help="Also write the assembled per-sequence feature matrix (model inputs, "
                             "before phmmer) to this TSV — for validation/debugging.")
    parser.add_argument("--blastdb_dir", default=None,
                        help="Host path to directory containing BLAST DB files. "
                             "Defaults to <base_dir>/blastdb/.")
    args = parser.parse_args()

    # Logging setup
    logging.basicConfig(
        level=getattr(logging, args.log),
        format="[%(asctime)s] [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    fasta_path = Path(args.fasta).resolve()
    base_dir   = Path(args.base_dir).resolve()

    # Model directory: default relative to this script
    if args.model_dir is None:
        auto_dir   = Path(__file__).resolve().parent
        model_dir  = auto_dir.parent / "model"
    else:
        model_dir  = Path(args.model_dir).resolve()

    if not model_dir.exists():
        logger.error(f"Production model directory not found: {model_dir}")
        sys.exit(1)

    # Working directory
    own_work_dir = False
    if args.work_dir:
        work_dir = Path(args.work_dir)
        work_dir.mkdir(parents=True, exist_ok=True)
    else:
        work_dir = Path(tempfile.mkdtemp(prefix="cas_predict_"))
        own_work_dir = True
    logger.info(f"Working directory: {work_dir}")

    t0 = time.time()
    try:
        # Load sequences
        logger.info(f"Loading FASTA: {fasta_path}")
        records = list(SeqIO.parse(str(fasta_path), "fasta"))
        if not records:
            logger.error("No sequences found in input FASTA.")
            sys.exit(1)
        seq_ids  = [rec.id for rec in records]
        seq_strs = [str(rec.seq).upper() for rec in records]
        logger.info(f"  {len(records)} sequences loaded")

        # Step 1: Feature extraction
        logger.info("\n[Step 1] Running feature extraction...")
        tsv_path = run_feature_extraction(fasta_path, work_dir, base_dir, args.threads, logger,
                                          model_dir, blast_db=args.blast_db, blastdb_dir=args.blastdb_dir)
        logger.info("\n[Step 1b] Pre-filtering TSV to required columns...")
        tsv_path = filter_tsv_to_required(tsv_path, model_dir, logger)

        # Step 2: Physicochemical features
        logger.info("\n[Step 2] Computing physicochemical features...")
        physico_dict = compute_physico_features(seq_ids, seq_strs, logger)

        # Step 3: HMM global features
        logger.info("\n[Step 3] Computing HMM global features...")
        hmm_dict = compute_hmm_global_features(
            seq_ids, seq_strs, args.hmm_dir, cpus=args.threads, logger=logger
        )

        # Step 4: Assemble features dict
        logger.info("\n[Step 4] Assembling feature dict...")
        seq_ids_from_tsv, features = build_features_dict(tsv_path, physico_dict, hmm_dict, logger,
                                                         model_dir=model_dir, fasta_ids=seq_ids)
        # build_features_dict aligned every feature block to FASTA order.
        if seq_ids_from_tsv != seq_ids:
            raise RuntimeError("Internal error: feature rows not aligned to FASTA order.")

        if args.dump_features:
            dump = pd.DataFrame({k: np.asarray(v, dtype=np.float64) for k, v in sorted(features.items())},
                                index=pd.Index(seq_ids, name="sequence_id"))
            dump.to_csv(args.dump_features, sep="\t", float_format="%.10g")
            logger.info(f"Feature matrix written to: {args.dump_features} ({dump.shape[1]} features)")

        # Step 5: Predict
        logger.info("\n[Step 5] Running production model prediction...")
        results = predict_from_features(model_dir, seq_ids, features, seq_strs, logger)

        # Write output
        output_path = Path(args.output)
        results.to_csv(str(output_path), sep="\t", index=False)
        logger.info(f"\nResults written to: {output_path}")
        logger.info(f"Total time: {time.time()-t0:.1f}s")

        # Print summary
        print(f"\n{'='*60}")
        print(f"Results: {output_path}")
        print(f"  Sequences: {len(results)}")
        print(f"  Cas+:      {results['prediction'].sum()}")
        print(f"  Non-Cas:   {(results['prediction']==0).sum()}")
        print(f"{'='*60}")
        print(results.to_string(index=False))

    finally:
        if own_work_dir and not args.keep_work:
            shutil.rmtree(str(work_dir), ignore_errors=True)
            logger.debug(f"Removed working directory: {work_dir}")


if __name__ == "__main__":
    main()
