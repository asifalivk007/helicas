#!/usr/bin/env python3
"""
HELI-Cas compute worker.

Polls the bridge (worker.php) over outbound HTTPS, runs
app/predict_from_fasta.py for each claimed job, and posts the results back.
The compute server opens no ports; it only makes outbound requests.

Python standard library only. The worker runs under the system python3,
while the pipeline itself runs under CAS_PYTHON (the conda env that has
numpy/pandas/biopython/pyhmmer/scikit-learn/catboost/lightgbm).

Usage
-----
  python3 helicas_worker.py                     # run the polling loop (systemd)
  python3 helicas_worker.py --ping              # check BRIDGE_URL + WORKER_TOKEN
  python3 helicas_worker.py --selftest          # preflight: deps, containers, DBs
  python3 helicas_worker.py --selftest --run examples/example_1.fasta
                                                # run one real prediction locally

Configuration (environment; worker.env next to this script is loaded too)
-------------------------------------------------------------------------
  BRIDGE_URL        https://heli-cas.abrl.in/worker.php
  WORKER_TOKEN      shared secret (same as worker_token in config.php)
  CAS_BASE          cas_classifier root (default: two levels above this file)
  CAS_PYTHON        python of the pipeline env (default: this python)
  MAX_PARALLEL      concurrent jobs            (default 2)
  THREADS_PER_JOB   --threads per job          (default 8)
  POLL_SECONDS      idle poll interval         (default 5)
  HEARTBEAT_SECONDS progress heartbeat         (default 30)
  JOB_TIMEOUT       seconds before a job is killed (default 7200)
  KEEP_WORK         1 = keep work dirs of successful jobs (default 0)
  WORK_DIR          per-job scratch (default $CAS_BASE/work/bridge)
  BLAST_DB, BLASTDB_DIR  optional, passed through to predict_from_fasta.py
  BRIDGE_CONNECT    host:port to connect to instead of the BRIDGE_URL host, e.g.
                    203.0.113.10:443 to test a server before DNS points to it.
                    The certificate is still verified for the BRIDGE_URL host.
  https_proxy       honoured automatically if the institute needs a proxy
"""

import argparse
import collections
import csv
import hashlib
import hmac
import http.client
import json
import logging
import os
import re
import secrets
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

VERSION = "1.2.0"   # requests and responses are signed; the token is never sent
SCRIPT_DIR = Path(__file__).resolve().parent

log = logging.getLogger("helicas-worker")


# ── Configuration ────────────────────────────────────────────────────────────

def load_env_file(path):
    """Load KEY=VALUE lines into os.environ without overriding existing vars."""
    path = Path(path)
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key, val = key.strip(), val.strip().strip('"').strip("'")
        os.environ.setdefault(key, val)


class Config:
    def __init__(self):
        def env(key, default=None):
            # strip() also removes a stray '\r' from a worker.env saved with CRLF
            val = os.environ.get(key)
            return val.strip() if val is not None and val.strip() else default
        self.bridge_url   = env("BRIDGE_URL", "").strip()
        self.token        = env("WORKER_TOKEN", "").strip()
        self.cas_base     = Path(env("CAS_BASE") or SCRIPT_DIR.parent.parent).resolve()
        self.cas_python   = env("CAS_PYTHON") or sys.executable
        self.max_parallel = max(1, int(env("MAX_PARALLEL", "2")))
        self.threads      = max(1, int(env("THREADS_PER_JOB", "8")))
        self.poll_s       = max(1, int(env("POLL_SECONDS", "5")))
        self.heartbeat_s  = max(10, int(env("HEARTBEAT_SECONDS", "30")))
        self.job_timeout  = int(env("JOB_TIMEOUT", "7200"))
        self.keep_work    = env("KEEP_WORK", "0").lower() in ("1", "true", "yes")
        self.work_dir     = Path(env("WORK_DIR") or self.cas_base / "work" / "bridge")
        self.blast_db     = env("BLAST_DB")
        self.blastdb_dir  = env("BLASTDB_DIR")
        self.worker_id    = env("WORKER_ID") or socket.gethostname()
        self.connect      = env("BRIDGE_CONNECT")
        self.opener       = make_opener(self.connect)

    @property
    def outbox_dir(self):
        return self.work_dir / "_outbox"

    def describe(self):
        via = f" via {self.connect}" if self.connect else ""
        return (f"bridge={self.bridge_url or '(unset)'}{via} base={self.cas_base} "
                f"python={self.cas_python} parallel={self.max_parallel} "
                f"threads/job={self.threads} work={self.work_dir}")


