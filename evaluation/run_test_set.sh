#!/bin/bash
# Run a labelled dataset through the deployed prediction pipeline and score it.
#
#   bash evaluation/run_test_set.sh DATASET [N_PER_CLASS|all] [THREADS]
#
#     DATASET      data/test_sets/D1.fasta, data/test_sets/D2.fasta   (labels in headers: *_Cas_* / *_NonCas_*)
#                  data/training_set                                  (training set + labels.csv)
#     N_PER_CLASS  sequences per class, fixed seed (default: all)
#     THREADS      CPU budget for the pipeline (default 12)
#   env CAS_PYTHON python of the HELI-Cas environment (default: python3)
#   env MODEL_DIR  model folder to evaluate (default: model/)
#   env KEEP_WORK  1 = keep OUT/work (supplementary files) instead of deleting it
#   env REUSE_WORK earlier run folder of the same dataset whose work/ was kept: its PSSM, flDPnn
#                  and SpineX files are hard-linked in and reused (they do not depend on the model)
#
# Outputs: evaluation/runs/<timestamp>_<dataset>_<n>/ — subset.fasta, results.tsv,
# features.tsv (exact model inputs), pipeline.log, metrics.txt
set -euo pipefail

cd "$(dirname "$0")/.."
BASE=$(pwd)
DATA=${1:?usage: run_test_set.sh DATASET [N_PER_CLASS|all] [THREADS]}
N=${2:-all}
THREADS=${3:-12}
[ -e "$DATA" ] || { echo "dataset not found: $DATA"; exit 1; }
PY=${CAS_PYTHON:-python3}
MODEL_DIR=${MODEL_DIR:-$BASE/model}
NAME=$(basename "${DATA%/}" .fasta)_$(basename "$MODEL_DIR")
OUT=$BASE/evaluation/runs/$(date +%Y%m%d_%H%M%S)_${NAME}_n${N}
mkdir -p "$OUT"
if [ -n "${REUSE_WORK:-}" ]; then
    [ -d "$REUSE_WORK/work" ] || { echo "REUSE_WORK has no work/ folder: $REUSE_WORK"; exit 1; }
    [ -d "$REUSE_WORK/work/supplementary_files" ] || { echo "no supplementary_files in $REUSE_WORK/work"; exit 1; }
    mkdir -p "$OUT/work"
    cp -al "$REUSE_WORK/work/supplementary_files" "$OUT/work/"   # only per-protein tool outputs, never old tables
    echo "reusing supplementary files from $REUSE_WORK/work"
fi

echo "dataset : $DATA"
echo "python  : $PY"
echo "model   : $MODEL_DIR"
echo "output  : $OUT"

"$PY" "$BASE/evaluation/evaluate.py" subset --data "$DATA" --n "$N" --out "$OUT/subset.fasta"

echo "running pipeline ($(grep -c '>' "$OUT/subset.fasta") sequences, CPU budget $THREADS) — started $(date)"
start=$(date +%s)
"$PY" "$BASE/app/predict_from_fasta.py" "$OUT/subset.fasta" \
    --output "$OUT/results.tsv" \
    --dump_features "$OUT/features.tsv" \
    --model_dir "$MODEL_DIR" --base_dir "$BASE" --hmm_dir "$BASE/hmm_databases" \
    --work_dir "$OUT/work" --threads "$THREADS" --log INFO > "$OUT/pipeline.log" 2>&1 \
    || { echo "pipeline FAILED — see $OUT/pipeline.log"; tail -20 "$OUT/pipeline.log"; exit 1; }
echo "pipeline finished in $(( ($(date +%s) - start) / 60 )) min"
[ "${KEEP_WORK:-0}" = 1 ] || rm -rf "$OUT/work"   # KEEP_WORK=1: keep PSSM/flDPnn/SpineX files for reuse

"$PY" "$BASE/evaluation/evaluate.py" score --data "$DATA" --results "$OUT/results.tsv" \
    --features "$OUT/features.tsv" --fasta "$OUT/subset.fasta" --model_dir "$MODEL_DIR" \
    ${FOLDS_CSV:+--folds "$FOLDS_CSV"} | tee "$OUT/metrics.txt"
