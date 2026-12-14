"""
verify_official.py — faithfulness gates on the official CasPro-ESM2 Dataset-1 files.

  v1  Which ESM-2 pooling / length handling reproduces model/Cas300_esm.csv? Embeds the 300
      dataset1_train.fasta sequences and compares 4 candidates row by row:
        mean_res_L0, mean_res_L1022, mean_all_L0, mean_all_L1022
      (rows <= 1022 aa decide the pooling, the 27 rows > 1022 aa decide the length handling).
  v2  Is our CombinedModel the official one?
        (i)  official best_combined_model.pth + Cas118_esm.csv / test_aatp.csv must give the
             paper's Table 2 test metrics;
        (ii) retraining with the notebook protocol (seed 630, CPU, monitor = their test set, as
             in the notebook) is compared epoch by epoch with the notebook's printed losses.

--official is a git clone of https://github.com/ChaoruiYan019/CasPro-ESM2 (files in dataset/ and model/).

Usage:
  python verify_official.py --official official/ --check all
"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from common import HERE, compute_metrics, read_fasta

PAPER_TEST = {"acc": 0.9576, "sp": 0.9153, "sn": 1.0000, "mcc": 0.9186, "auc_roc": 0.9736}
# Notebook output (seed 630): epoch, training loss, validation(=test) loss; early stop after epoch 22.
NOTEBOOK_LOG = [(1, 0.6841, 0.6646), (2, 0.6296, 0.5707), (3, 0.5016, 0.3976), (4, 0.2961, 0.3564),
                (5, 0.2665, 0.2298), (6, 0.1928, 0.2154), (7, 0.1622, 0.1847), (8, 0.1234, 0.1904),
                (9, 0.1072, 0.2267), (10, 0.0889, 0.2103), (11, 0.0772, 0.1674), (12, 0.0898, 0.1648),
                (13, 0.1043, 0.3593), (14, 0.1142, 0.3455), (15, 0.0997, 0.3371), (16, 0.1111, 0.2246),
                (17, 0.0741, 0.1452), (18, 0.0597, 0.1481), (19, 0.0636, 0.1489), (20, 0.0602, 0.2157),
                (21, 0.0385, 0.4479), (22, 0.0579, 0.1888)]
TOL = 1e-4


def find(official, name):
    for sub in ("model", "features", "dataset", "."):
        p = official / sub / name
        if p.exists():
            return p
    raise FileNotFoundError(f"{name} not found under {official}/{{model,features,dataset}}")


def read_official(official):
    rd = lambda n: pd.read_csv(find(official, n)).values.astype(np.float32)   # header row, as the notebook
    return {"esm_tr": rd("Cas300_esm.csv"), "esm_te": rd("Cas118_esm.csv"),
            "aatp_tr": rd("train_aatp.csv"), "aatp_te": rd("test_aatp.csv"),
            "y_tr": np.load(find(official, "y_train.npy")).ravel().astype(int),
            "y_te": np.load(find(official, "y_test.npy")).ravel().astype(int)}


def check_v1(official, device):
    from extract_esm import load_esm, pool, token_reps
    off = read_official(official)["esm_tr"]
    seqs = [r[2] for r in read_fasta(find(official, "dataset1_train.fasta"))]
    assert len(seqs) == off.shape[0] == 300, (len(seqs), off.shape)
    long_rows = np.array([len(s) > 1022 for s in seqs])
    print(f"[v1] {len(seqs)} sequences, {long_rows.sum()} longer than 1022 aa, device={device}")

    model, conv = load_esm(device)
    cands = {k: [] for k in ("mean_res_L0", "mean_res_L1022", "mean_all_L0", "mean_all_L1022")}
    for i, s in enumerate(seqs):
        full = token_reps(model, conv, s, device)
        trunc = token_reps(model, conv, s[:1022], device) if len(s) > 1022 else full
        for pooling in ("mean_res", "mean_all"):
            cands[f"{pooling}_L0"].append(pool(full, pooling))
            cands[f"{pooling}_L1022"].append(pool(trunc, pooling))
        if (i + 1) % 50 == 0:
            print(f"    {i + 1}/300", flush=True)

    report, winners = {}, []
    for name, rows in cands.items():
        X = np.array(rows, dtype=np.float32)
        d = np.abs(X - off).max(axis=1)                    # per-row max |diff|, same row order
        dist = ((X[:, None, :] - off[None, :, :]) ** 2).sum(-1)
        nn_ok = float((dist.argmin(axis=0) == np.arange(300)).mean())
        r = {"max_diff_short": float(d[~long_rows].max()), "max_diff_long": float(d[long_rows].max()),
             "median_diff": float(np.median(d)), "nearest_row_is_same_row": nn_ok,
             "pass": bool(d.max() < TOL)}
        report[name] = r
        winners += [name] if r["pass"] else []
        print(f"  {name:15s} max|diff| short={r['max_diff_short']:.2e} long={r['max_diff_long']:.2e} "
              f"median={r['median_diff']:.2e} same-row-NN={nn_ok:.3f}  {'PASS' if r['pass'] else 'fail'}")
    if winners:
        pooling, L = winners[0].rsplit("_L", 1)
        print(f"[v1] PASS: {winners}. Use: python extract_esm.py --pooling {pooling} --max-len {L}")
    else:
        print("[v1] FAIL: no candidate reproduces Cas300_esm.csv within 1e-4 — record in DEVIATIONS.md")
    return {"candidates": report, "winners": winners, "tol": TOL}


def check_v2(official):
    from caspro_model import (CombinedModel, make_loader, predict, set_seed,
                              train_early_stopping)
    f = read_official(official)
    cpu = torch.device("cpu")
    out = {}

    model = CombinedModel()
    model.load_state_dict(torch.load(find(official, "best_combined_model.pth"), map_location=cpu,
                                     weights_only=True))
    prob, pred = predict(model, f["esm_te"], f["aatp_te"], cpu)
    m = compute_metrics(f["y_te"], pred, prob)
    ok = all(round(m[k], 4) == v for k, v in PAPER_TEST.items())    # paper prints 4 decimals
    print("[v2-i] official weights on Dataset-1 test: " +
          "  ".join(f"{k}={m[k]:.4f} (paper {v:.4f})" for k, v in PAPER_TEST.items()) +
          f"  -> {'PASS' if ok else 'FAIL'}")
    out["pretrained"] = {"metrics": m, "pass": ok}

    set_seed(630)
    model = CombinedModel()
    train_loader = make_loader(f["esm_tr"], f["aatp_tr"], f["y_tr"], shuffle=True)
    test_loader = make_loader(f["esm_te"], f["aatp_te"], f["y_te"], shuffle=False)
    hist, stop, best = train_early_stopping(model, train_loader, test_loader, cpu, restore_best=False)
    prob, pred = predict(model, f["esm_te"], f["aatp_te"], cpu)
    m2 = compute_metrics(f["y_te"], pred, prob)
    print(f"[v2-ii] retrain seed 630 (notebook protocol): stopped after epoch {stop} "
          f"(notebook: 22), test acc={m2['acc']:.4f} mcc={m2['mcc']:.4f} auc={m2['auc_roc']:.4f}")
    print("   epoch  train(ours)  train(nb)   val(ours)  val(nb)")
    nb = {e: (t, v) for e, t, v in NOTEBOOK_LOG}
    for e, t, v in hist:
        t_nb, v_nb = nb.get(e, (float("nan"), float("nan")))
        print(f"   {e:5d}  {t:10.4f}  {t_nb:9.4f}  {v:10.4f}  {v_nb:8.4f}")
    diffs = [abs(t - nb[e][0]) for e, t, _ in hist if e in nb]
    out["retrain"] = {"stop_epoch": stop, "best_epoch": best, "metrics": m2, "history": hist,
                      "max_train_loss_diff_vs_notebook": max(diffs) if diffs else None,
                      "exact_match_4dp": stop == 22 and all(round(t, 4) == nb[e][0] for e, t, _ in hist)}
    print(f"[v2-ii] max |train-loss diff| vs notebook = {out['retrain']['max_train_loss_diff_vs_notebook']:.4f} "
          f"(exact 4-dp match: {out['retrain']['exact_match_4dp']}; platform float differences can break it)")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--official", type=Path, required=True)
    ap.add_argument("--check", choices=["v1", "v2", "all"], default="all")
    ap.add_argument("--device", default="auto", help="ESM device for v1")
    args = ap.parse_args()
    from extract_esm import pick_device

    res = {}
    if args.check in ("v2", "all"):
        res["v2"] = check_v2(args.official)
    if args.check in ("v1", "all"):
        res["v1"] = check_v1(args.official, pick_device(args.device))
    out = HERE / "results" / f"verify_official_{args.check}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(res, indent=2, default=float))
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