# ── Bridge client ────────────────────────────────────────────────────────────

class BridgeError(Exception):
    """Network-level failure talking to the bridge (retry later)."""


def make_opener(connect):
    """urllib opener; with connect='host:port' the TCP connection goes there
    while SNI and certificate verification still use the URL's host name."""
    if not connect:
        return urllib.request.build_opener()
    host, _, port = connect.rpartition(":")
    addr = (host, int(port))

    class DirectHTTPSConnection(http.client.HTTPSConnection):
        def connect(self):
            sock = socket.create_connection(addr, self.timeout)
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)

    class DirectHTTPSHandler(urllib.request.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(DirectHTTPSConnection, req, context=self._context)

    # no ProxyHandler: the connection goes straight to the given address
    return urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                       DirectHTTPSHandler(context=ssl.create_default_context()))


def sign(token, *parts):
    """HMAC-SHA256 of the parts joined by newlines; must match sign() in bridge_lib.php."""
    return hmac.new(token.encode("utf-8"), "\n".join(parts).encode("utf-8"), hashlib.sha256).hexdigest()


def call_bridge(cfg, action, payload=None, timeout=30):
    """POST to worker.php?action=...; return (http_status, parsed_json_or_None).

    The token never leaves this machine. Each request carries a signature over the action,
    the time, a one-time nonce and the body; the bridge rejects stale or replayed ones and
    signs its answer over our signature and its body. So a server that is not ours (the name
    pointed elsewhere, interception) learns nothing it can reuse and cannot hand us jobs."""
    body = json.dumps(dict(payload or {}, worker_id=cfg.worker_id)).encode("utf-8")
    ts, nonce = str(int(time.time())), secrets.token_hex(16)
    req_sig = sign(cfg.token, "req", action, ts, nonce, hashlib.sha256(body).hexdigest())
    req = urllib.request.Request(
        f"{cfg.bridge_url}?action={action}",
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Worker-Time": ts,
            "X-Worker-Nonce": nonce,
            "X-Worker-Signature": req_sig,
            "User-Agent": f"helicas-worker/{VERSION}",
        },
    )
    try:
        with cfg.opener.open(req, timeout=timeout) as resp:
            status, headers, raw = resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as exc:
        status, headers, raw = exc.code, exc.headers, exc.read()
    except (urllib.error.URLError, socket.timeout, ConnectionError, OSError) as exc:
        raise BridgeError(str(exc)) from exc

    try:
        data = json.loads(raw) if raw else None
    except ValueError:
        data = {"detail": raw[:300].decode("utf-8", "replace")}
    expected = sign(cfg.token, "resp", req_sig, str(status), hashlib.sha256(raw).hexdigest())
    if not hmac.compare_digest(expected, headers.get("X-Bridge-Signature") or ""):
        detail = (data or {}).get("detail", "") if isinstance(data, dict) else ""
        raise BridgeError(
            f"HTTP {status} answer not signed by the HELI-Cas bridge ({str(detail)[:120]!r}). "
            f"Either WORKER_TOKEN differs from config.php, worker.php is older than worker "
            f"{VERSION}, or {urllib.parse.urlsplit(cfg.bridge_url).hostname} does not point "
            f"to our server (check DNS).")
    if status >= 500:
        raise BridgeError(f"HTTP {status}: {data}")
    return status, data


# ── Outbox: results survive network outages and restarts ─────────────────────

def outbox_put(cfg, job_id, action, payload):
    cfg.outbox_dir.mkdir(parents=True, exist_ok=True)
    path = cfg.outbox_dir / f"{job_id}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"action": action, "payload": payload}), encoding="utf-8")
    tmp.replace(path)


_outbox_lock = threading.Lock()


def outbox_flush(cfg):
    """Deliver pending complete/fail messages. Returns False on network error."""
    with _outbox_lock:
        return _outbox_flush_locked(cfg)


