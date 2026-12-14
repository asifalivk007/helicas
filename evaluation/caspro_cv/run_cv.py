"""
run_cv.py — CasPro-ESM2 5-fold CV on the 330 HELI-Cas training proteins, leakage-free.

  outer folds   prepare.get_cv_splits (HELI-Cas's StratifiedKFold 5, random_state 42); gate F
                checks each protein's fold against HELI-Cas oof_predictions.tsv
  per (fold, seed)
                inner StratifiedShuffleSplit(test_size=--inner-frac, random_state=seed) of the
                264 outer-training proteins -> train / early-stopping monitor; the 66 validation
                proteins are only predicted, once, after training
  decision      argmax (no threshold tuning)
  variants      official      notebook early stopping (stopping-epoch weights)        [primary]
                restore_best  restore the lowest-monitor-loss weights
                refit         official run gives stop epoch E*; retrain from the same seed on
                              all 264 outer-training proteins for E* epochs

Usage:
  python run_cv.py --check-folds-only
  python run_cv.py --variant official --esm cache/esm2_t6_8M_<pooling>_L<len>_330.npy
  python run_cv.py --variant official --mock-features      # pipeline smoke test, random features
"""

import argparse
import hashlib
import json
import platform
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from common import FASTA, HERE, LABELS, METRICS, REPO, cache_path, compute_metrics, get_cv_splits, load_dataset

HELI_OOF_CANDIDATES = [
    REPO / "data/predictions/cross_validation/heli_cas_oof.tsv",
    REPO / "training/oof_predictions.tsv",
]


def find_heli_oof(path):
    if path:
        return Path(path)
    for p in HELI_OOF_CANDIDATES:
        if p.exists():
            return p
    return None


def check_folds(folds, y, heli_oof):
    """Gate F: fold assignment and labels identical to HELI-Cas OOF."""
    ours = np.empty(len(y), dtype=int)
    for k, (_, va) in enumerate(folds):
        ours[va] = k
    if heli_oof is None:
        print("[F] WARNING: HELI-Cas oof_predictions.tsv not found — fold identity NOT checked")
        return ours
    h = pd.read_csv(heli_oof, sep="\t").sort_values("index")
    if not (h["index"].to_numpy() == np.arange(len(y))).all():
        sys.exit("[F] FAIL: HELI-Cas OOF index is not 0..N-1")
    bad_fold = int((h["fold"].to_numpy() != ours).sum())
    bad_label = int((h["label"].to_numpy() != y).sum())
    if bad_fold or bad_label:
        sys.exit(f"[F] FAIL: {bad_fold} fold and {bad_label} label mismatches vs {heli_oof}")
    print(f"[F] PASS: folds and labels identical to {heli_oof}  "
          f"(fold sizes {np.bincount(ours).tolist()})")
    return ours


def load_features(path, n_cols, ids):
    X = np.load(path)
    id_file = Path(path).with_suffix(".ids.txt")
    if X.shape != (len(ids), n_cols) or not np.isfinite(X).all():
        sys.exit(f"ERROR: {path} has shape {X.shape} or non-finite values")
    if id_file.read_text().split() != ids:
        sys.exit(f"ERROR: {id_file} does not list the proteins in labels.csv order")
    return X.astype(np.float32)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def mean_sd(v):
    v = np.asarray(v, dtype=float)
    return {"mean": float(v.mean()), "sd": float(v.std(ddof=1)) if len(v) > 1 else float("nan"), "n": len(v)}


