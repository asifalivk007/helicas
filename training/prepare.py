"""
Data loading, the cross-validation split and the metrics shared by the training scripts.

  load_data       the ProFeatX/iFeature matrix and the labels (330 proteins: 165 Cas, 165 non-Cas)
  get_cv_splits   the 5-fold split (stratified, fixed seed)
  evaluate        macro-F1, accuracy, MCC, AUC-ROC, precision, recall
"""

import numpy as np
import time
import os
import sys
import subprocess
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import (
    f1_score, accuracy_score, matthews_corrcoef,
    roc_auc_score, precision_score, recall_score,
)

# ─── CONSTANTS (do not change) ───────────────────────────────────────────────
RANDOM_SEED = 42
N_FOLDS = 5
TIME_BUDGET_SEC = 420      # 7-minute budget (raised for stacking+Boruta+Optuna headroom)
DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
FEATURE_FILE = os.path.join(DATA_DIR, "features.npy")
LABEL_FILE = os.path.join(DATA_DIR, "labels.npy")


# ─── GPU DETECTION & HELPERS ─────────────────────────────────────────────────

def _nvidia_smi_query(query_fields):
    """Run nvidia-smi query, return stdout or None."""
    try:
        result = subprocess.run(
            ["nvidia-smi", f"--query-gpu={query_fields}",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5
        )
        return result.stdout.strip() if result.returncode == 0 else None
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None


def detect_gpu():
    """Detect NVIDIA GPU and report full status."""
    gpu_info = {"available": False, "name": None, "vram_mb": 0}

    raw = _nvidia_smi_query("name,memory.total,driver_version")
    if raw:
        parts = raw.split(",")
        gpu_info.update({
            "available": True,
            "name": parts[0].strip(),
            "vram_mb": int(float(parts[1].strip())),
            "driver": parts[2].strip(),
        })

    # Check CUDA via PyTorch
    try:
        import torch
        gpu_info["cuda_available"] = torch.cuda.is_available()
        if gpu_info["cuda_available"]:
            gpu_info["cuda_version"] = torch.version.cuda
    except ImportError:
        gpu_info["cuda_available"] = False

    # Check RAPIDS cuML
    try:
        import cuml  # noqa: F401
        gpu_info["cuml_available"] = True
    except ImportError:
        gpu_info["cuml_available"] = False

    return gpu_info


def gpu_is_available():
    """Quick check: is an NVIDIA GPU present?"""
    return _nvidia_smi_query("name") is not None


def get_gpu_vram_usage():
    """Current GPU VRAM usage in MB. Returns 0 if no GPU."""
    raw = _nvidia_smi_query("memory.used")
    if raw:
        try:
            return int(float(raw.split("\n")[0]))
        except ValueError:
            pass
    return 0


def get_xgb_tree_method():
    """Best tree_method for XGBoost: 'gpu_hist' if GPU, else 'hist'."""
    return "gpu_hist" if gpu_is_available() else "hist"


def get_lgbm_device():
    """Best device_type for LightGBM: 'gpu' if GPU, else 'cpu'."""
    return "gpu" if gpu_is_available() else "cpu"


def get_catboost_task_type():
    """Best task_type for CatBoost: 'GPU' if available, else 'CPU'."""
    return "GPU" if gpu_is_available() else "CPU"


# ─── DATA LOADING ────────────────────────────────────────────────────────────

def load_data():
    """Load pre-computed feature matrix and labels."""
    if not os.path.exists(FEATURE_FILE) or not os.path.exists(LABEL_FILE):
        print("ERROR: Data files not found!")
        print(f"  Expected: {FEATURE_FILE}")
        print(f"  Expected: {LABEL_FILE}")
        print()
        print("Place your data:")
        print("  np.save('data/features.npy', X)  # shape (330, 69805)")
        print("  np.save('data/labels.npy', y)    # shape (330,), 0/1")
        print("See training/README.md (build_training_data.py).")
        sys.exit(1)

    X = np.load(FEATURE_FILE)
    y = np.load(LABEL_FILE)

    assert X.shape[0] == y.shape[0], f"Mismatch: X={X.shape[0]}, y={y.shape[0]}"
    assert set(np.unique(y)).issubset({0, 1}), f"Labels must be 0/1, got {np.unique(y)}"

    print(f"Loaded data: X={X.shape}, y={y.shape}")
    print(f"  Positives: {(y == 1).sum()}, Negatives: {(y == 0).sum()}")

    # GPU status
    gpu = detect_gpu()
    if gpu["available"]:
        print(f"  GPU: {gpu['name']} ({gpu['vram_mb']} MB VRAM)")
        print(f"  cuML: {'yes' if gpu.get('cuml_available') else 'no'}")
        print(f"  CUDA: {gpu.get('cuda_version', 'n/a')}")
        print(f"  XGBoost tree_method: {get_xgb_tree_method()}")
        print(f"  LightGBM device: {get_lgbm_device()}")
        print(f"  CatBoost task_type: {get_catboost_task_type()}")
    else:
        print(f"  GPU: not detected — all models run on CPU")

    return X, y


def get_cv_splits(X, y):
    """Return list of (train_idx, val_idx) from stratified K-fold."""
    skf = StratifiedKFold(n_splits=N_FOLDS, shuffle=True, random_state=RANDOM_SEED)
    return list(skf.split(X, y))


# ─── EVALUATION ──────────────────────────────────────────────────────────────

def evaluate(y_true, y_pred, y_prob=None):
    """Compute all metrics. Returns dict."""
    metrics = {
        "macro_f1": f1_score(y_true, y_pred, average="macro"),
        "accuracy": accuracy_score(y_true, y_pred),
        "mcc": matthews_corrcoef(y_true, y_pred),
        "precision": precision_score(y_true, y_pred, average="macro"),
        "recall": recall_score(y_true, y_pred, average="macro"),
        "f1_pos": f1_score(y_true, y_pred, pos_label=1),
        "f1_neg": f1_score(y_true, y_pred, pos_label=0),
    }
    if y_prob is not None:
        try:
            metrics["auc_roc"] = roc_auc_score(y_true, y_prob)
        except ValueError:
            metrics["auc_roc"] = 0.0
    return metrics


def print_results(all_fold_metrics, elapsed_sec):
    """Print results in grep-friendly format."""
    avg = {}
    for key in all_fold_metrics[0]:
        if isinstance(all_fold_metrics[0][key], (int, float, np.floating, np.integer)):
            vals = [m[key] for m in all_fold_metrics]
            avg[key] = np.mean(vals)
            avg[f"{key}_std"] = np.std(vals)

    print(f"\nval_macro_f1: {avg['macro_f1']:.6f}")
    print(f"val_macro_f1_std: {avg['macro_f1_std']:.6f}")
    print(f"val_accuracy: {avg['accuracy']:.6f}")
    print(f"val_mcc: {avg['mcc']:.6f}")
    if "auc_roc" in avg:
        print(f"val_auc_roc: {avg['auc_roc']:.6f}")
    print(f"val_precision: {avg['precision']:.6f}")
    print(f"val_recall: {avg['recall']:.6f}")
    print(f"val_f1_pos: {avg['f1_pos']:.6f}")
    print(f"val_f1_neg: {avg['f1_neg']:.6f}")
    print(f"elapsed_sec: {elapsed_sec:.1f}")
    print(f"time_budget_sec: {TIME_BUDGET_SEC}")

    vram = get_gpu_vram_usage()
    if vram > 0:
        print(f"peak_vram_mb: {vram}")

    print("\n--- Per-fold breakdown ---")
    for i, m in enumerate(all_fold_metrics):
        auc_str = f"  auc={m.get('auc_roc', 0):.4f}" if "auc_roc" in m else ""
        print(f"  Fold {i}: macro_f1={m['macro_f1']:.4f}  "
              f"acc={m['accuracy']:.4f}  mcc={m['mcc']:.4f}{auc_str}")


# ─── TIMING GUARD ────────────────────────────────────────────────────────────

class TimeBudget:
    """Context manager that enforces the time budget."""
    def __init__(self):
        self.start = None

    def __enter__(self):
        self.start = time.time()
        return self

    def __exit__(self, *args):
        pass

    def elapsed(self):
        return time.time() - self.start

    def remaining(self):
        return max(0, TIME_BUDGET_SEC - self.elapsed())

    def exceeded(self):
        return self.elapsed() > TIME_BUDGET_SEC