def _outbox_flush_locked(cfg):
    if not cfg.outbox_dir.is_dir():
        return True
    for path in sorted(cfg.outbox_dir.glob("*.json")):
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.error("Dropping unreadable outbox file %s", path)
            path.unlink(missing_ok=True)
            continue
        try:
            status, data = call_bridge(cfg, item["action"], item["payload"])
        except BridgeError as exc:
            log.warning("Outbox delivery deferred (%s); will retry.", exc)
            return False
        job_id = item["payload"].get("job_id")
        if status == 200:
            log.info("[%s] %s delivered%s", job_id, item["action"],
                     " (duplicate)" if (data or {}).get("duplicate") else "")
            path.unlink(missing_ok=True)
        else:
            log.error("[%s] %s rejected by bridge (HTTP %s: %s); dropping.",
                      job_id, item["action"], status, data)
            path.unlink(missing_ok=True)
    return True


# ── Pipeline execution ───────────────────────────────────────────────────────

STEP_PROGRESS = [
    ("[Step 1b]", "Step 1/5 — filtering extracted features…"),
    ("[Step 1]",  "Step 1/5 — extracting sequence features (PSI-BLAST, SpineX, flDPnn). "
                  "This is the longest step…"),
    ("[Step 2]",  "Step 2/5 — computing physicochemical features…"),
    ("[Step 3]",  "Step 3/5 — scanning Pfam / PGAP HMM profiles…"),
    ("[Step 4]",  "Step 4/5 — assembling the feature matrix…"),
    ("[Step 5]",  "Step 5/5 — running the ensemble model…"),
]


def build_command(cfg, fasta_path, output_tsv, tmp_dir):
    """Same arguments as api/worker.py _run_local()."""
    cmd = [
        cfg.cas_python, "-u", str(cfg.cas_base / "app" / "predict_from_fasta.py"),
        str(fasta_path),
        "--output",    str(output_tsv),
        "--model_dir", str(cfg.cas_base / "model"),
        "--base_dir",  str(cfg.cas_base),
        "--hmm_dir",   str(cfg.cas_base / "hmm_databases"),
        "--work_dir",  str(tmp_dir),
        "--threads",   str(cfg.threads),
        "--log",       "INFO",
    ]
    if cfg.blast_db:
        cmd += ["--blast_db", cfg.blast_db]
    if cfg.blastdb_dir:
        cmd += ["--blastdb_dir", cfg.blastdb_dir]
    return cmd


def fasta_ids(fasta_text):
    """First whitespace token of each '>' header, in order."""
    return [line[1:].split()[0] for line in fasta_text.splitlines()
            if line.startswith(">") and line[1:].split()]


def restore_ids(results, fasta_text):
    """Feature tools sanitise IDs ('sp|D3E4V5|X' -> 'sp_D3E4V5_X'); map them
    back to the submitted header so the site can match lengths and labels."""
    original = fasta_ids(fasta_text)
    by_sanitised = {re.sub(r"[^A-Za-z0-9_.\-]", "_", sid): sid for sid in original}
    for r in results:
        sid = r["sequence_id"]
        if sid not in original:
            r["sequence_id"] = by_sanitised.get(re.sub(r"[^A-Za-z0-9_.\-]", "_", sid), sid)
    if len(results) == 1 and len(original) == 1:   # single-sequence jobs: unambiguous
        results[0]["sequence_id"] = original[0]
    return results


def parse_results_tsv(path):
    """Port of api/worker.py _df_to_results() using the csv module."""
    results = []
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            label = (row.get("label") or "").strip()
            pred = (row.get("prediction") or "").strip()
            if label in ("Cas", "Non-Cas"):
                pred_label = label
            elif pred in ("Cas", "Non-Cas"):
                pred_label = pred
            else:
                pred_label = "Cas" if pred in ("1", "1.0", "True", "true") else "Non-Cas"
            results.append({
                "sequence_id": str(row["sequence_id"]),
                "prediction":  pred_label,
                "probability": float(row.get("probability") or 0.0),
                "fold_votes":  int(float(row.get("fold_votes") or 0)),
            })
    return results