def run(args, ids, y, folds, X_esm, X_aatp, out):
    import torch
    from sklearn.model_selection import StratifiedShuffleSplit
    from caspro_model import (CombinedModel, make_loader, predict, set_seed,
                              train_early_stopping, train_fixed_epochs)

    torch.set_num_threads(args.threads)
    device = torch.device(args.device)
    n = len(y)
    oof = {s: {"prob": np.full(n, np.nan), "pred": np.full(n, -1), "stop": np.zeros(n, dtype=int)}
           for s in args.seeds}
    rows, t0 = [], time.time()
    for k, (tr, va) in enumerate(folds):
        for seed in args.seeds:
            sss = StratifiedShuffleSplit(n_splits=1, test_size=args.inner_frac, random_state=seed)
            itr, imon = next(sss.split(np.zeros(len(tr)), y[tr]))
            fit_idx, mon_idx = tr[itr], tr[imon]

            set_seed(seed)
            model = CombinedModel().to(device)
            train_loader = make_loader(X_esm[fit_idx], X_aatp[fit_idx], y[fit_idx], shuffle=True)
            mon_loader = make_loader(X_esm[mon_idx], X_aatp[mon_idx], y[mon_idx], shuffle=False)
            hist, stop, best = train_early_stopping(model, train_loader, mon_loader, device,
                                                    restore_best=(args.variant == "restore_best"))
            final_epochs = stop
            if args.variant == "refit":
                set_seed(seed)
                model = CombinedModel().to(device)
                full_loader = make_loader(X_esm[tr], X_aatp[tr], y[tr], shuffle=True)
                train_fixed_epochs(model, full_loader, device, stop)
            elif args.variant == "restore_best":
                final_epochs = best

            prob, pred = predict(model, X_esm[va], X_aatp[va], device)
            oof[seed]["prob"][va], oof[seed]["pred"][va], oof[seed]["stop"][va] = prob, pred, stop
            m = compute_metrics(y[va], pred, prob)
            rows.append({"fold": k, "seed": seed, **m, "n_fit": len(fit_idx), "n_monitor": len(mon_idx),
                         "stop_epoch": stop, "best_epoch": best, "final_weights_epoch": final_epochs,
                         "monitor_loss_at_stop": hist[-1][2]})
            print(f"  fold {k} seed {seed:4d}: stop={stop:2d} best={best:2d}  F1={m['macro_f1']:.4f} "
                  f"MCC={m['mcc']:.4f} AUC={m['auc_roc']:.4f}  ({time.time() - t0:.0f}s)", flush=True)

    summary = summarize(pd.DataFrame(rows), oof, ids, y, folds, args.seeds, out)
    summary["elapsed_sec"] = time.time() - t0
    return summary


def summarize(fm, oof, ids, y, folds, seeds, out):
    """Write fold_metrics.tsv and OOF TSVs; return the summary dict."""
    n = len(y)
    fm.to_csv(out / "fold_metrics.tsv", sep="\t", index=False, float_format="%.6f")
    fold_of = np.empty(n, dtype=int)
    for k, (_, va) in enumerate(folds):
        fold_of[va] = k
    for s in seeds:
        assert not np.isnan(oof[s]["prob"]).any() and (oof[s]["pred"] >= 0).all(), f"seed {s}: OOF incomplete"
        pd.DataFrame({"index": np.arange(n), "id": ids, "fold": fold_of, "label": y,
                      "prob": oof[s]["prob"], "pred": oof[s]["pred"], "stop_epoch": oof[s]["stop"]}
                     ).to_csv(out / f"oof_seed{s}.tsv", sep="\t", index=False, float_format="%.6f")
    pmean = np.mean([oof[s]["prob"] for s in seeds], axis=0)
    pd.DataFrame({"index": np.arange(n), "id": ids, "fold": fold_of, "label": y, "prob": pmean,
                  "pred": (pmean > 0.5).astype(int)}
                 ).to_csv(out / "oof_seedmean.tsv", sep="\t", index=False, float_format="%.6f")

    return {
        "seed_averaged_folds": {m: mean_sd(fm.groupby("fold")[m].mean()) for m in METRICS},
        "all_runs": {m: mean_sd(fm[m]) for m in METRICS},
        "per_seed_fold_mean_sd": {str(s): {m: mean_sd(fm[fm.seed == s][m]) for m in METRICS} for s in seeds},
        "pooled_oof_per_seed": {str(s): compute_metrics(y, oof[s]["pred"], oof[s]["prob"]) for s in seeds},
        "pooled_oof_seedmean_prob": compute_metrics(y, (pmean > 0.5).astype(int), pmean),
        "stop_epoch": mean_sd(fm["stop_epoch"]),
    }


