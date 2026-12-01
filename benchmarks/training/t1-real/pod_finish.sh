#!/usr/bin/env bash
# T1-real on the pod, after training: merge, quantize to Q4_K_M, check, and pack what goes home.
# Run from /workspace once runs/t1-real.log has stopped growing (the run ended, or the cap stopped it).
# Uses runs/t1-real/adapter when the run finished; otherwise the newest whole checkpoint.
#
# The script stops, and packs nothing, when the file is not the trained model or is not served the text it
# was trained on: the merge ends nonzero on a prompt that is not the trainer's render, the render check ends
# nonzero on any issue with thinking off, and scripts/training_finish_check.py holds check.json and
# render-check.json to what they have to say (2026-11-28; before, each of these only printed).
# Every checkpoint's adapter goes home with the merged one (about 320 MB each), so an earlier step can be
# merged and read later; KEEP_CHECKPOINTS=none leaves them on the pod.
set -euo pipefail
cd /workspace
export HF_HUB_ENABLE_HF_TRANSFER=0
OUT=runs/t1-real
PORT=8099

if pgrep -f "training_lora.py" > /dev/null; then echo "the trainer is still running"; exit 1; fi

if [ -f "$OUT/adapter/adapter_model.safetensors" ]; then
    ADAPTER="$OUT/adapter"
else
    ADAPTER=$(ls -d "$OUT"/checkpoint-*/ 2>/dev/null | while read -r d; do
        [ -f "$d/trainer_state.pt" ] && echo "${d%/}"; done | sort -t- -k2 -n | tail -1)
    [ -n "$ADAPTER" ] || { echo "no adapter and no whole checkpoint in $OUT"; exit 1; }
    echo "the run did not finish: using $ADAPTER"
fi
echo "$ADAPTER" > "$OUT/merged-from.txt"

# Both are built for another torch and break `import peft` at the merge.
pip uninstall -y torchaudio torchao || true

python scripts/training_merge_quantize.py --adapter "$ADAPTER" --out "$OUT/gguf" \
    --llama-cpp /workspace/llama.cpp \
    --conversation results/training/d1-train-real-vague.jsonl D1-000000-011b21b42b18.vague 2>&1 | tee runs/t1-real-merge.log

# The merge's own record: the adapter loaded whole and moved the base, the merge answers as it did.
python scripts/training_finish_check.py "$OUT/gguf/check.json"

# The real file's embedded template against the training text: 0 issues with thinking off, or stop.
llama.cpp/build/bin/llama-server -m "$OUT/gguf/model-Q4_K_M.gguf" -c 4096 --jinja --port "$PORT" > runs/t1-real-server.log 2>&1 &
SERVER=$!
up() { python -c "import sys, urllib.request
try:
    sys.exit(0 if b'ok' in urllib.request.urlopen('http://127.0.0.1:$PORT/health', timeout=2).read() else 1)
except Exception:
    sys.exit(1)"; }
for _ in $(seq 1 150); do up && break; kill -0 "$SERVER" 2>/dev/null || break; sleep 2; done
up || { echo "STOP: llama-server did not load the file within 5 minutes (runs/t1-real-server.log)"
        kill "$SERVER" 2>/dev/null || true; exit 1; }
RENDER=0
python scripts/training_render_check.py results/training --server "http://127.0.0.1:$PORT" \
    --serve-template nothink --thinking off --per-file 1 \
    --tokenizer tokenizer/tokenizer.json --template tokenizer/chat_template.jinja \
    --out runs/t1-real-render-check > runs/t1-real-render.log 2>&1 || RENDER=$?
kill "$SERVER" 2>/dev/null || true
tail -5 runs/t1-real-render.log
[ "$RENDER" -eq 0 ] || { echo "STOP: the render check ended $RENDER (runs/t1-real-render.log)"; exit 1; }
python scripts/training_finish_check.py "$OUT/gguf/check.json" \
    --render runs/t1-real-render-check/render-check.json | tee runs/t1-real-finish-check.log

sha256sum "$OUT/gguf/model-Q4_K_M.gguf" | tee runs/t1-real-gguf.sha256

# What goes home: the file and its records, the adapter it was merged from, and the other checkpoints' adapters.
HOME_FILES=()
for f in "$OUT/gguf/model-Q4_K_M.gguf" "$OUT/gguf/check.json" "$ADAPTER" "$OUT/merged-from.txt" \
         "$OUT/metrics.jsonl" "$OUT/run.json" "$OUT/prepared.json" "$OUT/selection.json" \
         runs/t1-real.log runs/t1-real-prepare.log runs/t1-real-merge.log runs/t1-real-render.log \
         runs/t1-real-finish-check.log runs/t1-real-gguf.sha256 runs/t1-real-render-check; do
    if [ -e "$f" ]; then HOME_FILES+=("$f"); else echo "not there, not packed: $f"; fi
done
if [ "${KEEP_CHECKPOINTS:-all}" != "none" ]; then
    for d in "$OUT"/checkpoint-*/; do
        [ -f "${d}adapter_model.safetensors" ] || continue
        [ "${d%/}" = "$ADAPTER" ] && continue      # packed whole above
        HOME_FILES+=("${d}adapter_model.safetensors")
        [ -f "${d}adapter_config.json" ] && HOME_FILES+=("${d}adapter_config.json")
    done
fi
tar cf runs/t1-real-back.tar "${HOME_FILES[@]}"
ls -la runs/t1-real-back.tar
echo "FINISH OK: runpodctl send runs/t1-real-back.tar"