class PipelineRun:
    """One execution of predict_from_fasta.py with progress + timeout + kill."""

    def __init__(self, cfg, job_id, fasta_text, on_progress=None):
        self.cfg = cfg
        self.job_id = job_id
        self.fasta_text = fasta_text
        self.on_progress = on_progress or (lambda msg: None)
        self.job_dir = cfg.work_dir / job_id
        self.proc = None
        self.killed_reason = None

    def kill(self, reason):
        self.killed_reason = reason
        proc = self.proc
        if proc and proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=15)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass

    def run(self):
        """Return ('complete', results) or ('fail', error_text)."""
        self.job_dir.mkdir(parents=True, exist_ok=True)
        fasta_path = self.job_dir / "input.fasta"
        output_tsv = self.job_dir / "results.tsv"
        fasta_path.write_text(self.fasta_text.strip() + "\n", encoding="utf-8")
        cmd = build_command(self.cfg, fasta_path, output_tsv, self.job_dir / "tmp")
        log.info("[%s] running: %s", self.job_id, " ".join(cmd))

        tail = collections.deque(maxlen=60)
        self.on_progress("Starting the prediction pipeline…")
        timer = threading.Timer(self.cfg.job_timeout, self.kill,
                                args=(f"Prediction timed out (>{self.cfg.job_timeout // 60} min).",))
        timer.daemon = True
        started = time.time()
        try:
            with open(self.job_dir / "run.log", "w", encoding="utf-8") as logfh:
                self.proc = subprocess.Popen(
                    cmd, cwd=str(self.cfg.cas_base),
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace",
                    start_new_session=True,      # own process group → killpg reaches apptainer too
                )
                timer.start()
                for line in self.proc.stdout:
                    logfh.write(line)
                    logfh.flush()
                    tail.append(line.rstrip())
                    for marker, msg in STEP_PROGRESS:
                        if marker in line:
                            self.on_progress(msg)
                            break
                rc = self.proc.wait()
        except OSError as exc:
            return "fail", f"Could not start pipeline ({cmd[0]}): {exc}"
        finally:
            timer.cancel()

        elapsed = time.time() - started
        if self.killed_reason:
            return "fail", self.killed_reason
        if rc != 0:
            return "fail", self._public_error(tail, rc)
        if not output_tsv.is_file():
            return "fail", "Output TSV not produced."
        try:
            results = restore_ids(parse_results_tsv(output_tsv), self.fasta_text)
        except (OSError, KeyError, ValueError) as exc:
            return "fail", f"Could not parse results TSV: {exc}"
        if not results:
            return "fail", "Pipeline produced an empty results file."
        log.info("[%s] pipeline finished in %.0fs: %d result(s)", self.job_id, elapsed, len(results))
        return "complete", results

    def _public_error(self, tail, rc):
        """Error text shown to the submitter: drop INFO/DEBUG log noise and
        hide server paths. The full log stays in <job_dir>/run.log."""
        noise = re.compile(r"\] \[(INFO|DEBUG)\] |^\[(INFO|DEBUG|WARNING)/|^\s*$")
        lines = [l for l in tail if not noise.search(l)]
        text = "\n".join(lines or tail).strip() or f"Pipeline exited with code {rc}."
        text = text.replace(str(self.job_dir), "<job>").replace(str(self.cfg.cas_base), "<CAS_BASE>")
        return text[-2000:]

    def cleanup(self, success):
        if success and not self.cfg.keep_work:
            shutil.rmtree(self.job_dir, ignore_errors=True)


