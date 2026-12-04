#!/bin/zsh
# Track D on Runpod, the sixth queue: the three sets the five larger open-weight rows lack, so each has all five
# sets and an overall score (Robert, 2026-12-03: "i thought we completly ran the smaller models?", "how much would
# it be to complete", "run those", the five of the estimate).
#
# Each model has d1-test and hard-pilots in full. This queue runs d1-real, d1-real-hard and d1-test-hard in full,
# single mode, vague prompts, k = 1, on the same pin (ad6bf5e3), endpoints and settings as the earlier rows.
# Qwen3.6's three cost5 runs and Gemma 4 31B's d1-real cost5 run had their finished episodes copied into the
# full-set run ids, so the harness's resume skips them and runs only the rest (Qwen 40 + 75 + 75, Gemma 40 of
# d1-real). The cost5 runs stay as they were. No smoke or image check: every model passed its own before.
#
# Estimates (mid, high), scaled from each model's d1-test or d1-real spend by Qwen3.6's per-episode ratios
# (a d1-test-hard episode 5.6 x a d1-test one, a d1-real-hard one 1.6 x a d1-real one); cheapest model first:
#                              d1-real    d1-real-hard   d1-test-hard
#   1. Mistral Small 4         $2 ($4)    $3 ($6)        $7 ($12)
#   2. gpt-oss-120b            $2 ($3)    $3 ($5)        $6 ($10)
#   3. Qwen3.6-35B-A3B         $1 ($2)    $2 ($4)        $6 ($10)
#   4. Nemotron 3.5 Super VL   $4 ($7)    $6 ($11)       $15 ($26)
#   5. Gemma 4 31B             $2 ($4)    $7 ($12)       $16 ($28)
# About $82 mid; the hard-set figures rest on Qwen3.6's 25-task subsets alone.
#
# Budget guard as the earlier queues: before each warm and run the balance is read; it starts only if the spend
# since this queue began plus its mid estimate stays under BUDGET - RESERVE and the balance covers its high estimate.
#
# Launch:  nohup caffeinate -i zsh benchmarks/runpod/queue-trackd-v8.sh > results/e3-runpod/queue-trackd-v8.out 2>&1 &
# Log: results/e3-runpod/queue-trackd-v8.log; each run's own output in results/e3-runpod/<run id>.log
REPO="/Volumes/RobertsExternalSSD/repos/CAD Testing"
PY="$REPO/.venv/bin/python"
CAMP="$REPO/benchmarks/runpod/runpod_campaign.py"
LMS="$REPO/benchmarks/lmstudio/lms_campaign.py"      # clear-errors (takes a run folder path)
WT="$REPO/.claude/worktrees/runpod-trackd"
OUT="$REPO/results/e3-runpod"
LOG="$OUT/queue-trackd-v8.log"
BUDGET=${BUDGET:-100}      # balance $162.46 at setup (Dec 3), shared with training; estimate ~$82 mid + warm-ups
RESERVE=${RESERVE:-3}
MODELS=(mistral-small-4 gpt-oss-120b qwen3.6-35b-a3b nemotron-3.5-super-vl gemma-4-31b)
mkdir -p "$OUT"
cd "$REPO" || exit 1
export PATH="$HOME/.local/bin:$PATH"
export RUNPOD_API_KEY="$(jq -r '.mcpServers.runpod.headers.Authorization | sub("^Bearer ";"")' ~/.claude.json)"
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; }
balance() { runpodctl user 2>/dev/null | jq -r '.clientBalance'; }
park() { "$PY" "$CAMP" workers "$1" 0 >> "$LOG" 2>&1; log "parked $1"; }
park_all() { for n in $MODELS; do park $n; done; }
trap 'log "queue exiting (pid $$)"; park_all' EXIT
trap 'exit 130' INT TERM

START=$(balance)
[[ -z "$START" || "$START" == null ]] && { log "cannot read the balance; stopping"; exit 1; }
log "queue started (pid $$), balance \$$START, budget \$$BUDGET (reserve \$$RESERVE), code $(git -C "$WT" rev-parse --short HEAD 2>/dev/null)"

