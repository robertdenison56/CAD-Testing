# T1-real: run sheet

Set up 2026-11-27 (Robert: "Real only"). Launched the same day on Robert's go (3 epochs), stopped by Robert at step 97 of 228: see §6.

## 1. What it is

T1's recipe on the real-sheet set alone. T1 (3,064 seeded conversations) gained 15.1 on `d1-dev` and
did not move `d1-real-dev` (52.4 against the base's 58.0, not separated; `T1.md` §10-11). This run asks
whether recordings on real sheets move the real-sheet score.

| | T1 | T1-real |
|---|---|---|
| data | 3,000 drawn from all of `results/training` | `d1-train-real-*` only: 172 tasks on 21 rebuilt Caltrans sheets, both levels, with the faulted copies |
| training conversations | 3,064 sequences | 602 |
| tokens | 155,993,487 | 28,877,234 (1,268,997 trained) |
| validation | 2% of tasks, by seed | 5% of tasks, by task id: 9 tasks, 22 conversations, 927,488 tokens |
| longest sequence | 121k | 84,345 |
| steps an epoch (8 sequences a step) | 383 | 76 |
| base, LoRA, learning rate, thinking | Qwen3.5-9B, r 32, 1e-4, off | the same |

The validation split had to change first: every real task carries seed 0, and the trainer held tasks out
by seed, so the whole set was one task (all in training at 2%). `training_lora.task_key` now keys a
real-sheet task by its id. Seeded tasks are keyed as before, so T1's selection is unchanged.

**Thin spots, known before the run.** Eleven road stretches of two projects; a held-out task shares its
sheet with training tasks, so the validation loss reads low. One epoch is 76 optimizer steps. The read
that counts is `d1-real-dev` on the PC, not the loss.

## 2. Cost

A100 SXM 80 GB secure, $2.19/h, at T1's measured 2,870 tokens/s. Account read 2026-11-27: balance
$173.82, no pods.

| part | hours |
|---|---:|
| setup (install, llama.cpp build, kit transfer) | ~0.5 |
| smoke on the same pod (2.64M tokens) | ~0.3 |
| training, one epoch (28.9M tokens) | ~2.8 |
| validation passes (5 an epoch, 0.93M tokens each, forward only) | ~0.2 |
| merge, quantize, render check, send home | ~0.5 |

| epochs | hours | cost | trainer cap | delete the pod by |
|---:|---:|---:|---|---|
| 1 | ~4.3 | ~$9.50 | 5 h | 6.5 h, $14 |
| 2 | ~7.3 | ~$16 | 9 h | 10.5 h, $23 |
| 3 | ~10.3 | ~$22.50 | 13 h | 14.5 h, $32 |

The number of epochs is Robert's call at the go (`T1R_EPOCHS`, default 1).

## 3. The kit (built, on the Mac)

`runs/t1-real/t1-real-kit.tgz` (10 MB, gitignored; sha256 `f564e38c…c8c4`): the `scripts/training_*.py`, the four `d1-train-real-*.jsonl`
files with `tools.json` and `tokens.json`, the 9B's tokenizer folder, `benchmarks/training/t1/pod_setup.sh`
(T1's, unchanged) and the two scripts in `benchmarks/training/t1-real/`:

| script | does |
|---|---|
| `pod_train.sh --smoke` | 50 conversations, the 5 longest first, in the foreground: must count 2,642,855 tokens, or it stops |
| `pod_train.sh` | the size check (must print 602 kept and 28,877,234 tokens, or it stops), then the run under the cap; `--resume` continues from the newest whole checkpoint |
| `pod_finish.sh` | merge, Q4_K_M, `check.json`, render check on the real file, `runs/t1-real-back.tar` |

Rebuild after any change to the scripts or the set:

```bash
cd "/Volumes/RobertsExternalSSD/repos/CAD Testing" && mkdir -p runs/t1-real/kit && rm -rf runs/t1-real/kit/tokenizer && cp -R ~/.roaddraft/tokenizers/Qwen3.5-9B runs/t1-real/kit/tokenizer && COPYFILE_DISABLE=1 tar --no-xattrs -czf runs/t1-real/t1-real-kit.tgz scripts/training_*.py benchmarks/training/t1/pod_setup.sh benchmarks/training/t1-real/pod_*.sh results/training/d1-train-real-*.jsonl results/training/tools.json results/training/tokens.json -C runs/t1-real/kit tokenizer
```

## 4. On Robert's go

1. **Create the pod** as T1's (`T1.md` §4): A100 SXM 80 GB secure, 160 GB container disk, no volume.
2. **Send the kit**: `runpodctl send runs/t1-real/t1-real-kit.tgz`; on the pod
   `mkdir -p /workspace && cd /workspace && runpodctl receive CODE && tar xzf t1-real-kit.tgz && find . -name '._*' -delete`.
3. **Setup**: `bash benchmarks/training/t1/pod_setup.sh` (ends `SETUP OK`, ~15 min).
4. **Smoke**: `bash benchmarks/training/t1-real/pod_train.sh --smoke`. Go on only if the loss falls over
   its steps and the peak memory is under 70 GiB (T1 peaked at 56.4 GiB at 121k tokens).
5. **Run**: `T1R_EPOCHS=n bash benchmarks/training/t1-real/pod_train.sh`.
6. **Finish**: when the log stops, `bash benchmarks/training/t1-real/pod_finish.sh`,
   `runpodctl send runs/t1-real-back.tar`, receive into `runs/t1-real/` on the Mac, check the sha256,
   then delete the pod.

## 5. After the pod (free, on the PC)

As `T1.md` §5: import the GGUF into LM Studio, add the checkpoint with `add_checkpoint.py` and
`"repeat_penalty": 1.0` in its `extra_body` (`T1.md` §10: an imported file otherwise runs at 1.1), run
the `ckpt` queue on `d1-real-dev`, `d1-dev` and `pilot-dev`, and read `eval delta` against the
thinking-off base (d1-dev 64.2, d1-real-dev 58.0) and against T1 (79.2, 52.4).

## 6. The run (2026-11-27): stopped at step 97 of 228

Pod `uvzh5k2brbl6lo`, 18:07 to 23:00 UTC, deleted; $10.74 (balance $173.82 to $163.08). Smoke passed
(13 steps, 2,642,855 tokens, peak 44 GiB). The run held 2,950 tokens/s.

| step | validation loss |
|---:|---:|
| 0 | 0.7743 |
| 16 | 0.2021 |
| 32 | 0.0142 |
| 48 | 0.0054 |
| 64 | 0.0030 |
| 76 (end of epoch 1) | 0.0036 |
| 96 | 0.0022 |

Training loss was 0.42 over steps 1-16, 0.08 over 17-32, and 0.0002 to 0.01 a step in epoch 2. Robert
stopped it there: the loss had nothing more to say.

**Why the loss says nothing (measured on the set, not on the model).**

- The 172 tasks are 11 task types on 21 sheets. With numbers and sheet names masked, 99.5% of a task's
  assistant turns match a turn of another task; 60% of its tool calls are in another task verbatim. The
  set is 11 scripts, each played on up to 21 sheets, four copies a task.
- Validation held out tasks, not sheets: every held-out task is a script the model trained on, on a sheet
  it trained on. No sheet was held out.
- The sheets are narrow: one agency, two projects, series SC and TH, alignments named A and B only,
  50 ft to the inch only. `d1-real-dev` is series L and IR, alignments CL1, SB10, WIS1; `d1-real` has
  16 alignment names, four agencies and 40-scale sheets.
- `real-construction-callouts` (2 of `d1-real-dev`'s 24 tasks) has no training task.

Whether the model is worse or better on new sheets is not known: nothing was evaluated.

**Home, in `runs/t1-real/runs/t1-real/` (gitignored):** `gguf/model-Q4_K_M.gguf` from checkpoint-96
(sha256 `46407e41…9172`, 1.26 epochs) and `gguf-48/model-Q4_K_M.gguf` from checkpoint-48 (sha256
`0e94e136…3391`, 0.63 epoch); both merges verified (argmax agreement 1.0, prompt equal). Adapters of
checkpoints 32, 48, 76, 96.

## 7. The read on the PC (2026-11-27 to 28): `d1-real-dev`

Both files through the pin's queue (`PHASES=ckpt`, `pin/training-1`, vague, single, thinking off,
`repeat_penalty` 1.0; models.json `qwen3.5-9b-t1real-s48` and `-s96`). 24 tasks each, nothing published.
`eval delta`, paired by task:

| | d1-real-dev | against the base (58.0) | against T1 (52.4) |
|---|---:|---|---|
| step 48 (0.63 epoch) | 63.3 | +5.3 (-3.6 to +14.5), not separated | **+10.9** (+1.1 to +20.8), separated |
| step 96 (1.26 epochs) | 61.3 | +3.2 (-0.8 to +7.2), not separated | +8.9 (-0.1 to +18.3), not separated |

Step 96 against step 48: -2.0 (-12.7 to +8.1), not separated. Tasks at 100: base 2, each checkpoint 6.

- Up on both: attach-reference (75 to 100), plan-sheet (11 to 45-53), alignment-data, stationing; none of
  T1's collapses to 0 on stationing, alignment-data or plan-sheet.
- Down on both: `real-construction-callouts`, 0 on both tasks at both steps (base 77.5 and 23.3). The set has
  no task of this type. The model points `place_callout` at entity ids that do not exist (`AA01:LN-28`,
  `AA01:CL1`), then at anchors it cannot spell, and submits with nothing placed.
- Title block: 0 to 25 on both tasks (base 50.0 and 12.5). It calls `fill_title_block` with the two fields
  the training script fills and leaves out the fields these sheets need; step 48 asked `get_sheet_state`
  eight times first.
- Episodes that do not end: over 40 steps, base 0 of 24, step 48 3 of 24 (136, 136, 141), step 96 8 of 24
  (two at the 150-step limit; one made 97 `station_to_xy` calls). More training, more of them.

Read: real-sheet recordings do move the real-sheet score (the first run that beats T1 there), more training
past ~0.6 epoch adds nothing, and what the set does not hold (a task type, another title block) the model
does worse than the base. `d1-dev` for both files started 2026-11-28 04:18 (queues
`queue-2026-11-28-ckpt-qwen3.5-9b-t1real-s{96,48}-d1dev-pin1`).

**Turn cap (2026-11-28, Robert).** The step-96 `d1-dev` run stopped five times on a turn that wrote for the whole
1,800 s turn limit without ending (base 0 of 50, T1 1 of 51). From attempt 7 both checkpoints send
`max_tokens` 10,000 a turn (models.json `extra_body`; about 5 min at 35 tokens/s): a turn cut there with no call
is nudged twice, then the episode ends as `output_limit`. The pin's own limit (`TURN_LIMIT`, in the harness) is
untouched. The first 31 step-96 episodes and the base and T1 rows ran without the cap.

## 8. The reads of 2026-11-28 and 29: `d1-dev`, and `d1-real` for step 48

The same queue and settings as §7. Step 48 also went through `d1-real` (queue
`queue-2026-11-28-ckpt-qwen3.5-9b-t1real-s48-d1real-pin1`), beside the base's thinking-off `d1-real` row
(`queue-2026-11-28-nothink-qwen3.5-9b-d1real-pin1`). Step 96 did not. Nothing is published. `d1-real` was opened
to show the harm in sum, not to choose anything.

`eval delta`, paired by task; "under the test's mix" is `--mix d1-real`, each task type weighed as `d1-real` holds it:

| | `d1-dev` (50) | `d1-real-dev` (24) | the same, under the test's mix | `d1-real` (100) |
|---|---:|---:|---:|---:|
| base | 64.2 | 58.0 | 64.9 | 63.4 |
| step 48 (0.63 epoch) | 56.0, **-8.2** separated | 63.3, +5.3 not separated | 58.0, -6.9 not separated | 53.2, **-10.1** separated |
| step 96 (1.26 epochs) | 53.8, **-10.3** separated | 61.3, +3.2 not separated | 56.8, **-8.1** separated | not run |

How the episodes went (the first seven rows are `eval delta`'s table; the last three were counted by hand from the
episode files, `FIX_PLAN.md` §10):

| | `d1-real`: base | step 48 | `d1-dev`: base | step 48 | step 96 |
|---|---:|---:|---:|---:|---:|
| tasks at 100 | 27 | 33 | 13 | 17 | 12 |
| tasks at 0 | 16 | 34 | 8 | 15 | 16 |
| calls that failed | 3.7% | 22.7% | 5.1% | 8.8% | 8.8% |
| a tool failing the same way again | 4 | 483 | 3 | 38 | 72 |
| episodes with one failure 3 times running | 1 | 25 | 1 | 7 | 6 |
| episodes over 40 steps | 0 | 14 | 1 | 6 | 12 |
| ended without a submit | 0 | 14 | 1 | 4 | 6 |
| longest run of one identical call | 2 | 109 | 3 | 3 | 118 |
| submitted at 0 with a note that starts "Done" | 0 of 15 | 20 of 21 | 0 of 7 | 14 of 14 | 15 of 15 |
| entities deleted | 2 | 2,087 | 25 | 108 | 98 |

- On `d1-real` the loss is one type: construction callouts 40.7 to 1.2 over 25 tasks, 9.9 of the 10.1 points. The
  set has no task of the type. The other 75 tasks come out level, but not still: bearings 79.0 to 34.0, curve
  callouts 32.9 to 75.6.
- On `d1-dev` the types the set has no task of fall: pavement 67.7 to 17.9, pavement widths 36.1 to 0,
  annotate-base 54.9 to 0, create-alignment and pavement edges 66.7 to 33.3.
- Off its script the file repeats a failing call (one identical call 109 times running on `d1-real`), names ids
  nothing gave it, deletes linework the sheet came with (at least 55 of the 2,087), and submits "Done" with nothing
  placed.

Read: the real set moves the real types it holds and loses more on everything else; more training loses more. This
run's data and recipe are not carried on. What comes next is `FIX_PLAN.md`.

Read again on 2026-12-01 against three runs of the base under the checkpoints' own turn cap (`FIX_PLAN.md`,
Stage 1, "Read 2026-12-01"): on `d1-dev` step 48 is -11.3 and step 96 -13.5, both beyond the ±8.2 that is noise
for one run against three. On `d1-real-dev` the base differs from itself by as much as the checkpoints differ
from it (one run against the other two: +17.0, -12.3, -4.7 under the mix), so the table's "separated" for step
96 there (-8.1) does not hold; what holds on the real dev sheets is how the episodes went.

Run folders, under `results/e3-lms`: `e3-<set>-qwen3.5-9b[-t1real-s48|-t1real-s96]-q4km-lms-single-vague-nothink-pin1`
for the sets `d1-dev`, `d1-real-dev` and `d1-real`. The numbers:
`PYTHONPATH="$PWD/src" .venv/bin/python -m roaddraft.eval delta RUN BASE [--mix d1-real]`.