class JobRunner(threading.Thread):
    """Runs one claimed job and sends heartbeats while it runs."""

    def __init__(self, cfg, job):
        super().__init__(name=f"job-{job['job_id'][:8]}", daemon=True)
        self.cfg = cfg
        self.job_id = job["job_id"]
        self.progress = "Starting…"
        self.started = time.time()
        self.stop_hb = threading.Event()
        self.released = False
        self.run_obj = PipelineRun(cfg, self.job_id, job["fasta"], on_progress=self._set_progress)

    def _set_progress(self, msg):
        changed = msg != self.progress
        self.progress = msg
        if changed:
            self._heartbeat()

    def _heartbeat(self):
        mins = int((time.time() - self.started) // 60)
        text = f"{self.progress} ({mins} min elapsed)" if mins else self.progress
        try:
            status, _ = call_bridge(self.cfg, "heartbeat", {"job_id": self.job_id, "progress": text})
            if status == 409:
                log.warning("[%s] bridge says job is no longer active", self.job_id)
        except BridgeError as exc:
            log.debug("[%s] heartbeat failed: %s", self.job_id, exc)

    def _heartbeat_loop(self):
        while not self.stop_hb.wait(self.cfg.heartbeat_s):
            self._heartbeat()

    def run(self):
        hb = threading.Thread(target=self._heartbeat_loop, daemon=True)
        hb.start()
        try:
            outcome, data = self.run_obj.run()
        except Exception as exc:  # never let a job thread die silently
            log.exception("[%s] unexpected worker error", self.job_id)
            outcome, data = "fail", f"Worker error: {exc}"
        finally:
            self.stop_hb.set()
        if self.released:
            return  # shutting down: the job was handed back to the queue
        if outcome == "complete":
            outbox_put(self.cfg, self.job_id, "complete", {"job_id": self.job_id, "results": data})
        else:
            log.error("[%s] failed: %s", self.job_id, data.splitlines()[-1] if data else data)
            outbox_put(self.cfg, self.job_id, "fail", {"job_id": self.job_id, "error": data})
        self.run_obj.cleanup(success=(outcome == "complete"))
        outbox_flush(self.cfg)

    def release(self):
        """Stop the pipeline and hand the job back to the queue (shutdown)."""
        self.released = True
        self.run_obj.kill("Worker shutting down.")
        try:
            call_bridge(self.cfg, "release", {"job_id": self.job_id}, timeout=10)
            log.info("[%s] released back to the queue", self.job_id)
        except BridgeError as exc:
            log.warning("[%s] release failed (%s); bridge will requeue it when stale",
                        self.job_id, exc)
        shutil.rmtree(self.run_obj.job_dir, ignore_errors=True)


# ── Main loop ────────────────────────────────────────────────────────────────

def serve(cfg):
    if not cfg.bridge_url or not cfg.token:
        log.error("BRIDGE_URL and WORKER_TOKEN must be set (see worker.env.example).")
        return 2
    if not cfg.bridge_url.startswith("https://"):
        log.warning("BRIDGE_URL is not HTTPS — submitted sequences and results travel unencrypted!")
    cpus = os.cpu_count() or 1
    log.info("HELI-Cas worker %s starting: %s", VERSION, cfg.describe())
    if cfg.max_parallel * cfg.threads > cpus:
        log.warning("MAX_PARALLEL x THREADS_PER_JOB = %d exceeds %d CPUs on this machine.",
                    cfg.max_parallel * cfg.threads, cpus)
    cfg.work_dir.mkdir(parents=True, exist_ok=True)

    stopping = threading.Event()

    def on_signal(signum, _frame):
        log.info("Received signal %s — shutting down.", signum)
        stopping.set()

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)

    active = {}
    backoff = cfg.poll_s
    last_ping = 0.0
    last_error_log = 0.0

    while not stopping.is_set():
        for jid in [j for j, t in active.items() if not t.is_alive()]:
            del active[jid]

        try:
            if not outbox_flush(cfg):
                raise BridgeError("outbox delivery pending")
            if len(active) < cfg.max_parallel:
                status, data = call_bridge(cfg, "claim")
                if status == 200 and data and data.get("job_id"):
                    log.info("[%s] claimed (attempt %s, %d/%d slots busy)",
                             data["job_id"], data.get("attempt"), len(active) + 1, cfg.max_parallel)
                    runner = JobRunner(cfg, data)
                    active[data["job_id"]] = runner
                    runner.start()
                    backoff = cfg.poll_s
                    continue               # try to fill the next slot right away
                if status not in (200, 204):
                    log.error("Unexpected claim response HTTP %s: %s", status, data)
                    backoff = 30
                else:
                    backoff = cfg.poll_s
                last_ping = time.time()
            elif time.time() - last_ping >= cfg.heartbeat_s:
                call_bridge(cfg, "ping")   # keeps the site's "worker online" flag fresh
                last_ping = time.time()
                backoff = cfg.poll_s
        except BridgeError as exc:
            if time.time() - last_error_log > 300 or backoff <= cfg.poll_s:
                log.warning("Bridge unreachable (%s); backing off.", exc)
                last_error_log = time.time()
            backoff = min(max(backoff * 2, cfg.poll_s), 60)

        stopping.wait(backoff)

    for runner in list(active.values()):
        if runner.is_alive():
            runner.release()
    log.info("Worker stopped.")
    return 0


