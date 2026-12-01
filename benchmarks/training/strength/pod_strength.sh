#!/bin/bash
# FIX_PLAN.md Stage 2 (2026-11-30): four part-strength merges of adapters already trained, for the PC. No training.
#
#   t1-half                   T1's adapter at strength 0.5
#   t1-quarter                T1's adapter at strength 0.25
#   t1real-s48-half           T1-real's step-48 adapter at strength 0.5
#   t1-half-t1real-s48-half   both, each at 0.5, in one file
#
# On an A40 pod, in /workspace, with the kit unpacked (benchmarks/training/STRENGTH.md):
#   LLAMA_CUDA=OFF bash benchmarks/training/t1/pod_setup.sh      # llama.cpp on the CPU: it only converts and checks
#   nohup bash benchmarks/training/strength/pod_strength.sh > runs/strength.log 2>&1 &
# Each file is held, as T1-real's was, to the adapter-applied model (argmax agreement on a probe), its served
# prompt to the trainer's render (--conversation), and training_finish_check.py; the render check runs on the
# first file (the template is the same in all four). Ends with runs/strength-back.tar and "STRENGTH OK".
set -euo pipefail
cd /workspace
export HF_HUB_ENABLE_HF_TRANSFER=0
pip uninstall -y torchaudio torchao || true     # the image's torchao breaks a bare `import peft` (T1.md)
CONV=(results/training/d1-train-real-vague.jsonl D1-000000-011b21b42b18.vague)
T1=adapters/t1
R48=adapters/t1real-s48
mkdir -p runs/strength

merge() {  # NAME, then ADAPTER STRENGTH pairs
  local name=$1; shift
  local args=()
  while (( $# )); do args+=(--adapter "$1" --scale "$2"); shift 2; done
  echo "=== $name: ${args[*]}"
  python scripts/training_merge_quantize.py "${args[@]}" --out "runs/strength/$name" \
      --llama-cpp /workspace/llama.cpp --conversation "${CONV[@]}" 2>&1 | tee "runs/strength/$name.log"
  python scripts/training_finish_check.py "runs/strength/$name/check.json" | tee -a "runs/strength/$name.log"
}

merge t1-half "$T1" 0.5
merge t1-quarter "$T1" 0.25
merge t1real-s48-half "$R48" 0.5
merge t1-half-t1real-s48-half "$T1" 0.5 "$R48" 0.5

# the render check, once: the served template against the trainer's render, on one conversation of each file
PORT=8099
llama.cpp/build/bin/llama-server -m runs/strength/t1-half/model-Q4_K_M.gguf -c 4096 --jinja --port "$PORT" \
    > runs/strength/server.log 2>&1 &
SERVER=$!
up() { python -c "import sys, urllib.request
try:
    sys.exit(0 if b'ok' in urllib.request.urlopen('http://127.0.0.1:$PORT/health', timeout=2).read() else 1)
except Exception:
    sys.exit(1)"; }
for _ in $(seq 1 300); do up && break; kill -0 "$SERVER" 2>/dev/null || break; sleep 2; done
up || { echo "STOP: llama-server did not load t1-half within 10 minutes (runs/strength/server.log)"
        kill "$SERVER" 2>/dev/null || true; exit 1; }
RENDER=0
python scripts/training_render_check.py results/training --server "http://127.0.0.1:$PORT" \
    --serve-template nothink --thinking off --per-file 1 \
    --tokenizer tokenizer/tokenizer.json --template tokenizer/chat_template.jinja \
    --out runs/strength/render-check > runs/strength/render.log 2>&1 || RENDER=$?
kill "$SERVER" 2>/dev/null || true
tail -5 runs/strength/render.log
[ "$RENDER" -eq 0 ] || { echo "STOP: the render check ended $RENDER (runs/strength/render.log)"; exit 1; }
python scripts/training_finish_check.py runs/strength/t1-half/check.json \
    --render runs/strength/render-check/render-check.json | tee runs/strength/finish-check.log

sha256sum runs/strength/*/model-Q4_K_M.gguf | tee runs/strength/sha256.txt
tar cf runs/strength-back.tar runs/strength/*/model-Q4_K_M.gguf runs/strength/*/check.json runs/strength/*.log \
    runs/strength/sha256.txt runs/strength/render-check
ls -la runs/strength-back.tar
echo "STRENGTH OK: runpodctl send runs/strength-back.tar"
