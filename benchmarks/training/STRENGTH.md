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

## 4. The read on the PC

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

### Read 2026-12-05

LM Studio read the four files' quantization as None until Robert renamed each to `KEY-Q4_K_M.gguf` on Dec 3;
`results/e3-lms/chain-2026-12-02-stage2.sh` then ran them from 18:08 that day to 03:27 on Dec 4, each once on both
sets (50 and 24 episodes a file). One run each against the capped base's three. The full-strength rows are the
reads of Dec 1 (`FIX_PLAN.md`, Stage 1). The reads: `results/e3-lms/reads-2026-12-03-*.txt` (T1 at half and at a
quarter) and `reads-2026-12-05-*.txt` (the other two).

`d1-dev`, 50 tasks. "Stuck" is an episode with one failure three times running; "done at 0" is a submit at 0 that
claims the work done.

| file | gap to the base | 95% | tasks at 100 | tasks at 0 | calls that fail | stuck | done at 0 | Gate A |
|---|---:|---|---:|---:|---:|---:|---:|---|
| the capped base, three runs | 67.3 | | 8 | 2 | 4.5% | 2 of 150 | 1 of 150 | |
| T1, full | +11.9 | +3.8 to +20.1 | 27 | 6 | 17.5% | 8 of 50 | 4 of 50 | fails |
| T1 at half | +3.9 | -4.3 to +12.1 | 15 | 4 | 9.5% | 6 of 50 | 1 of 50 | fails (stuck) |
| T1 at a quarter | -7.4 | -15.5 to +0.6 | 9 | 9 | 7.7% | 1 of 50 | 0 of 50 | not settled |
| T1-real step 48, full | -11.3 | -19.6 to -3.1 | 17 | 15 | 8.8% | 7 of 50 | 14 of 50 | fails |
| T1-real step 48 at half | -8.7 | -16.9 to -0.6 | 15 | 11 | 7.9% | 7 of 50 | 6 of 50 | fails |
| T1 at half plus step 48 at half | -3.3 | -11.5 to +4.9 | 22 | 12 | 11.6% | 5 of 50 | 11 of 50 | fails |

`d1-real-dev`, 24 tasks (the base 59.4 taken alike, 64.2 under `d1-real`'s mix; no gap here clears the noise, so
the gate's lines are the read):

| file | gap, tasks alike | 95% | gap under the mix | stuck | done at 0 | Gate A |
|---|---:|---|---:|---:|---:|---|
| the capped base, three runs | 59.4 | | 64.2 | 1 of 72 | 0 of 72 | |
| T1, full | -7.0 | -17.4 to +3.5 | -9.8 | 2 of 24 | 7 of 24 | fails |
| T1 at half | +1.4 | -8.6 to +11.4 | +5.3 | 2 of 24 | 1 of 24 | not settled |
| T1 at a quarter | -3.0 | -12.9 to +6.9 | -5.1 | 1 of 24 | 0 of 24 | not settled |
| T1-real step 48, full | +4.0 | -6.5 to +14.5 | -6.2 | 4 of 24 | 4 of 24 | fails |
| T1-real step 48 at half | -5.5 | -15.6 to +4.6 | -11.9 | 3 of 24 | 2 of 24 | fails (stuck; two of the drawing's own entities deleted) |
| T1 at half plus step 48 at half | +1.9 | -8.6 to +12.3 | -5.2 | 3 of 24 | 2 of 24 | fails (stuck) |

What it says:

- **No file passes Gate A and keeps a gain.** Down T1's dial the gain and the harm fall together: full strength
  gains 11.9 and fails three lines, half keeps 3.9 (inside the noise) and still sticks in 6 episodes of 50, a
  quarter passes every harm line and keeps nothing. So no file goes to three runs.
- **Halving does not help the real adapter.** Step 48 at half still loses on `d1-dev` beyond the noise and sticks as
  often as at full strength; only its "done at 0" count falls (14 to 6).
- **The two adapters do not add.** Both at half in one file sits between them on `d1-dev` (-3.3) and shows the
  trained files' shape at its plainest: 22 tasks at 100 against the base's 8, and 12 at 0 against 2. All 12 zeros
  were handed in, in 4 to 37 steps, and 11 claim the work done, several in the reference drafter's sentences near word for word.
  The longest run of one identical call in that file is 2 (116 in step 48 at half): it does not loop, it stops
  early and says it is finished.
- **The quarter file's new failure did not come back.** Three of its `d1-dev` episodes wrote a plan as text on turn
  1 with no call, which the harness takes as a submit. None of the other three files does it on either set.
- One run a file: no two files here are separated from each other (one run against three reads ±8.2 on `d1-dev`).
  The read rests on the gate's count lines and on the order down the dial, not on any one gap.

This is Stage 2's second outcome: strength is not a lever, and the data carries the plan.