# ── CLI: --ping / --selftest ─────────────────────────────────────────────────

PY_MODULES = ["numpy", "pandas", "Bio", "pyhmmer", "sklearn", "joblib", "catboost", "lightgbm"]

PROBE = r"""
import importlib, json, sys
out = {"python": sys.version.split()[0]}
for m in sys.argv[1:]:
    try:
        mod = importlib.import_module(m)
        out[m] = getattr(mod, "__version__", "ok")
    except Exception as e:
        out[m] = "ERROR: %s" % e
print(json.dumps(out))
"""


def selftest(cfg, run_fasta=None):
    ok = True

    def report(good, label, detail=""):
        nonlocal ok
        ok = ok and good
        print(f"  [{'OK' if good else 'FAIL'}] {label}" + (f" — {detail}" if detail else ""))

    print(f"HELI-Cas worker {VERSION} self-test")
    print(f"  {cfg.describe()}\n")

    b = cfg.cas_base
    # The model's metadata.json decides the extractor and tools image; predict_from_fasta.py
    # reads the same file, so what is printed here is what the prediction will run.
    try:
        meta = json.loads((b / "model" / "metadata.json").read_text())
    except Exception:
        meta = {}
    tools_sif = meta.get("tools_sif") or "major_tools.sif"
    extractor = "cas_feature_extract.py"
    winners = sorted({f.get("winner_name") for f in meta.get("folds", []) if f.get("winner_name")})
    print("Model in use (model/metadata.json):")
    report(bool(meta), "metadata", "" if meta else
           f"cannot read {b / 'model' / 'metadata.json'}")
    print(f"         source      {meta.get('source_model', '?')}")
    print(f"         classifier  {', '.join(winners) or '?'}")
    print(f"         features    {meta.get('n_union_features', '?')}"
          + f", pos_len {meta.get('pos_len', '?')}")
    print(f"         CV macro-F1 {meta.get('val_macro_f1_mean', float('nan')):.4f}")
    print(f"         extractor   app/{extractor}"
          + f" (version {meta.get('extractor_version', '?')})")
    print(f"         tools image containers/{tools_sif}\n")

    print("Python environment (CAS_PYTHON):")
    try:
        out = subprocess.run([cfg.cas_python, "-c", PROBE, *PY_MODULES],
                             capture_output=True, text=True, timeout=120)
        info = json.loads(out.stdout.strip().splitlines()[-1])
        report(True, f"python {info.pop('python')}", cfg.cas_python)
        for mod, ver in info.items():
            report(not str(ver).startswith("ERROR"), mod, str(ver))
    except Exception as exc:
        report(False, "run CAS_PYTHON", str(exc))

    print("\nContainer runtime:")
    runtime = shutil.which("apptainer") or shutil.which("singularity")
    if runtime:
        ver = subprocess.run([runtime, "--version"], capture_output=True, text=True).stdout.strip()
        report(True, runtime, ver)
    else:
        report(False, "apptainer/singularity on PATH", "not found (install apptainer)")

    print("\nData files under CAS_BASE:")
    checks = [
        (b / "app" / "predict_from_fasta.py", "pipeline script"),
        (b / "app" / extractor, "feature extractor"),
        (b / "containers" / tools_sif, "tools container"),
        (b / "containers" / "fldpnn.sif", "flDPnn container"),
        (b / "hmm_databases" / "Pfam-A.hmm", "Pfam-A HMMs"),
        (b / "hmm_databases" / "PGAP_combined.hmm", "PGAP/TIGRFAM HMMs"),
        (b / "spineXpublic", "SpineX"),
        (b / "fldpnn_work", "flDPnn work template"),
        (b / "model" / "all_feature_names.json", "model feature list"),
        (b / "model" / "predict.py", "model predict.py"),
    ] + [(b / "model" / f"fold_{i}.joblib", f"model fold {i}") for i in range(5)]
    for path, label in checks:
        report(path.exists(), label, str(path))
    # fMoRFpred.jar runs ./iupred, a wrapper file next to the IUPRED/ folder.
    # Copies that passed through Windows lose it ('iupred' == 'IUPRED' on NTFS).
    wrapper = b / "fldpnn_work" / "programs" / "fMoRFpred" / "iupred"
    report(wrapper.is_file() and os.access(wrapper, os.X_OK), "fMoRFpred/iupred wrapper",
           str(wrapper) if wrapper.is_file() else
           "MISSING — run: git -C fldpnn_work checkout -- programs/fMoRFpred/iupred")

    blastdir = Path(cfg.blastdb_dir) if cfg.blastdb_dir else b / "blastdb"
    idx = list(blastdir.glob("*.pal")) + list(blastdir.glob("*.psq")) + list(blastdir.glob("*.00.psq"))
    report(bool(idx), "BLAST protein DB index", f"{blastdir} ({len(idx)} index files)")

    print("\nResources:")
    cpus = os.cpu_count() or 1
    need = cfg.max_parallel * cfg.threads
    report(need <= cpus, "CPU budget", f"{cfg.max_parallel} jobs x {cfg.threads} threads = {need} of {cpus} CPUs")
    cfg.work_dir.mkdir(parents=True, exist_ok=True)
    free_gb = shutil.disk_usage(cfg.work_dir).free / 1e9
    report(free_gb > 20, "free disk in WORK_DIR", f"{free_gb:.0f} GB")

    if run_fasta:
        print(f"\nTest prediction on {run_fasta} (THREADS_PER_JOB={cfg.threads}):")
        text = Path(run_fasta).read_text(encoding="utf-8")
        job_id = f"selftest-{int(time.time())}"
        run = PipelineRun(cfg, job_id, text, on_progress=lambda m: print(f"    … {m}"))
        t0 = time.time()
        outcome, data = run.run()
        if outcome == "complete":
            report(True, f"prediction finished in {time.time() - t0:.0f}s")
            print(f"\n    {'sequence_id':40s} prediction  probability  fold_votes")
            for r in data:
                print(f"    {r['sequence_id'][:40]:40s} {r['prediction']:10s}  "
                      f"{r['probability']:.4f}       {r['fold_votes']}/5")
            run.cleanup(success=True)
        else:
            report(False, "prediction", data)
            print(f"    Full log kept at {run.job_dir / 'run.log'}")

    print("\nRESULT:", "all checks passed" if ok else "some checks FAILED")
    return 0 if ok else 1


