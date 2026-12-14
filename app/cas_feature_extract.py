#!/usr/bin/env python3
"""
cas_feature_extract.py: HELI-Cas feature extraction, used for both model training and
prediction (one code path, so the features of a query and of the training proteins cannot differ).

  * composition / profile / autocorrelation descriptors use the FULL sequence;
  * genuinely position-specific encodings (ProFeatX `crop` encodings, iFeature AAINDEX,
    per-residue Disorder) use the first POS_LEN residues, where POS_LEN is a fixed constant
    (default 85 = the minimum length the web server accepts);
  * a module that fails stops the run;
  * DisorderB / DisorderC are computed here from the flDPnn CSV, because ProFeatX expects a
    different CSV layout;
  * PPSSM is computed here from the PSSM with ProFeatX's formula, except that a PSSM
    row whose 20 scores are all equal is z-scored to 0 (ProFeatX divides by its zero
    standard deviation, which makes all 40 values NaN);
  * non-standard residues (X, B, Z, U, O, J) are replaced by A before any tool
    runs: ProFeatX locates the sequence in the PSSM/SPINE-X/PSIPRED files by
    matching the 20 standard letters;
  * ProFeatX "Error"/"not found" messages and missing rows stop the run;
  * the output TSV rows are in input-FASTA order, one row per sequence;
  * features of a sequence do not depend on which other sequences are in the run.

Usage
-----
  # training: all modules
  python app/cas_feature_extract.py train.fasta OUTDIR --threads 16 --cmd_timeout 0
  # prediction: only the modules the model needs (done by predict_from_fasta.py)
  python app/cas_feature_extract.py query.fasta OUTDIR --modules @model/all_feature_names.json

Output: OUTDIR/<fasta stem>_combined_features.tsv  ('name' = sanitized ID)
        OUTDIR/<fasta stem>_extraction_info.json  (version, pos_len, modules)
"""

import argparse
import json
import logging
import multiprocessing as mp
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from multiprocessing import Lock
from multiprocessing import get_logger as mp_get_logger
from pathlib import Path

import numpy as np
import pandas as pd
from Bio import SeqIO
from Bio.Seq import Seq

EXTRACTOR_VERSION = "4.2"
POS_LEN_DEFAULT = 85

# ── Paths inside the containers ──────────────────────────────────────────────
PROFEATX_PATH = "/opt/profeatx/profeatx"
IFEATURE_PATH = "/opt/iFeature/iFeature.py"
PSIPRED_RUN = "/opt/psipred/bin/runpsipredplus"
SPINEX_SCRIPT = "/app/spineXpublic/spX.pl"
SPINEX_PUBLIC_PATH = "/app/spineXpublic"
PERL_PATH = "/usr/bin/perl"
UNIREF50_DB = "/opt/psipred/blastdb/uniref50.fasta"
PSIBLAST_PATH = "psiblast"

CONTAINER_RUNTIME = (
    os.environ.get("CAS_CONTAINER_RUNTIME")
    or shutil.which("apptainer")
    or shutil.which("singularity")
    or "apptainer"
)

# ── Modules ──────────────────────────────────────────────────────────────────
# ProFeatX encoding -> (extra CLI options, positional?). `path` values are
# symbolic and resolved to the supplementary directories at run time.
PROFEATX = {
    "AAC": ({}, False), "DPC": ({}, False), "TPC": ({}, False), "CKSAAP": ({}, False),
    "DDE": ({}, False), "EAAC": ({"crop": True}, True), "AAPAS": ({}, False),
    "CMV": ({}, False), "GAAC": ({}, False), "EGAAC": ({"crop": True}, True),
    "CKSAAGP": ({}, False), "GDPC": ({}, False), "GTPC": ({}, False), "EBGW": ({}, False),
    "QSO": ({}, False), "CTDC": ({}, False), "CTDT": ({}, False), "CTDD": ({}, False),
    "CT": ({}, False), "KSCT": ({}, False), "PAAC": ({}, False), "APAAC": ({}, False),
    "SSEB": ({"path": "ss2", "crop": True}, True), "SSEC": ({"path": "ss2"}, False),
    "SSPB": ({"path": "ss2"}, False), "SSPAC": ({"path": "ss2"}, False),
    "TA": ({"path": "spx", "crop": True}, True), "TAC": ({"path": "spx"}, False),
    "TAB": ({"path": "spx"}, False), "TAAC": ({"path": "spx"}, False),
    "ASA": ({"path": "spx", "crop": True}, True),
    "PSSM": ({"path": "pssm", "crop": True}, True), "PSSMAAC": ({"path": "pssm"}, False),
    "BiPSSM": ({"path": "pssm"}, False), "PSSMAC": ({"path": "pssm"}, False),
    "Binary": ({"crop": True}, True), "TVD": ({"crop": True}, True),
    "PseKRAAC": ({"type": 1, "subtype": "g-gap", "ktuple": 2, "gapLambda": 0, "raactype": 2}, False),
    "BLOSUM62": ({"crop": True}, True), "ZS": ({"crop": True}, True),
}
IFEATURE_FULL = ["SOCNumber", "NMBroto", "Moran", "Geary"]   # lag descriptors: full length
FLDPNN_DERIVED = ["DisorderC", "DisorderB", "Disorder"]       # computed here from the flDPnn CSV
PSSM_DERIVED = ["PPSSM"]                                       # computed here from the PSSM
POSITIONAL_EXTRA = ["AAINDEX", "DisorderB", "Disorder"]        # per-residue: first POS_LEN
ALL_MODULES = list(PROFEATX) + PSSM_DERIVED + IFEATURE_FULL + ["AAINDEX"] + FLDPNN_DERIVED
STD_AA = set("ACDEFGHIKLMNPQRSTVWY")
PSSM_ORDER = "ARNDCQEGHILKMFPSTWYV"   # PSI-BLAST column order
PPSSM_LAG = 30                        # ProFeatX default n for the PSSM encodings
PPSSM_COLS = [f"PPSSM_S{a}" for a in PSSM_ORDER] + [f"PPSSM_R{a}" for a in PSSM_ORDER]

