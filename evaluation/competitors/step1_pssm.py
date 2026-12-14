"""PSSMs for the competitor runs (env helicas). Finished files are kept, so a stopped run can be restarted.

ours : HELI-Cas settings (3 iterations, E 0.001, inclusion 0.005, comp_based_stats 2; non-standard residues -> A)
css  : the settings in the CRISPRCasStack code (-num_iterations 3, all other options default). Its code passes the
       single sequence with -in_msa, which BLAST+ 2.15.0 rejects, so it is passed with -query
Both use the UniRef50 database and the container of the final HELI-Cas model."""
import argparse, csv, hashlib, logging, shutil, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
HERE = Path(__file__).resolve().parent; BASE = HERE.parents[1]
sys.path.insert(0, str(BASE / "app"))
import cas_feature_extract as X
ap = argparse.ArgumentParser(); ap.add_argument("--threads", type=int, default=12)
ap.add_argument("--only", choices=["ours", "css"]); ap.add_argument("--limit", type=int, default=0); a = ap.parse_args()
X.CMD_TIMEOUT = 12 * 3600
log = logging.getLogger("pssm"); log.addHandler(logging.NullHandler()); log.propagate = False
# the image of the final HELI-Cas model
SHA = "63007ac1affd43726ecf0272d24c2872273c06411f773e7b2574ecc04c4ee9a2"; DB = X.UNIREF50_DB
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""): h.update(b)
    return h.hexdigest()
SIF = BASE / "containers/major_tools.sif"
if not SIF.exists(): sys.exit(f"STOP: {SIF} is missing")
print(f"tools image: {SIF.name} ({'the image' if sha(SIF) == SHA else 'NOT the image'} used in the article)", flush=True)
rows = list(csv.DictReader(open(HERE / "inputs/sequences.tsv"), delimiter="\t"))
clean = lambda s: "".join(c if c in X.STD_AA else "A" for c in s)
jobs = {"ours": {}, "css": {}}
for r in rows:
    if r["set"] != "Cas300": jobs["ours"][r["key"]] = clean(r["seq"])
    if r["set"] in ("D1", "D2", "Cas118"): jobs["css"][r["key"]] = r["seq"]
out = {k: HERE / "pssm" / k for k in jobs}
for p in out.values(): p.mkdir(parents=True, exist_ok=True)

# reuse the training PSSMs (same settings and database), matched by their full sequence
old = BASE / "training/features/supplementary_files/pssm"
want = {s: k for k, s in jobs["ours"].items()}; n = 0
for f in (old.glob("*.pssm") if old.is_dir() else []):
    k = want.get(X.residues_in_file(f, "pssm"))
    if k and not (out["ours"] / f"{k}.pssm").exists():
        shutil.copy(f, out["ours"] / f"{k}.pssm"); n += 1
print(f"training PSSMs copied now: {n}", flush=True)

def one(kind, key, seq):
    dst = out[kind] / f"{key}.pssm"
    tmp = Path(tempfile.mkdtemp(prefix=f"{kind}_{key}_", dir=HERE / "pssm"))
    try:
        (tmp / "q.fasta").write_text(f">{key}\n{seq}\n")
        cmd = ["psiblast", "-num_threads", "1", "-db", DB, "-num_iterations", "3", "-out_ascii_pssm", "/work/q.pssm", "-out", "/work/q.out"]
        cmd += ["-query", "/work/q.fasta"]
        if kind == "ours": cmd += ["-inclusion_ethresh", "0.005", "-evalue", "0.001", "-comp_based_stats", "2"]
        X.run_in_sif(SIF, BASE, cmd, log, bind_paths=[f"{tmp}:/work"], cwd="/work", tmpdir=tmp)
        if not X.file_ok(tmp / "q.pssm", "pssm", seq): raise RuntimeError("no complete PSSM written")
        shutil.move(str(tmp / "q.pssm"), str(dst))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

failed = []
for kind in ([a.only] if a.only else ["ours", "css"]):
    todo = [(k, s) for k, s in jobs[kind].items() if not X.file_ok(out[kind] / f"{k}.pssm", "pssm", s)]
    todo.sort(key=lambda t: len(t[1]), reverse=not a.limit)   # longest first, so no long search is left for the end
    if a.limit: todo = todo[:a.limit]
    print(f"{kind}: {len(todo)} of {len(jobs[kind])} to compute, {a.threads} at a time", flush=True); t0 = time.time()
    with ThreadPoolExecutor(a.threads) as ex:
        fut = {ex.submit(one, kind, k, s): k for k, s in todo}
        for i, f in enumerate(as_completed(fut), 1):
            try: f.result()
            except Exception as e: failed.append((kind, fut[f])); print(f"FAILED {kind} {fut[f]}: {str(e)[-400:]}", flush=True)
            if i % 10 == 0 or i == len(todo): print(f"  {kind} {i}/{len(todo)}  {(time.time() - t0) / 60:.0f} min", flush=True)
print("FAILED: " + str(failed) if failed else "STEP 1 OK", flush=True); sys.exit(bool(failed))
