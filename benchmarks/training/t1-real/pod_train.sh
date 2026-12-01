#!/usr/bin/env bash
# T1-real training on the pod: the real-sheet set only (d1-train-real), T1's settings otherwise.
# Run from /workspace after benchmarks/training/t1/pod_setup.sh printed SETUP OK.
#   bash benchmarks/training/t1-real/pod_train.sh --smoke    50 conversations, the 5 longest first (foreground, ~20 min)
#   bash benchmarks/training/t1-real/pod_train.sh            start the run in the background
#   bash benchmarks/training/t1-real/pod_train.sh --resume   continue from the newest whole checkpoint
#   tail -f runs/t1-real.log                                 watch (one JSON row a step)
# T1R_EPOCHS (default 1) sets the passes over the set; T1R_CAP overrides the time cap.
set -euo pipefail
cd /workspace
export HF_HUB_ENABLE_HF_TRANSFER=0

OUT=runs/t1-real
EPOCHS=${T1R_EPOCHS:-1}
CAP=${T1R_CAP:-$((EPOCHS * 4 + 1))h}   # ~3 h an epoch at T1's speed; the last checkpoint is the model
SETS=(--data results/training --sets 'd1-train-real-*')
ARGS=("${SETS[@]}" --out "$OUT"
      --val-fraction 0.05 --val-max 24 --eval-steps 16 --save-steps 16
      --grad-accum 8 --epochs "$EPOCHS" --lr 1e-4 --workers 16)

# The numbers the Mac counted on 2026-11-27 for this selection (the dataset of 2026-11-27, 172 tasks,
# 9 held for validation by task id).
WANT_KEPT='"kept": 602'
WANT_TOKENS='"tokens": 28877234'
WANT_SMOKE='"tokens": 2642855'

mkdir -p runs
if [ "${1:-}" = "--smoke" ]; then
    python scripts/training_lora.py "${SETS[@]}" --out runs/t1-real-smoke --smoke --prepare-only 2>&1 | tee runs/t1-real-smoke-prepare.log
    grep -q "$WANT_SMOKE" runs/t1-real-smoke-prepare.log || {
        echo "STOP: the smoke's selection is not the one counted on the Mac ($WANT_SMOKE)"; exit 1; }
    python scripts/training_lora.py "${SETS[@]}" --out runs/t1-real-smoke --smoke --grad-accum 4 --lr 1e-4 --workers 16 2>&1 | tee runs/t1-real-smoke.log
    echo "SMOKE DONE: read the loss and the peak memory in runs/t1-real-smoke.log before starting the run"
    exit 0
fi

RESUME=()
if [ "${1:-}" = "--resume" ]; then
    LAST=$(ls -d "$OUT"/checkpoint-*/ 2>/dev/null | while read -r d; do
        [ -f "$d/trainer_state.pt" ] && echo "$d"; done | sort -t- -k2 -n | tail -1)
    [ -n "$LAST" ] || { echo "no whole checkpoint in $OUT"; exit 1; }
    RESUME=(--resume "${LAST%/}")
    echo "resuming from ${LAST%/}"
else
    python scripts/training_lora.py "${ARGS[@]}" --prepare-only 2>&1 | tee runs/t1-real-prepare.log
    grep -q "$WANT_KEPT" runs/t1-real-prepare.log && grep -q "$WANT_TOKENS" runs/t1-real-prepare.log || {
        echo "STOP: the selection is not the one counted on the Mac ($WANT_KEPT, $WANT_TOKENS)"; exit 1; }
fi

nohup timeout -s TERM "$CAP" python scripts/training_lora.py "${ARGS[@]}" "${RESUME[@]}" >> runs/t1-real.log 2>&1 &
echo $! > runs/t1-real.pid
echo "T1-real started, pid $(cat runs/t1-real.pid), $EPOCHS epoch(s), cap $CAP. Log: runs/t1-real.log, rows: $OUT/metrics.jsonl"