NEEDS_SS2 = {"SSEB", "SSEC", "SSPB", "SSPAC"}
NEEDS_SPX = {"TA", "TAC", "TAB", "TAAC", "ASA"}
NEEDS_PSSM = {"PSSM", "PSSMAAC", "BiPSSM", "PSSMAC", "PPSSM"} | NEEDS_SPX   # SpineX reads the PSSM
NEEDS_CSV = {"DisorderC", "DisorderB", "Disorder"}

# Per-command limit in seconds (None = no limit). PSI-BLAST time depends on the number of
# homologs, not only length: with 1 thread per protein (training) some take >1 h.
CMD_TIMEOUT = 7200
fldpnn_lock = Lock()
logger = logging.getLogger("cas_feature_extract")


def module_of(feature_name):
    """'PSSMAC_10T' -> 'PSSMAC'; 'AAINDEX_SeqPos.13.X' -> 'AAINDEX'."""
    return str(feature_name).split("_", 1)[0]


def modules_for_features(feature_names):
    """Modules needed to compute these model features (physico_/hmm_ are not extractor features)."""
    mods, unknown = set(), set()
    for f in feature_names:
        m = module_of(f)
        if m in ("physico", "hmm", "phmmer"):
            continue
        (mods if m in ALL_MODULES else unknown).add(m)
    if unknown:
        raise ValueError(f"features from unknown modules: {sorted(unknown)}")
    return [m for m in ALL_MODULES if m in mods]


# ── Helpers ──────────────────────────────────────────────────────────────────

