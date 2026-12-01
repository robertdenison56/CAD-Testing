# The strength sweep: run sheet

`FIX_PLAN.md` Stage 2, on Robert's go of 2026-11-30 ("start on 1-3"). No training: the adapters already on disk,
merged at part strength, to see how much of the trained files' harm is the strength of the fit.

## 1. What was made

| file (LM Studio key) | what it is |
|---|---|
| `qwen3.5-9b-t1-half` | T1's adapter at strength 0.5 |
| `qwen3.5-9b-t1-quarter` | T1's adapter at strength 0.25 |
| `qwen3.5-9b-t1real-s48-half` | T1-real's step-48 adapter at strength 0.5 |
| `qwen3.5-9b-t1-half-s48-half` | both, each at 0.5, in one file |

Strength `s` multiplies every LoRA B matrix, so the adapter's change to each weight is `s` times what it was, in
the forward pass and in the merge alike (`scripts/training_merge_quantize.py --adapter A --scale S`, given again
for a second adapter; merged in turn, `W + s1 dW1 + s2 dW2`). On the tiny Qwen3.5-shaped model,
`tests/test_training_merge_scale.py` holds it: strength 0 leaves every weight bit for bit the base's, strength 0.5
moves every weight half as far as strength 1, and two adapters add.

## 2. The session

Pod `an4ijinjp0pzma`: A40 48 GB, secure, CA-MTL-1, $0.59/h, 150 GB container disk, no volume, image
`runpod/pytorch:2.8.0-py3.11-cuda12.8.1-cudnn-devel-ubuntu22.04`. 02:12 to about 03:13 UTC, 2026-12-01 (the
evening of Nov 30 in California); deleted once the four hashes matched at home. Balance $163.07 before, $162.50
after: **$0.57**.

The kit (`runs/strength/strength-kit.tgz`, 604 MB, sha256 `cc76bfc8…`, gitignored): the `scripts/training_*.py`,
the two adapters (T1 `4df6c1a7…`, as `T1.md` §8 records it; T1-real step 48 `23a29eb9…`), the 9B's tokenizer, the
`d1-train-real` conversations with `tools.json` and `tokens.json`, `benchmarks/training/t1/pod_setup.sh` and
`benchmarks/training/strength/pod_strength.sh`. Set up with `LLAMA_CUDA=OFF`: llama.cpp only converts, quantizes and
loads each file once for a check, so it was built for the CPU, in minutes, not the CUDA build that took most of the
re-merge's 80 minutes. The longest step was the `causal-conv1d` wheel.

## 3. The checks, every file

| | all four |
|---|---|
| merge against the adapter-applied model, 256-token probe | argmax agreement 1.0 |
| the served prompt of `D1-000000-011b21b42b18.vague` against the trainer's render | equal |
| `training_finish_check.py` | OK |
| render check (once, on `t1-half`: the template is the same in all four) | OK |
| GGUF | 5,629,108,640 bytes each, the same as T1's file |

The logits move from the base by up to 16.9 (T1 at 0.5) and 14.2 (T1 at 0.25) on the probe, against 15.4 for T1 at
full strength (`T1.md` §8): the probe's top logit moves about as far at any strength, which says the adapter is in,
not how strong it is. The PC read says that.

| file | sha256 (on the pod and at home) |
|---|---|
| `qwen3.5-9b-t1-half.gguf` | `9a27d2f8585c0060…` |
| `qwen3.5-9b-t1-quarter.gguf` | `30d669049048b882…` |
| `qwen3.5-9b-t1real-s48-half.gguf` | `9644a243cd8b2e7d…` |
| `qwen3.5-9b-t1-half-s48-half.gguf` | `de83c53ed9909a96…` |

At home: the files in `runs/strength/for-pc/`, named by their keys; the checks and logs in
`runs/strength/back/runs/strength/` (gitignored). Each has a `models.json` entry made by
`add_checkpoint.py NAME --lms-key NAME --base qwen3.5-9b-cap --check …`: the capped base's sampling (`max_tokens`
10000, `repeat_penalty` 1.0) and each adapter's strength under `checkpoint.adapters`.

## 4. The read on the PC (to come)

Robert copies the four files to the PC and imports each under its file name (`lms import qwen3.5-9b-t1-half.gguf`
and so on, so that `lms ls` lists the key the entry names). `results/e3-lms/chain-2026-11-30-stage2.sh` waits for
the Stage 1 chain to end and for all four keys to be listed, then runs each file once on `d1-dev` and
`d1-real-dev` (the ckpt kind, thinking off, `pin/training-1`). Read against the capped base's three runs:

    PYTHONPATH="$PWD/src" .venv/bin/python -m roaddraft.eval delta RUN BASE_R1 --base-also BASE_R2 --base-also BASE_R3

One run reads a gap beyond ±8.2 on `d1-dev` and nothing under about ±20 on `d1-real-dev` under the mix
(`FIX_PLAN.md`, Stage 1, "Read 2026-12-01"): the real sheets are read by Gate A's behaviour lines. A file whose
Gate A does not fail and that keeps a gain on `d1-dev` goes to three runs. To set two of the files against each
other, each with its one run, lend them the base's spread: `--noise-from BASE_R1 --noise-from BASE_R2 --noise-from
BASE_R3`. Then `FIX_PLAN.md` Stage 2's two outcomes: strength is a lever (Stage 4's gentle arm becomes the
control), or the harm and the gain fall together (the data carries it).
