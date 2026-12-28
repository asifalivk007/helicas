#!/bin/bash
# Run the HELI-Cas worker under its own account ("helicas") in a systemd sandbox.
#
#   sudo bash isolate_worker.sh check      read-only: what is there, what would change
#   sudo bash isolate_worker.sh setup      account, settings file, read permissions
#   sudo bash isolate_worker.sh test       same prediction under both accounts, compared
#   sudo bash isolate_worker.sh switch     live worker -> helicas (only after a passed test)
#   sudo bash isolate_worker.sh rollback   live worker -> back to the original account
#
# Until "switch" the live worker is not touched. The sandbox is one systemd drop-in, so
# rollback is deleting that file. Inside it /home is empty except for the pipeline folders
# and the Python environment, which are read-only; only /var/lib/helicas-worker is writable.
set -euo pipefail

SVC=helicas-worker
ACCOUNT=helicas
HERE=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
BASE=$(cd "$HERE/../.." && pwd)
OLD_ENV=$HERE/worker.env
NEW_ENV=/etc/helicas-worker/worker.env
STATE=/var/lib/helicas-worker
DROPIN=/etc/systemd/system/$SVC.service.d/50-isolation.conf
PASSED=$STATE/.test-passed
NEEDED=(app containers hmm_databases spineXpublic fldpnn_work model blastdb)

