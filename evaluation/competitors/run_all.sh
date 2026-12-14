#!/bin/bash
# CasPro-ESM2 and CRISPRCasStack on D1 and D2 (see README.md). Safe to start again: finished PSSMs and embeddings are kept.
#   bash run_all.sh test   quick check of the environments and of the CRISPRCasStack PSI-BLAST settings
#   bash run_all.sh        everything
set -euo pipefail
cd "$(dirname "$0")"
ENVS=$HOME/miniconda3/envs; T=${THREADS:-12}
if [ "${1:-}" = test ]; then
    "$ENVS/caspro/bin/python" test_envs.py caspro
    "$ENVS/crisprcasstack/bin/python" test_envs.py css
    "$ENVS/helicas/bin/python" step1_pssm.py --only css --threads 4 --limit 2
    echo "TEST OK"; exit
fi
"$ENVS/helicas/bin/python" step1_pssm.py --threads "$T"
"$ENVS/caspro/bin/python" step2_caspro.py
"$ENVS/crisprcasstack/bin/python" step3_crisprcasstack.py
tar czf results.tgz results pssm
echo "ALL DONE"
