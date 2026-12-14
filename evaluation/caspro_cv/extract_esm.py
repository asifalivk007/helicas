"""
extract_esm.py — per-protein ESM-2 (esm2_t6_8M_UR50D, 320-d, last layer = 6) vectors.

CasPro-ESM2 feeds one 320-d vector per protein to its CNN (model/Cas300_esm.csv is 300 x 320).
Pooling options (verify_official.py v1 decides which one reproduces Cas300_esm.csv):
  mean_res  mean over residue tokens 1..L (BOS/EOS excluded; fair-esm extract.py `--include mean`)
  mean_all  mean over all tokens incl. BOS and EOS
--max-len N truncates the sequence to its first N residues before embedding (fair-esm
extract.py default is 1022); 0 = full length (ESM-2 uses rotary positions, so no hard limit).

Usage:
  python extract_esm.py --pooling mean_res --max-len 0
  -> cache/esm2_t6_8M_<pooling>_L<max-len>.npy + .ids.txt (330 proteins, labels.csv order)
"""

import argparse
import json
import sys
import time

import numpy as np
import torch

from common import cache_path, load_dataset, read_fasta

LAYER = 6


def load_esm(device):
    import esm
    model, alphabet = esm.pretrained.esm2_t6_8M_UR50D()
    model = model.eval().to(device)
    return model, alphabet.get_batch_converter()


def token_reps(model, converter, seq, device):
    """(L+2, 320) final-layer token representations for one sequence (BOS, residues, EOS)."""
    _, _, tokens = converter([("q", seq)])
    with torch.no_grad():
        try:
            out = model(tokens.to(device), repr_layers=[LAYER], return_contacts=False)
        except torch.cuda.OutOfMemoryError:
            torch.cuda.empty_cache()
            print(f"    CUDA OOM at L={len(seq)}; this sequence on CPU", flush=True)
            out = model.cpu()(tokens, repr_layers=[LAYER], return_contacts=False)
            model.to(device)
    return out["representations"][LAYER][0].float().cpu().numpy()


def pool(reps, pooling):
    if pooling == "mean_res":
        return reps[1:-1].mean(0)
    if pooling == "mean_all":
        return reps.mean(0)
    raise ValueError(pooling)


def embed(seqs, pooling, max_len, device, log_every=25):
    model, converter = load_esm(device)
    out, t0 = [], time.time()
    for i, s in enumerate(seqs):
        s = s[:max_len] if max_len else s
        out.append(pool(token_reps(model, converter, s, device), pooling))
        if (i + 1) % log_every == 0 or i + 1 == len(seqs):
            print(f"    {i + 1}/{len(seqs)}  ({time.time() - t0:.0f}s)", flush=True)
    return np.array(out, dtype=np.float32)


def pick_device(name):
    if name == "auto":
        return torch.device("cuda" if torch.cuda.is_available() else "cpu")
    return torch.device(name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pooling", choices=["mean_res", "mean_all"], required=True)
    ap.add_argument("--max-len", type=int, required=True, help="residues kept; 0 = full length")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--fasta", default=None, help="default: the 330-protein training FASTA")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    if args.fasta:
        recs = read_fasta(args.fasta)
        ids, seqs = [r[0] for r in recs], [r[2] for r in recs]
        tag = "custom"
    else:
        ids, seqs, _ = load_dataset()
        tag = "330"
    out = cache_path(f"esm2_t6_8M_{args.pooling}_L{args.max_len}_{tag}.npy")
    if out.exists() and not args.force:
        sys.exit(f"{out} exists (use --force to recompute)")

    device = pick_device(args.device)
    print(f"ESM-2 t6_8M, pooling={args.pooling}, max_len={args.max_len or 'full'}, device={device}, "
          f"N={len(seqs)}, longest={max(map(len, seqs))}, >1022: {sum(len(s) > 1022 for s in seqs)}")
    X = embed(seqs, args.pooling, args.max_len, device)
    assert X.shape == (len(seqs), 320) and np.isfinite(X).all()
    np.save(out, X)
    out.with_suffix(".ids.txt").write_text("\n".join(ids) + "\n")
    import esm
    out.with_suffix(".json").write_text(json.dumps({
        "checkpoint": "esm2_t6_8M_UR50D", "layer": LAYER, "pooling": args.pooling,
        "max_len": args.max_len, "device": str(device), "n": len(seqs),
        "torch": torch.__version__, "fair_esm": getattr(esm, "__version__", "?")}, indent=2))
    print(f"Saved {X.shape} -> {out}")


if __name__ == "__main__":
    main()
