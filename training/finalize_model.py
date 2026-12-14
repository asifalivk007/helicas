"""
Package the trained model for app/predict_from_fasta.py.

  python training/finalize_model.py --out model_new
      --prod training/deployment_models/heli_cas/production_model_multifeature
      --extraction_info training/features/cas_sequences_extraction_info.json

Copies fold_*.joblib, all_feature_names.json and predict.py to --out and records the extraction
settings of the training features (extractor version, pos_len, modules, container) in metadata.json,
so that prediction runs the identical extraction.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "app"))
from cas_feature_extract import modules_for_features, EXTRACTOR_VERSION  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--prod", required=True)
ap.add_argument("--extraction_info", required=True)
ap.add_argument("--out", default=str(HERE.parent / "model_new"))
a = ap.parse_args()
prod, out = Path(a.prod), Path(a.out)
info = json.load(open(a.extraction_info))

folds = sorted(prod.glob("fold_*.joblib"))
if len(folds) != 5:
    sys.exit(f"expected 5 fold artifacts in {prod}, found {len(folds)}")
if info.get("extractor_version") != EXTRACTOR_VERSION:
    sys.exit(f"training features came from extractor {info.get('extractor_version')}, "
             f"this code has {EXTRACTOR_VERSION} — extract the features again")

out.mkdir(parents=True, exist_ok=True)
for f in folds:
    shutil.copy2(f, out / f.name)
shutil.copy2(prod / "all_feature_names.json", out / "all_feature_names.json")
src_predict = prod / "predict.py" if (prod / "predict.py").exists() else HERE.parent / "model" / "predict.py"
shutil.copy2(src_predict, out / "predict.py")

names = json.load(open(out / "all_feature_names.json"))["feature_names"]
modules = modules_for_features(names)
meta = json.load(open(prod / "metadata.json"))
meta.update({
    "extractor_version": EXTRACTOR_VERSION,
    "pos_len": int(info["pos_len"]),
    "inference_modules": modules,
    "training_extraction": {k: info[k] for k in ("n_sequences", "n_features", "modules", "seconds") if k in info},
    "hmm_training_Z": 330,
    "tools_sif": info.get("tools_sif", "major_tools.sif"),
    "tools_sif_bytes": info.get("tools_sif_bytes"),
})
json.dump(meta, open(out / "metadata.json", "w"), indent=2)
print(f"model packaged in {out}: 5 folds, {len(names)} features, pos_len={meta['pos_len']}")
print(f"modules computed at prediction: {modules}")