def run_command(cmd, log, env=None, cwd=None):
    log.info("Running: " + " ".join(str(x) for x in cmd))
    try:
        res = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env=env, timeout=CMD_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"Command timed out (>{CMD_TIMEOUT}s; raise --cmd_timeout): "
                           f"{' '.join(str(x) for x in cmd[-12:])}")
    log.debug(f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
    if res.returncode != 0:
        tail = "\n".join((res.stderr or res.stdout or "").strip().splitlines()[-15:])
        raise RuntimeError(f"Command failed (exit {res.returncode}): {' '.join(str(x) for x in cmd[:6])} ...\n{tail}")
    return res


def run_in_sif(sif, base_dir, command, log, bind_paths=(), cwd=None, tmpdir=None,
               blast_db=None, blastdb_dir=None):
    """Run a command inside major_tools.sif with the standard read-only binds."""
    db_dir = Path(blastdb_dir) if blastdb_dir else (Path(blast_db).parent if blast_db else base_dir / "blastdb")
    binds = [f"{db_dir}:{Path(UNIREF50_DB).parent}:ro",
             f"{base_dir / 'spineXpublic'}:{SPINEX_PUBLIC_PATH}:ro"] + list(bind_paths)
    cmd = [CONTAINER_RUNTIME, "exec"] + (["--pwd", str(cwd)] if cwd else [])
    for b in binds:
        cmd += ["--bind", b]
    cmd += [str(sif)] + [str(c) for c in command]
    env = os.environ.copy()
    if tmpdir:
        env["SINGULARITYENV_TMPDIR"] = env["APPTAINERENV_TMPDIR"] = str(tmpdir)
    return run_command(cmd, log, env=env)


def residues_in_file(path, kind):
    """Residue letters recorded in a supplementary file, in order; a trailing '?' marks an
    incomplete file (a row with fewer fields than the others, empty values, or a PSSM without
    its closing K/Lambda statistics, i.e. PSI-BLAST was killed while writing it).
    ProFeatX locates the query in these strings; a mismatch makes it crash or write garbage."""
    if kind == "csv":
        df = pd.read_csv(path, skiprows=1)
        res = "".join(df["Residue Type"].astype(str).str[0])
        vals = df[["Predicted Score for Disorder", "Binary Prediction for Disorder"]]
        return res + ("?" if vals.isna().any().any() else "")
    text = open(path).read()
    skip = {"pssm": 3, "ss2": 2, "spx": 1}[kind]
    out, widths = [], set()
    for line in text.splitlines()[skip:]:
        tok = line.split()
        if len(tok) > 2 and tok[0].isdigit() and tok[1].isalpha() and len(tok[1]) == 1:
            out.append(tok[1])
            widths.add(len(tok))
    if len(widths) > 1 or (kind == "pssm" and "PSI Gapped" not in text):
        out.append("?")
    return "".join(out)


def ppssm(path, n=PPSSM_LAG):
    """ProFeatX PPSSM, reimplemented. Each PSSM row (20 log-odds scores) is z-scored;
    S = mean z-score per column, R = mean squared difference of rows n apart.
    ProFeatX divides by the row's standard deviation unguarded, so one row whose 20 scores
    are all equal makes all 40 values NaN; here such a row gets z = 0 (no preference).
    Returns (40 values, number of constant rows)."""
    rows = []
    for line in open(path).read().splitlines()[3:]:
        tok = line.split()
        if len(tok) > 21 and tok[0].isdigit() and len(tok[1]) == 1 and tok[1] in PSSM_ORDER:
            rows.append([float(v) for v in tok[2:22]])
    x = np.array(rows)
    if len(x) <= n:
        raise RuntimeError(f"PPSSM: {path.name} has {len(x)} residues, needs more than {n}")
    d = x - x.mean(axis=1, keepdims=True)
    sd = np.sqrt((d ** 2).mean(axis=1, keepdims=True))
    z = np.divide(d, sd, out=np.zeros_like(d), where=sd > 0)
    s = z.sum(axis=0) / len(z)
    r = ((z[:-n] - z[n:]) ** 2).sum(axis=0) / (len(z) - n)
    return np.concatenate([s, r]), int((sd == 0).sum())


SUPP_EXT = {"csv": "csv", "ss2": "ss2", "pssm": "pssm", "spx": "spXout"}


def file_ok(path, kind, seq):
    """A supplementary file is reusable only if it is complete: its residues equal the
    sequence. A killed PSI-BLAST leaves a truncated, non-empty PSSM behind."""
    try:
        return path.exists() and path.stat().st_size > 0 and residues_in_file(path, kind) == seq
    except Exception:
        return False


def check_supplementary(ids, seqs, dirs, kinds):
    """{kind: [(id, problem), ...]} for files whose residues differ from the sequence."""
    ext = SUPP_EXT
    bad = {}
    for kind in kinds:
        for sid in ids:
            f = dirs[kind] / f"{sid}.{ext[kind]}"
            if not f.exists():
                bad.setdefault(kind, []).append((sid, "missing"))
                continue
            r, q = residues_in_file(f, kind), seqs[sid]
            if r.endswith("?"):
                bad.setdefault(kind, []).append((sid, "incomplete file (cut-off last row or missing "
                                                      "end-of-file statistics)"))
            elif r != q:
                i = next((k for k, (a, b) in enumerate(zip(r, q)) if a != b), min(len(r), len(q)))
                bad.setdefault(kind, []).append(
                    (sid, f"file {len(r)} aa vs sequence {len(q)} aa, first difference at residue {i + 1}"))
    return bad


def symlink_tree(src, dst, target_root):
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        rel = item.relative_to(src)
        if item.is_dir():
            (dst / rel).mkdir(exist_ok=True)
            symlink_tree(item, dst / rel, target_root)
        elif item.exists():
            (dst / rel).symlink_to(str(Path(target_root) / rel))


def sanitize(sid):
    return "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in sid)


def read_feature_tsv(path):
    df = pd.read_csv(path, sep="\t").rename(columns=lambda c: "name" if c in ("#", "name") else c)
    df = df.dropna(axis="columns", how="all")
    df = df.loc[:, ~df.columns.astype(str).str.contains("^Unnamed")]
    if "name" not in df.columns:
        raise RuntimeError(f"{path.name}: no 'name' column")
    return df.set_index("name")


def prefix_headers(path, prefix):
    lines = Path(path).read_text().splitlines()
    cols = lines[0].split("\t")
    cols[0] = "name" if cols[0] in ("#", "name") else cols[0]
    lines[0] = "\t".join([cols[0]] + [f"{prefix}_{c}" for c in cols[1:]])
    Path(path).write_text("\n".join(lines) + "\n")


def _fldpnn_failure_hint(base_dir, res_stderr):
    hint = ""
    if not (Path(base_dir) / "fldpnn_work" / "programs" / "fMoRFpred" / "iupred").is_file():
        hint += ("\nfldpnn_work/programs/fMoRFpred/iupred wrapper is missing — restore it with "
                 "`git -C fldpnn_work checkout -- programs/fMoRFpred/iupred`.")
    noise = ("tensorflow", "rebuild TensorFlow", "omposition-based")
    lines = [l for l in (res_stderr or "").splitlines() if l.strip() and not any(n in l for n in noise)]
    if lines:
        hint += "\nflDPnn stderr (last lines):\n" + "\n".join(lines[-12:])
    return hint


# ── Per-sequence supplementary files (flDPnn CSV, PSIPRED ss2, PSSM) ─────────

def process_sequence(task):
    global CMD_TIMEOUT
    (seqfile, base_dir, out_dir, fldpnn_sif, cas_sif, dirs, need, psiblast_threads,
     blast_db, blastdb_dir, CMD_TIMEOUT) = task
    log = mp_get_logger()
    stem = seqfile.stem
    seq = str(next(SeqIO.parse(str(seqfile), "fasta")).seq)
    tools_tmp = Path(tempfile.mkdtemp(prefix="tools_seq_", dir=str(out_dir)))
    fl_work = None
    try:
        if need["csv"]:
            csv_file = dirs["csv"] / f"{stem}.csv"
            if not file_ok(csv_file, "csv", seq):
                csv_file.unlink(missing_ok=True)
                fl_work = Path(tempfile.mkdtemp(prefix="fldpnn_seq_", dir=str(out_dir)))
                shutil.copytree(str(base_dir / "fldpnn_work"), str(fl_work), dirs_exist_ok=True)
                env = os.environ.copy()
                env["SINGULARITYENV_TMPDIR"] = env["APPTAINERENV_TMPDIR"] = "/home/fldpnn"
                cmd = [CONTAINER_RUNTIME, "exec", "--pwd", "/data",
                       "--bind", f"{seqfile.parent}:/data", "--bind", f"{dirs['csv']}:/out",
                       "--bind", f"{fl_work}:/home/fldpnn", str(fldpnn_sif), "bash", "-c",
                       # conda env via PATH: /root (activate) is mode 700 in the image
                       "if [ -x /home/cenv/bin/python ]; then export PATH=/home/cenv/bin:$PATH; "
                       "elif [ -r /root/miniconda3/bin/activate ]; then source /root/miniconda3/bin/activate /home/cenv/; "
                       "else echo 'error: flDPnn python env (/home/cenv) not usable' >&2; exit 97; fi; "
                       f"python /home/fldpnn/run_flDPnn_nofunc.py /data/{seqfile.name}; "
                       f"mv /data/results.csv /out/{stem}.csv"]
                with fldpnn_lock:
                    res = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=CMD_TIMEOUT)
                if not file_ok(csv_file, "csv", seq):
                    raise RuntimeError(f"flDPnn failed to produce a valid CSV file for {stem}"
                                       + _fldpnn_failure_hint(base_dir, res.stderr))

        if need["ss2"]:
            ss2 = dirs["ss2"] / f"{stem}.ss2"
            if not file_ok(ss2, "ss2", seq):
                ss2.unlink(missing_ok=True)
                run_in_sif(cas_sif, base_dir, [PSIPRED_RUN, f"/input/{seqfile.name}"], log,
                           bind_paths=[f"{seqfile.parent}:/input", f"{tools_tmp}:/tmp"],
                           cwd="/input", tmpdir=tools_tmp, blast_db=blast_db, blastdb_dir=blastdb_dir)
                for f in seqfile.parent.glob(stem + ".*"):
                    if f.suffix == ".ss2":
                        shutil.move(str(f), str(ss2))
                if not file_ok(ss2, "ss2", seq):
                    raise RuntimeError(f"PSIPRED failed to produce a complete {stem}.ss2")

        if need["pssm"]:
            pssm = dirs["pssm"] / f"{stem}.pssm"
            if not file_ok(pssm, "pssm", seq):
                pssm.unlink(missing_ok=True)
                part = dirs["pssm"] / f"{stem}.pssm.part"     # renamed only when complete
                part.unlink(missing_ok=True)
                try:
                    run_in_sif(cas_sif, base_dir,
                               [PSIBLAST_PATH, "-num_threads", str(psiblast_threads),
                                "-db", blast_db or UNIREF50_DB,
                                "-query", f"/input/{seqfile.name}",
                                "-out_ascii_pssm", f"/pssm/{part.name}",
                                "-num_iterations", "3", "-inclusion_ethresh", "0.005",
                                "-evalue", "0.001", "-comp_based_stats", "2"],
                               log, bind_paths=[f"{seqfile.parent}:/input", f"{dirs['pssm']}:/pssm"],
                               cwd="/input", tmpdir=tools_tmp, blast_db=blast_db, blastdb_dir=blastdb_dir)
                except RuntimeError as e:
                    part.unlink(missing_ok=True)
                    raise RuntimeError(f"PSI-BLAST failed for {stem}: {e}")
                if not file_ok(part, "pssm", seq):
                    part.unlink(missing_ok=True)
                    raise RuntimeError(f"PSI-BLAST wrote an incomplete PSSM for {stem}")
                part.rename(pssm)
    except Exception as e:
        log.error(f"Processing failed for {seqfile.name}: {e}")
        raise
    finally:
        shutil.rmtree(str(tools_tmp), ignore_errors=True)
        if fl_work:
            shutil.rmtree(str(fl_work), ignore_errors=True)