fits() {  # mid high: may a run with these estimates start?
  local now=$(balance)
  "$PY" - "$START" "$now" "$1" "$2" "$BUDGET" "$RESERVE" <<'PYEOF'
import sys
start, now, mid, high, budget, reserve = map(float, sys.argv[1:])
spent = start - now
ok = spent + mid <= budget - reserve and now >= high
print(f"spent ${spent:.2f} of ${budget:.0f}, balance ${now:.2f}, run est ${mid:.0f} (high ${high:.0f}): {'go' if ok else 'SKIP'}")
sys.exit(0 if ok else 1)
PYEOF
}
errors_in() {  # how many of the run's episodes ended in error (infrastructure: resets, 5xx; not the 570 s cut)
  "$PY" - "$OUT/$1/episodes" <<'PYEOF'
import glob, json, sys
n = 0
for f in glob.glob(sys.argv[1] + "/*.jsonl"):
    end = [r for r in (json.loads(l) for l in open(f) if l.strip()) if r.get("type") == "end"]
    n += bool(end) and end[-1].get("termination") == "error"
print(n)
PYEOF
}
run() {  # mid high name run_id taskset [extra e3 args...]: guard, run, one error pass, report
  local mid=$1 high=$2 name=$3 run_id=$4 taskset=$5
  shift 5
  if ! fits "$mid" "$high" >> "$LOG" 2>&1; then log "SKIP $run_id (budget)"; return 2; fi
  log "start $run_id ($name, $taskset)"
  "$PY" "$CAMP" e3 "$name" --taskset "$taskset" --samples 1 --run-id "$run_id" "$@" >> "$LOG" 2>&1
  log "end $run_id: exit $?"
  local errs=$(errors_in "$run_id")
  if (( errs > 0 )); then
    log "$run_id: $errs episode(s) ended in error; setting them aside and resuming once"
    "$PY" "$LMS" clear-errors "$OUT/$run_id" --apply >> "$LOG" 2>&1
    "$PY" "$CAMP" e3 "$name" --taskset "$taskset" --samples 1 --run-id "$run_id" "$@" >> "$LOG" 2>&1
    log "end $run_id (error pass): exit $?"
  fi
  PYTHONPATH="$WT/src" "$PY" -m roaddraft.eval report "$OUT/$run_id" >> "$LOG" 2>&1
  log "$run_id report written (not published)"
}
purge_queued() {  # a warm job that never met a worker stays queued on the parked endpoint: clear it
  local id=$("$PY" -c "import json,sys;print(json.load(open(sys.argv[1]))['models'][sys.argv[2]]['endpoint'])" "$REPO/benchmarks/runpod/models.json" "$1")
  curl -s -m 30 -X POST -H "Authorization: Bearer $RUNPOD_API_KEY" "https://api.runpod.ai/v2/$id/purge-queue" >> "$LOG" 2>&1
  echo >> "$LOG"
}
warm() {  # name [seconds]: the worker started on the queue route first: a cold start on the streamed route meets the 570 s cut
  if ! fits 1 2 >> "$LOG" 2>&1; then log "SKIP warm $1 (budget)"; return 2; fi
  "$PY" "$CAMP" warm "$1" --wait "${2:-1500}" >> "$LOG" 2>&1 || { log "warm $1 failed"; purge_queued "$1"; return 1; }
  log "warm $1 done"
}
one() {  # name set mid high
  run $3 $4 $1 e3-$2-$1-single-vague-v3 $2 --level vague
}
complete() {  # name, then mid high for d1-real, d1-real-hard, d1-test-hard: warm, the three sets, park
  local name=$1
  if warm $name; then
    one $name d1-real $2 $3
    one $name d1-real-hard $4 $5
    one $name d1-test-hard $6 $7
  fi
  park $name
}

complete mistral-small-4       2 4   3 6    7 12
complete gpt-oss-120b          2 3   3 5    6 10
complete qwen3.6-35b-a3b       1 2   2 4    6 10
complete nemotron-3.5-super-vl 4 7   6 11   15 26
complete gemma-4-31b           2 4   7 12   16 28

log "queue done: spent \$$("$PY" -c "print(f'{$START - $(balance):.2f}')") of \$$BUDGET"