def write_summary_md(summary, args, out):
    lines = [f"# CasPro-ESM2 CV on the 330 HELI-Cas proteins — variant `{args.variant}`", "",
             "Mean ± sample SD. *Seed-averaged folds*: metric averaged over the seeds within each fold, "
             "then over the 5 folds (comparable to HELI-Cas's 5-fold numbers). *All runs*: 5 folds × "
             f"{len(args.seeds)} seeds.", "",
             "| Metric | Seed-averaged folds (n=5) | All runs (n=%d) |" % (5 * len(args.seeds)),
             "|---|---|---|"]
    for m in METRICS:
        a, b = summary["seed_averaged_folds"][m], summary["all_runs"][m]
        lines.append(f"| {m} | {a['mean']:.4f} ± {a['sd']:.4f} | {b['mean']:.4f} ± {b['sd']:.4f} |")
    lines += ["", "Pooled OOF (330 proteins) per seed:", "", "| Seed | " + " | ".join(METRICS) + " |",
              "|---|" + "---|" * len(METRICS)]
    for s, m in summary["pooled_oof_per_seed"].items():
        lines.append(f"| {s} | " + " | ".join(f"{m[k]:.4f}" for k in METRICS) + " |")
    m = summary["pooled_oof_seedmean_prob"]
    lines.append("| seed-mean prob | " + " | ".join(f"{m[k]:.4f}" for k in METRICS) + " |")
    st = summary["stop_epoch"]
    lines += ["", f"Early-stopping epoch: {st['mean']:.1f} ± {st['sd']:.1f}"]
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", choices=["official", "restore_best", "refit"], default="official")
    ap.add_argument("--esm", type=Path, help="cache/esm2_t6_8M_<pooling>_L<len>_330.npy (pooling from verify_official.py v1)")
    ap.add_argument("--aatp", type=Path, default=None, help="default cache/aatp_330.npy")
    ap.add_argument("--seeds", type=int, nargs="+", default=[42, 630, 1337])
    ap.add_argument("--inner-frac", type=float, default=0.15)
    ap.add_argument("--device", default="cpu", help="training device (notebook ran on CPU)")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--heli-oof", default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--check-folds-only", action="store_true")
    ap.add_argument("--mock-features", action="store_true", help="random features; smoke test only")
    args = ap.parse_args()

    ids, _, y = load_dataset()
    folds = get_cv_splits(np.zeros((len(y), 1)), y)
    heli_oof = find_heli_oof(args.heli_oof)
    check_folds(folds, y, heli_oof)
    if args.check_folds_only:
        return

    if args.mock_features:
        rng = np.random.default_rng(0)
        X_esm = rng.normal(size=(len(y), 320)).astype(np.float32)
        X_aatp = rng.normal(size=(len(y), 420)).astype(np.float32)
        X_esm[y == 1, :5] += 1.0                     # weak signal so metrics are not all 0.5
        out = args.out or HERE / "results" / f"mock_{args.variant}"
        inputs = {"mock": True}
    else:
        if args.esm is None:
            sys.exit("ERROR: --esm is required (run verify_official.py --check v1, then extract_esm.py)")
        aatp_path = args.aatp or cache_path("aatp_330.npy")
        X_esm, X_aatp = load_features(args.esm, 320, ids), load_features(aatp_path, 420, ids)
        out = args.out or HERE / "results" / args.variant
        inputs = {"esm": str(args.esm), "esm_sha256": sha256(args.esm),
                  "aatp": str(aatp_path), "aatp_sha256": sha256(aatp_path)}
        meta = Path(args.esm).with_suffix(".json")
        if meta.exists():
            inputs["esm_meta"] = json.loads(meta.read_text())
    out.mkdir(parents=True, exist_ok=True)

    import sklearn
    import torch
    config = {"args": {k: str(v) for k, v in vars(args).items()}, "inputs": inputs,
              "fasta_sha256": sha256(FASTA), "labels_sha256": sha256(LABELS),
              "heli_oof": str(heli_oof), "python": platform.python_version(),
              "torch": torch.__version__, "sklearn": sklearn.__version__}
    (out / "run_config.json").write_text(json.dumps(config, indent=2))

    print(f"CasPro-ESM2 CV: variant={args.variant} seeds={args.seeds} inner_frac={args.inner_frac} "
          f"device={args.device} -> {out}")
    summary = run(args, ids, y, folds, X_esm, X_aatp, out)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=float))
    write_summary_md(summary, args, out)
    print((out / "summary.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