# ── Main extraction ──────────────────────────────────────────────────────────

def extract_features(fasta_path, output_dir, base_dir, threads, modules, pos_len,
                     blast_db=None, blastdb_dir=None, keep_supp=True, tools_sif=None, cmd_timeout=7200):
    global CMD_TIMEOUT
    CMD_TIMEOUT = cmd_timeout if cmd_timeout and cmd_timeout > 0 else None
    t_start = time.time()
    base_dir = Path(base_dir).resolve()
    fasta_path = Path(fasta_path).resolve()
    out = Path(output_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    fldpnn_sif = base_dir / "containers" / "fldpnn.sif"
    cas_sif = Path(tools_sif).resolve() if tools_sif else base_dir / "containers" / "major_tools.sif"
    for p in (fldpnn_sif, cas_sif):
        if not p.exists():
            raise FileNotFoundError(p)

    mods = set(modules)
    need = {"csv": bool(mods & NEEDS_CSV), "ss2": bool(mods & NEEDS_SS2),
            "pssm": bool(mods & NEEDS_PSSM), "spx": bool(mods & NEEDS_SPX)}
    positional = {m for m in mods if (m in PROFEATX and PROFEATX[m][1]) or m in POSITIONAL_EXTRA}
    logger.info(f"v{EXTRACTOR_VERSION}: {len(mods)} modules, pos_len={pos_len}, needs={need}")

    temp = out / "temp"
    supp = out / "supplementary_files"
    dirs = {k: supp / k for k in ("ss2", "pssm", "mat", "spx", "csv")}
    for d in [temp, *dirs.values(), out / "features"]:
        d.mkdir(parents=True, exist_ok=True)
    feat_dir = out / "features"
    tools_tmp = Path(tempfile.mkdtemp(prefix="tools_", dir=str(out)))

    # Split into per-sequence files with sanitised IDs
    records = list(SeqIO.parse(str(fasta_path), "fasta"))
    if not records:
        raise RuntimeError("no sequences in input FASTA")
    ids = [sanitize(r.id) for r in records]
    if len(set(ids)) != len(ids):
        raise RuntimeError("duplicate sequence IDs after sanitising; make FASTA IDs unique")
    for r, sid in zip(records, ids):   # 20 standard letters only (see module docstring)
        raw = "".join(c for c in str(r.seq).upper() if c.isalpha())
        clean = "".join(c if c in STD_AA else "A" for c in raw)
        if clean != str(r.seq):
            logger.warning(f"{sid}: {sum(c not in STD_AA for c in raw)} non-standard residue(s) "
                           f"replaced by A" + (", non-letters removed" if len(raw) != len(r.seq) else ""))
        r.seq = Seq(clean)
    seq_len = {sid: len(r.seq) for r, sid in zip(records, ids)}
    split_dir = temp / "split"
    split_dir.mkdir(exist_ok=True)
    seqfiles = []
    for r, sid in zip(records, ids):
        r.id, r.description = sid, ""
        f = split_dir / f"{sid}.fasta"
        SeqIO.write(r, str(f), "fasta")
        seqfiles.append(f)

    short = [sid for r, sid in zip(records, ids) if len(r.seq) < pos_len]
    if short and positional:
        raise RuntimeError(f"{len(short)} sequence(s) shorter than pos_len={pos_len}: {short[:5]}")

    # Step 1: per-sequence supplementary files
    seqs = {sid: str(r.seq) for r, sid in zip(records, ids)}
    per_seq = [k for k in ("csv", "ss2", "pssm") if need[k]]
    if per_seq:
        # resume: only proteins with a missing or incomplete file are (re)computed
        pending = [f for f, sid in zip(seqfiles, ids)
                   if not all(file_ok(dirs[k] / f"{sid}.{SUPP_EXT[k]}", k, seqs[sid]) for k in per_seq)]
        workers = max(1, min(len(pending), threads))
        psiblast_threads = max(1, threads // workers)
        logger.info(f"Supplementary files: {len(pending)} of {len(seqfiles)} protein(s) to compute, "
                    f"{workers} worker(s) x {psiblast_threads} PSI-BLAST thread(s)")
        tasks = [(f, base_dir, out, fldpnn_sif, cas_sif, dirs, need, psiblast_threads, blast_db, blastdb_dir,
                  CMD_TIMEOUT) for f in pending]
        # a failed protein does not stop the others: their files are kept for the rerun
        failed = {}
        with ProcessPoolExecutor(max_workers=workers) as ex:
            futures = {ex.submit(process_sequence, t): t[0].stem for t in tasks}
            for n, fut in enumerate(as_completed(futures), 1):
                try:
                    fut.result()
                except Exception as e:
                    failed[futures[fut]] = str(e).splitlines()[0]
                logger.info(f"Supplementary files: {n}/{len(futures)} proteins done, {len(failed)} failed")
        if failed:
            raise RuntimeError(f"{len(failed)} protein(s) failed (rerun the same command to retry only "
                               f"these): " + "; ".join(f"{k}: {v}" for k, v in failed.items()))

    if need["pssm"]:   # SpineX reads <id>.mat = the (complete) PSSM
        for sid in ids:
            shutil.copy(dirs["pssm"] / f"{sid}.pssm", dirs["mat"] / f"{sid}.mat")

    # Step 1b: SpineX (needs the PSSM-derived .mat files)
    if need["spx"]:
        # rebuilt if incomplete or older than its PSSM (the PSSM was recomputed)
        missing = [s for s in ids if not file_ok(dirs["spx"] / f"{s}.spXout", "spx", seqs[s])
                   or (dirs["spx"] / f"{s}.spXout").stat().st_mtime < (dirs["pssm"] / f"{s}.pssm").stat().st_mtime]
        if missing:
            spx_work = Path(tempfile.mkdtemp(prefix="spinex_", dir=str(out)))
            try:
                symlink_tree(base_dir / "spineXpublic", spx_work, "/original_spinex")
                (temp / "protein_list.txt").write_text("\n".join(missing))
                run_in_sif(cas_sif, base_dir,
                           [PERL_PATH, SPINEX_SCRIPT, "/temp/protein_list.txt", "/mat", "/spxout"], logger,
                           bind_paths=[f"{temp}:/temp", f"{dirs['mat']}:/mat", f"{dirs['spx']}:/spxout",
                                       f"{base_dir / 'spineXpublic'}:/original_spinex:ro",
                                       f"{spx_work}:{SPINEX_PUBLIC_PATH}", f"{tools_tmp}:/tmp"],
                           cwd="/temp", tmpdir=tools_tmp, blast_db=blast_db, blastdb_dir=blastdb_dir)
            finally:
                shutil.rmtree(str(spx_work), ignore_errors=True)
            bad = [s for s in ids if not (dirs["spx"] / f"{s}.spXout").exists()]
            if bad:
                raise RuntimeError(f"SpineX produced no output for {bad[:5]}")

    # Step 1c: every supplementary file must describe exactly this sequence
    kinds = [k for k in ("csv", "ss2", "pssm", "spx") if need[k]]
    bad = check_supplementary(ids, {sid: str(r.seq) for r, sid in zip(records, ids)}, dirs, kinds)
    if bad:
        msg = "; ".join(f"{k}: {len(v)} file(s), e.g. " + ", ".join(f"{a} ({b})" for a, b in v[:3])
                        for k, v in bad.items())
        raise RuntimeError("supplementary files do not match the sequences — delete these files and "
                           "rerun to regenerate them: " + msg)

    # Step 2: two inputs — full length, and first pos_len residues (positional encodings)
    full_fa = temp / "seqs_full.fasta"
    pos_fa = temp / "seqs_pos.fasta"
    SeqIO.write(records, str(full_fa), "fasta")
    pos_records = [r[:pos_len] for r in records]
    for r, sid in zip(pos_records, ids):
        r.id, r.description = sid, ""
    SeqIO.write(pos_records, str(pos_fa), "fasta")

    tables = []
    binds = [f"{d}:{d}" for d in (temp, feat_dir, *dirs.values())] + [f"{tools_tmp}:/tmp"]
    for enc in [m for m in ALL_MODULES if m in mods and m in PROFEATX]:
        extras, is_pos = PROFEATX[enc]
        src = pos_fa if is_pos else full_fa
        out_tsv = feat_dir / f"{enc}.tsv"
        cmd = [PROFEATX_PATH, "-i", str(src), "-o", str(out_tsv), "-e", enc, "--threads", str(threads)]
        for k, v in extras.items():
            if k == "path":
                cmd += ["--path", str(dirs[v])]
            elif v is True:
                cmd.append("--" + k)
            else:
                cmd += ["--" + k, str(v)]
        res = run_in_sif(cas_sif, base_dir, cmd, logger, bind_paths=binds, cwd=str(temp), tmpdir=tools_tmp,
                         blast_db=blast_db, blastdb_dir=blastdb_dir)
        # ProFeatX reports a missing/unmatched input file on stdout and still exits 0,
        # writing whatever memory follows the short row — treat any such message as fatal
        errs = [l.strip() for l in (res.stdout or "").splitlines()
                if "Error" in l or "does not exist" in l or "cannot be opened" in l]
        if errs:
            raise RuntimeError(f"ProFeatX {enc}: {'; '.join(errs[:3])}")
        prefix_headers(out_tsv, enc)
        tables.append(read_feature_tsv(out_tsv))
        logger.info(f"ProFeatX {enc}: {tables[-1].shape[1]} features ({'first ' + str(pos_len) if is_pos else 'full length'})")

    if "PPSSM" in mods:   # full length; see ppssm() for the difference to ProFeatX
        vals, flat = [], {}
        for sid in ids:
            v, k = ppssm(dirs["pssm"] / f"{sid}.pssm")
            vals.append(v)
            if k:
                flat[sid] = k
        tables.append(pd.DataFrame(vals, index=pd.Index(ids, name="name"), columns=PPSSM_COLS))
        logger.info(f"PPSSM: {len(PPSSM_COLS)} features (full length)" + (
            f"; constant PSSM rows set to z=0 in {len(flat)} protein(s): "
            + ", ".join(f"{s} ({k})" for s, k in flat.items()) if flat else ""))

    ifeature_jobs = [(t, full_fa) for t in IFEATURE_FULL if t in mods]
    if "AAINDEX" in mods:
        ifeature_jobs.append(("AAINDEX", pos_fa))
    for typ, src in ifeature_jobs:
        out_tsv = feat_dir / f"{typ}.tsv"
        run_in_sif(cas_sif, base_dir, ["python3", IFEATURE_PATH, "--file", str(src), "--type", typ,
                                       "--out", str(out_tsv)], logger, bind_paths=binds, cwd=str(temp),
                   tmpdir=tools_tmp, blast_db=blast_db, blastdb_dir=blastdb_dir)
        prefix_headers(out_tsv, typ)
        tables.append(read_feature_tsv(out_tsv))
        logger.info(f"iFeature {typ}: {tables[-1].shape[1]} features")

    # flDPnn-derived modules (CSV: '>id' line, then one row per residue)
    fl = {}
    if mods & set(FLDPNN_DERIVED):
        for sid in ids:
            df = pd.read_csv(dirs["csv"] / f"{sid}.csv", skiprows=1)
            if len(df) != seq_len[sid]:
                raise RuntimeError(f"flDPnn CSV for {sid} has {len(df)} residues, sequence has {seq_len[sid]}")
            fl[sid] = (df["Predicted Score for Disorder"].astype(float).to_numpy(),
                       df["Binary Prediction for Disorder"].astype(int).to_numpy())
    if "DisorderC" in mods:   # fraction of disordered / ordered residues, full length
        dc = pd.DataFrame([[b.mean(), 1 - b.mean()] for _, b in (fl[s] for s in ids)],
                          index=pd.Index(ids, name="name"), columns=["DisorderC_disorder", "DisorderC_order"])
        tables.append(dc)
        logger.info("DisorderC: 2 features (full length)")
    if "DisorderB" in mods:   # one-hot order/disorder of the first pos_len residues
        cols = [f"DisorderB_{i + 1}-{k}" for i in range(pos_len) for k in ("order", "disorder")]
        rows = []
        for sid in ids:
            b = fl[sid][1][:pos_len]
            rows.append([v for x in b for v in (1.0 - x, float(x))])
        tables.append(pd.DataFrame(rows, index=pd.Index(ids, name="name"), columns=cols))
        logger.info(f"DisorderB: {2 * pos_len} features (first {pos_len})")
    if "Disorder" in mods:   # per-residue flDPnn disorder score of the first pos_len residues
        dis = pd.DataFrame([fl[s][0][:pos_len] for s in ids], index=pd.Index(ids, name="name"),
                           columns=[f"Disorder_F{i + 1}" for i in range(pos_len)])
        tables.append(dis)
        logger.info(f"Disorder: {pos_len} features (first {pos_len})")

    if not tables:
        raise RuntimeError("no modules selected")
    for t in tables:   # ragged output = an encoding that silently assumed equal-length input
        if len(t.index) != len(ids) or set(t.index) != set(ids):
            raise RuntimeError(f"{module_of(t.columns[0])}: rows for {len(set(t.index) & set(ids))} of "
                               f"{len(ids)} sequences")
        n_nan = int(t.isna().sum().sum())
        if n_nan:
            logger.warning(f"{module_of(t.columns[0])}: {n_nan} empty value(s) in output "
                           f"— check this module is length-independent")

    # Step 3: one row per input sequence, in FASTA order
    combined = pd.concat(tables, axis=1, join="outer")
    dup = combined.columns[combined.columns.duplicated()].tolist()
    if dup:
        raise RuntimeError(f"duplicate feature columns: {dup[:5]}")
    missing = [s for s in ids if s not in combined.index]
    if missing:
        raise RuntimeError(f"no features produced for {missing[:5]}")
    combined = combined.loc[ids]
    combined.index.name = "name"
    result = out / f"{fasta_path.stem}_combined_features.tsv"
    combined.to_csv(result, sep="\t")
    info = {"extractor_version": EXTRACTOR_VERSION, "pos_len": pos_len, "modules": sorted(mods),
            "n_sequences": len(ids), "n_features": combined.shape[1],
            "positional_modules": sorted(positional), "seconds": round(time.time() - t_start, 1),
            "tools_sif": cas_sif.name, "tools_sif_bytes": cas_sif.stat().st_size}
    (out / f"{fasta_path.stem}_extraction_info.json").write_text(json.dumps(info, indent=1))
    logger.info(f"Features: {combined.shape[0]} sequences x {combined.shape[1]} -> {result}")

    shutil.rmtree(str(temp), ignore_errors=True)
    shutil.rmtree(str(feat_dir), ignore_errors=True)
    shutil.rmtree(str(tools_tmp), ignore_errors=True)
    if not keep_supp:
        shutil.rmtree(str(supp), ignore_errors=True)
    return str(result)


def parse_modules(spec):
    if spec in (None, "", "all"):
        return list(ALL_MODULES)
    if spec.startswith("@"):                       # @model/all_feature_names.json
        names = json.load(open(spec[1:]))
        names = names["feature_names"] if isinstance(names, dict) else names
        return modules_for_features(names)
    mods = [m.strip() for m in spec.split(",") if m.strip()]
    bad = [m for m in mods if m not in ALL_MODULES]
    if bad:
        raise SystemExit(f"unknown modules: {bad}. Known: {ALL_MODULES}")
    return mods


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("fasta")
    ap.add_argument("output_dir")
    ap.add_argument("--base_dir", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--modules", default="all",
                    help="'all' (training), comma list, or @all_feature_names.json (serving)")
    ap.add_argument("--exclude", default="",
                    help="comma list of modules to skip, e.g. SSEB,SSEC,SSPB,SSPAC when the "
                         "container has no PSIPRED")
    ap.add_argument("--pos_len", type=int, default=POS_LEN_DEFAULT,
                    help=f"fixed length for position-specific encodings (default {POS_LEN_DEFAULT})")
    ap.add_argument("--tools_sif", default=None,
                    help="tools container (default: BASE/containers/major_tools.sif). Training and "
                         "serving must use the same image; it is recorded in extraction_info.json")
    ap.add_argument("--cmd_timeout", type=int, default=int(os.environ.get("CAS_CMD_TIMEOUT", 7200)),
                    help="limit per tool call in seconds (0 = none; default: env CAS_CMD_TIMEOUT or 7200 = 2 h); "
                         "training with 1 PSI-BLAST thread per protein needs more than the default")
    ap.add_argument("--blast_db", default=None)
    ap.add_argument("--blastdb_dir", default=None)
    ap.add_argument("--no_keep_supp", action="store_true",
                    help="delete PSSM/ss2/flDPnn/SpineX files afterwards (default: keep, enables resume)")
    ap.add_argument("--log", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    a = ap.parse_args()

    logging.basicConfig(level=getattr(logging, a.log), stream=sys.stdout,
                        format="[%(asctime)s] [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    mp.log_to_stderr(getattr(logging, a.log))
    try:
        excl = {m.strip() for m in a.exclude.split(",") if m.strip()}
        bad = excl - set(ALL_MODULES)
        if bad:
            raise SystemExit(f"unknown modules in --exclude: {sorted(bad)}")
        mods = [m for m in parse_modules(a.modules) if m not in excl]
        extract_features(a.fasta, a.output_dir, a.base_dir, a.threads, mods,
                         a.pos_len, a.blast_db, a.blastdb_dir, keep_supp=not a.no_keep_supp,
                         tools_sif=a.tools_sif, cmd_timeout=a.cmd_timeout)
    except Exception as e:
        logger.critical(f"Feature extraction failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