def ping(cfg):
    if not cfg.bridge_url or not cfg.token:
        print("BRIDGE_URL and WORKER_TOKEN must be set.")
        return 2
    try:
        status, data = call_bridge(cfg, "ping")
    except BridgeError as exc:
        via = f" via {cfg.connect}" if cfg.connect else ""
        print(f"FAIL: cannot reach {cfg.bridge_url}{via}: {exc}")
        return 1
    if status == 200:
        print(f"OK: bridge reachable, signatures verified both ways. {data}")
        return 0
    print(f"FAIL: HTTP {status}: {data}")
    return 1


def main():
    ap = argparse.ArgumentParser(description="HELI-Cas compute worker (polls the bridge).")
    ap.add_argument("--env-file", default=str(SCRIPT_DIR / "worker.env"),
                    help="KEY=VALUE file to load (default: worker.env next to this script)")
    ap.add_argument("--ping", action="store_true", help="check bridge URL and token, then exit")
    ap.add_argument("--selftest", action="store_true", help="check dependencies and data files")
    ap.add_argument("--run", metavar="FASTA", help="with --selftest: run one real prediction locally")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                        format="[%(asctime)s] [%(levelname)s] %(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S")
    load_env_file(args.env_file)
    cfg = Config()

    if args.ping:
        return ping(cfg)
    if args.selftest or args.run:
        return selftest(cfg, run_fasta=args.run)
    return serve(cfg)


if __name__ == "__main__":
    sys.exit(main())