die() { echo "ERROR: $*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || die "run with sudo"
[ -f "$OLD_ENV" ] || die "$OLD_ENV not found; run this from bridge/worker on the compute server"
OWNER=$(stat -c %U "$HERE/helicas_worker.py")

setting() { sed -n "s/^[[:space:]]*$1=//p" "$OLD_ENV" | tail -1 | tr -d "\r\"'"; }
CAS_PYTHON=$(setting CAS_PYTHON)
[ -x "$CAS_PYTHON" ] || die "CAS_PYTHON in worker.env is not an executable: '$CAS_PYTHON'"
PYENV=$(dirname "$(dirname "$CAS_PYTHON")")
OLD_WORK=$(setting WORK_DIR); OLD_WORK=${OLD_WORK:-$BASE/work/bridge}

# Folders the pipeline reads, including symlink targets that lie outside them.
folders() {
    local d
    for d in "${NEEDED[@]}"; do [ -d "$BASE/$d" ] || die "missing folder $BASE/$d"; echo "$BASE/$d"; done
    if [ -d "$BASE/pylibs" ]; then echo "$BASE/pylibs"; fi
    echo "$PYENV"
    d=$(setting BLASTDB_DIR); if [ -n "$d" ]; then echo "$d"; fi
    d=$(setting BLAST_DB);    if [ -n "$d" ]; then dirname "$d"; fi
}
outside_links() {
    local d t
    while read -r d; do
        find "$d" "$d/" -type l -print0 | xargs -0 -r readlink -f -- || true
    done < <(folders) | sort -u | while read -r t; do
        case "$t" in "$BASE"/*|"$PYENV"/*|/usr/*|/bin/*|/lib*|/etc/*|/dev/*|/proc/*) continue;; esac
        if [ -e "$t" ]; then echo "$t"; fi
    done
}
unreadable() {   # not readable by other accounts
    folders | while read -r d; do
        find "$d/" \( -type f ! -perm -o=r \) -o \( -type d ! -perm -o=rx \)
    done
    [ -n "$(find "$HERE/helicas_worker.py" -perm -o=r)" ] || echo "$HERE/helicas_worker.py"
}

sandbox() {
    cat <<EOF
User=$ACCOUNT
Group=$ACCOUNT
EnvironmentFile=
EnvironmentFile=$NEW_ENV
StateDirectory=helicas-worker
StateDirectoryMode=0750
NoNewPrivileges=yes
ProtectSystem=strict
PrivateTmp=yes
ProtectHome=tmpfs
BindReadOnlyPaths=$HERE/helicas_worker.py
EOF
    { folders; outside_links; } | sort -u | sed 's/^/BindReadOnlyPaths=/'
}

check() {
    echo "Pipeline folder : $BASE (owner $OWNER)"
    echo "Python          : $CAS_PYTHON"
    echo "Service runs as : $(systemctl show -p User --value $SVC) ($(systemctl is-active $SVC || true))"
    echo "OS / systemd    : $(. /etc/os-release; echo "$PRETTY_NAME") / $(systemctl --version | head -1)"
    echo "Container tool  : $(apptainer --version 2>/dev/null || singularity --version 2>/dev/null || echo 'NOT FOUND')"
    local suid; suid=$(find /usr/libexec/apptainer /usr/lib/apptainer /usr/libexec/singularity -name '*starter-suid' -perm -4000 2>/dev/null || true)
    echo "Setuid starter  : ${suid:-none (good: the sandbox does not allow setuid programs)}"
    echo "Free in /var/lib: $(df -h --output=avail /var/lib | tail -1 | tr -d ' ') (needs 20G)"
    echo "Links that point outside the pipeline folders (will be made visible read-only):"
    outside_links | sed 's/^/    /'
    local n; n=$(unreadable | wc -l)
    echo "Files or folders the new account could not read: $n"
    unreadable | head -5 | sed 's/^/    /' || true
    [ "$n" = 0 ] || echo "  setup adds read permission to these; $(dirname "$NEW_ENV") keeps a list."
}

setup() {
    id "$ACCOUNT" >/dev/null 2>&1 || useradd --system --user-group --home-dir "$STATE" \
        --no-create-home --shell /usr/sbin/nologin "$ACCOUNT"
    install -d -o "$ACCOUNT" -g "$ACCOUNT" -m 0750 "$STATE"
    install -d -o root -g "$ACCOUNT" -m 0750 "$(dirname "$NEW_ENV")"
    # Same settings and token; only the scratch folder moves to the new account.
    ( umask 077
      { grep -vE '^[[:space:]]*(WORK_DIR|CAS_BASE)=' "$OLD_ENV"
        printf '\nCAS_BASE=%s\nWORK_DIR=%s/work\n' "$BASE" "$STATE"; } > "$NEW_ENV.tmp" )
    chown root:"$ACCOUNT" "$NEW_ENV.tmp"; chmod 640 "$NEW_ENV.tmp"; mv "$NEW_ENV.tmp" "$NEW_ENV"
    local list; list=$(dirname "$NEW_ENV")/chmod.list
    unreadable > "$list.new"; cat "$list.new" >> "$list"
    tr '\n' '\0' < "$list.new" | xargs -0 -r chmod o+rX --
    echo "Read permission added to $(wc -l < "$list.new") files or folders."; rm -f "$list.new"
    rm -f "$PASSED"
    echo "Setup done. The live worker is unchanged. Next: sudo bash $0 test"
}

run_test() {
    local fasta=${1:-$BASE/examples/example_1.fasta} unit=$SVC-test.service t rc=0
    id "$ACCOUNT" >/dev/null 2>&1 && [ -f "$NEW_ENV" ] || die "run setup first"
    [ -f "$fasta" ] || die "$fasta not found"
    rm -f "$PASSED"; rm -rf "$STATE/test"
    install -d -o "$ACCOUNT" -g "$ACCOUNT" "$STATE/test"; install -m 644 "$fasta" "$STATE/test/in.fasta"
    t=$(sudo -u "$OWNER" mktemp -d); install -m 644 "$fasta" "$t/in.fasta"
    # Folders the sandbox must hide from the pipeline.
    local ownerhome; ownerhome=$(getent passwd "$OWNER" | cut -d: -f6)
    cat > "$STATE/test/run.sh" <<EOF
set -u
bad=0
no() { echo "  [FAIL] \$1"; bad=1; }
echo "Account: \$(id -un)"
[ "\$(id -un)" = $ACCOUNT ] || no "wrong account"
for p in "$ownerhome/.bashrc" "$ownerhome/.ssh" "$OLD_ENV"; do
    [ -r "\$p" ] && no "can still read \$p"; done
for d in "$BASE/model" "$BASE/app" /etc /usr; do
    [ -w "\$d" ] && no "can write to \$d"; done
[ \$bad = 0 ] && echo "  [OK] your home folder is hidden, the pipeline is read-only"
/usr/bin/python3 $HERE/helicas_worker.py --env-file $NEW_ENV --ping || bad=1
/usr/bin/python3 $HERE/helicas_worker.py --env-file $NEW_ENV --selftest || bad=1
echo "Prediction under $ACCOUNT ..."
$(predict "$STATE/test") > $STATE/test/log 2>&1 || { bad=1; echo "  [FAIL] prediction"; tail -25 $STATE/test/log; }
exit \$bad
EOF
    chmod 644 "$STATE/test/run.sh"
    { echo "[Service]"; echo "Type=oneshot"; sandbox; echo "Nice=10"; echo "TimeoutStartSec=2h"
      echo "WorkingDirectory=$BASE"; echo "ExecStart=/bin/bash $STATE/test/run.sh"; } > "/run/systemd/system/$unit"
    systemctl daemon-reload
    echo "Running $(basename "$fasta") under $OWNER and under $ACCOUNT at the same time."
    echo "About 3 minutes for examples/example_1.fasta; the live worker keeps running."
    local since; since=$(date '+%Y-%m-%d %H:%M:%S')
    sudo -u "$OWNER" bash -c "cd '$BASE' && $(predict "$t")" > "$t/log" 2>&1 & local pid=$!
    systemctl start "$unit" || rc=1
    wait $pid || { rc=1; echo "Prediction under $OWNER failed:"; tail -25 "$t/log"; }
    journalctl -u "$unit" --since "$since" -o cat --no-pager | grep -v '^$' || true
    rm -f "/run/systemd/system/$unit"; systemctl daemon-reload; systemctl reset-failed "$unit" 2>/dev/null || true
    if [ $rc = 0 ]; then
        "$CAS_PYTHON" - "$t" "$STATE/test" <<'PY' || rc=1
import sys, numpy as np, pandas as pd
a, b = (pd.read_csv(f"{d}/features.tsv", sep="\t", index_col=0) for d in sys.argv[1:3])
assert list(a.index) == list(b.index) and list(a.columns) == list(b.columns), "different features or order"
x, y = a.to_numpy(float), b.to_numpy(float)
off = ~np.isclose(x, y, rtol=1e-6, atol=1e-9, equal_nan=True)
print(f"\nFeatures compared: {a.shape[1]} x {a.shape[0]} sequence(s); different: {int(off.any(axis=0).sum())}")
r, s = (pd.read_csv(f"{d}/results.tsv", sep="\t") for d in sys.argv[1:3])
cols = [c for c in ("sequence_id", "label", "prediction", "probability", "fold_votes") if c in s]
print(s[cols].to_string(index=False))
same = np.allclose(r["probability"], s["probability"], atol=1e-6) and (r["fold_votes"] == s["fold_votes"]).all()
print("Predictions identical:", bool(same))
sys.exit(0 if same and not off.any() else 1)
PY
    fi
    rm -rf "$t"
    [ $rc = 0 ] || die "TEST FAILED. The live worker is unchanged. Details: $STATE/test/log"
    touch "$PASSED"; echo "TEST PASSED. Next: sudo bash $0 switch"
}
predict() {      # command line of one prediction with a feature dump into folder $1
    echo "'$CAS_PYTHON' -u '$BASE/app/predict_from_fasta.py' '$1/in.fasta' --output '$1/results.tsv'" \
         "--dump_features '$1/features.tsv' --model_dir '$BASE/model' --base_dir '$BASE'" \
         "--hmm_dir '$BASE/hmm_databases' --work_dir '$1/tmp' --threads 8 --log INFO"
}

move_outbox() {  # finished results not delivered yet; $1 from, $2 to, $3 new owner
    compgen -G "$1/_outbox/*.json" >/dev/null || return 0
    install -d -o "$3" -g "$(id -gn "$3")" "$2" "$2/_outbox"
    cp "$1"/_outbox/*.json "$2/_outbox/"; chown "$3:" "$2"/_outbox/*.json
    mkdir -p "$1/_outbox/moved"; mv "$1"/_outbox/*.json "$1/_outbox/moved/"
    echo "Undelivered results moved to $2/_outbox"
}
running_ok() {
    sleep 15
    systemctl is-active --quiet $SVC && [ "$(systemctl show -p NRestarts --value $SVC)" = 0 ]
}

switch() {
    [ -f "$PASSED" ] || die "no passed test; run: sudo bash $0 test"
    systemctl stop $SVC        # running jobs go back to the queue
    move_outbox "$OLD_WORK" "$STATE/work" "$ACCOUNT"
    install -d "$(dirname "$DROPIN")"
    { echo "# Written by isolate_worker.sh. Remove with: sudo bash $0 rollback"
      echo "[Service]"; sandbox
      echo "ExecStart="; echo "ExecStart=/usr/bin/python3 $HERE/helicas_worker.py --env-file $NEW_ENV"; } > "$DROPIN"
    systemctl daemon-reload; systemctl reset-failed $SVC 2>/dev/null || true
    systemctl start $SVC || true
    if ! running_ok; then
        journalctl -u $SVC -n 20 --no-pager -o cat
        echo "The worker did not stay up; going back."; rollback; exit 1
    fi
    echo "Live worker now runs as: $(systemctl show -p User --value $SVC)"
    journalctl -u $SVC -n 5 --no-pager -o cat
}

rollback() {
    systemctl stop $SVC || true
    rm -f "$DROPIN"; rmdir "$(dirname "$DROPIN")" 2>/dev/null || true
    move_outbox "$STATE/work" "$OLD_WORK" "$OWNER"
    systemctl daemon-reload; systemctl reset-failed $SVC 2>/dev/null || true
    systemctl start $SVC
    echo "Live worker runs as: $(systemctl show -p User --value $SVC) ($(systemctl is-active $SVC))"
}

case "${1:-}" in
    check) check;; setup) setup;; test) run_test "${2:-}";; switch) switch;; rollback) rollback;;
    *) sed -n '2,13p' "$0"; exit 1;;
esac
