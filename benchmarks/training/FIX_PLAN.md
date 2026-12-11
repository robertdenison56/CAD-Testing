# Training: what went wrong, and the plan to fix it

Written 2026-11-29 (Robert: "Develop a comprehensive plan to address issues with training"). It rests on
the two trained runs so far, T1 (`T1.md`) and T1-real (`T1_REAL.md`), on a read of their episodes made
today, and on `RoadDraft_Training_Plan.md`. **Nothing here is a go for a paid run.** Account read today:
$163.07, no pods. Nothing is running on the PC.

## 1. The short version

Both trained checkpoints learned a script, not the job. Where a task looks like the training
conversations the score goes up (T1: +15.1 on the seeded dev set). Where it does not, the model plays the
script anyway: it names ids the drawing does not hold, makes the same failing call again (up to 118 times
running), deletes linework the drawing came with, and submits "Done". The base model does none of that.
So every trained file has more tasks at 100 **and** more tasks at 0 than the base, and on the test set
that counts for real sheets (`d1-real`) T1-real is 10.1 below the base.

The cause sits in three places:

1. **The data.** A handful of scripts, alike word for word, with nothing where the test set is heaviest.
2. **The fit.** A recipe that has the scripts by heart within 250 to 400 conversations.
3. **The measuring.** A loss that says nothing, and dev sets too small to tell a 5-point change.

The plan, in order of cost: put the record and the checks right (free); make the dev sets able to see
5 points (free, PC nights); test how much is the strength of the fit on the adapters already on disk
(about $3); rebuild the data (free, the bulk of the work); three small runs to choose a recipe (about
$30); one main run (about $42); the test sets opened once, for a checkpoint that passed. About $75 of the
$163. The 10,000-conversation run of the present data is dropped.

## 2. Where training stands

Every row: vague, single, thinking off, `pin/training-1`, the PC, Q4_K_M, repeat penalty 1.0, one run.
Gaps are paired by task against the base (`eval delta`); "under the test's mix" weighs each task type as
`d1-real` holds it. Nothing is published.

| | trained on | `d1-dev` (50) | `d1-real-dev` (24) | the same, under the test's mix | `d1-real` (100) |
|---|---|---:|---:|---:|---:|
| base | | 64.2 | 58.0 | 64.9 | 63.4 |
| T1 | 3,064 seeded conversations | 79.2, **+15.1** separated | 52.4, -5.7 not separated | 54.4, -10.5 not separated | not run |
| T1-real, step 48 | the real set alone (602 conversations), 0.63 epoch | 56.0, **-8.2** separated | 63.3, +5.3 not separated | 58.0, -6.9 not separated | 53.2, **-10.1** separated |
| T1-real, step 96 | the same, 1.26 epochs | 53.8, **-10.3** separated | 61.3, +3.2 not separated | 56.8, **-8.1** separated | not run |

On `pilot-dev` nothing passes for the base or T1 (0 of 18); T1's rubric mean is 36.1 against 54.8. T0, the
convention sheet with no training, was +2.7 on `d1-test` and +5.2 on `d1-real`, neither separated.

What the scores hide. Counted from the episode files (the first seven rows are `eval delta`'s own table;
the last three were counted by hand today, see §10):

| | `d1-real`: base | step 48 | `d1-dev`: base | T1 | step 48 | step 96 |
|---|---:|---:|---:|---:|---:|---:|
| tasks at 100 | 27 | 33 | 13 | 27 | 17 | 12 |
| tasks at 0 | 16 | 34 | 8 | 6 | 15 | 16 |
| calls that failed | 3.7% | 22.7% | 5.1% | 17.5% | 8.8% | 8.8% |
| a tool failing the same way again | 4 | 483 | 3 | 127 | 38 | 72 |
| episodes with one failure 3 times running | 1 | 25 | 1 | 8 | 7 | 6 |
| episodes over 40 steps | 0 | 14 | 1 | 6 | 6 | 12 |
| ended without a submit | 0 | 14 | 1 | 2 | 4 | 6 |
| longest run of one identical call | 2 | 109 | 3 | 2 | 3 | 118 |
| submitted at 0 with a note that starts "Done" | 0 of 15 | 20 of 21 | 0 of 7 | 4 of 4 | 14 of 14 | 15 of 15 |
| entities deleted | 2 | 2,087 | 25 | 12 | 108 | 98 |

## 3. The issues

**1. A gain holds only where the test looks like the training; elsewhere the model is worse than untrained.**
T1 (seeded data) gains on seeded tasks and takes seven `d1-real-dev` tasks to 0 (`T1.md` §11). T1-real
(real data) gains on the real types it holds and loses the rest:

- on `d1-real`: construction callouts 40.7 to 1.2 (25 tasks, no training task). That one type is 9.9 of
  the 10.1 points lost; the other 75 tasks come out level, but not still: bearings 79.0 to 34.0 against
  curve callouts 32.9 to 75.6;
- on `d1-dev`: the types the real set has no task of fall: pavement 67.7 to 17.9, pavement widths 36.1 to
  0, annotate-base 54.9 to 0, create-alignment and pavement edges 66.7 to 33.3.

Having the type in training is not enough either: bearings had 20 training tasks and fell on real sheets
of other projects; T1 had pavement in its data and fell on it (67.7 to 35.9).

**2. Off its script the trained model stops reading and stops stopping.** New since training, absent in
the base (table above):

- its first turn is the trained opening, word for word, in every episode but two;
- it names ids nothing gave it (`BASE:LN-269439999999999`) and does not ask for the real ones;
- it makes the failing call again. The base, given an error, changes the call: on one
  construction-callout task the base fails `place_callout` three times, drops one argument and adds
  another as the errors say, and scores 100. Step 48 sends one identical call 109 times;
- its text is the training text's phrases put together without sense ("The list runs on; nothing sets
  its line up, only the current layer");
- it drifts to another job (stations a line on a bearings task, places a curve table), and deletes:
  2,087 entities on `d1-real` against the base's 2, at least 55 of them the drawing's own;
- it ends "Done: added 12 construction notes" with nothing placed. A zero-score submit says "Done" in
  67 of 68 cases across the seven trained runs, in none of the base's 23.

**3. The data is a handful of scripts.** Of 67,146 assistant turns in the 6,151 vague references, 4,967
are distinct once names and numbers are masked (7.4%). The first turn is the same sentence in 4,952
conversations and the closing note starts "Done" in the same 4,952. The real set is 91 distinct turns in
1,575. A task appears up to four times (two levels, each with a faulted copy): T1-real's set is 646
conversations of 172 tasks on 21 sheets.

**4. The fit is too hard for that data, and more of it is worse.** LoRA rank 32 on all ten projection
types of every layer (a 306 MB adapter), learning rate 1e-4, no dropout, no weight decay. T1-real's
validation loss went 0.77 to 0.014 in 256 conversations; its set trains 1.27M tokens. Step 96 against
step 48: `d1-dev` 53.8 against 56.0, episodes over 40 steps 12 against 6 (8 against 3 on `d1-real-dev`).

**5. Holes where the test is heaviest.**

- Construction callouts are 25 of `d1-real`'s 100 tasks and 14.8 of the 36.6 points the base loses
  there. No conversation demonstrates one (`place_callout` is in `train-qa` only, with a raw point).
- The real set: two projects, one scale (50), two line names (A, B), one border with two title fields.
  On the dev sheets the checkpoint filled those two fields and left out the ones their borders need.
- `d1-train-bulk` (598 tasks on seeded sheets built like real ones, 142.6M tokens) has never been
  trained on, and covers 3 of the 12 real types.
- No run has mixed seeded, bulk and real conversations. Each run so far trained on one kind and lost
  the other.
- Recovery is shown one way only: a broken call, then the script's right call. Nothing shows a query
  after an error, a call changed twice, or a note that says what was not done.

**6. The measuring cannot steer.**

- The validation loss holds out tasks whose script and sheet are both in training. It read 0.002.
- The dev sets: 3 or 4 tasks a type on `d1-dev`, 2 a type on three sheets of one agency on
  `d1-real-dev`. One run each. Two runs of the same weights differ by SD 23 points a task: a gap inside
  ±6.4 at 50 tasks, ±9.2 at 24, is run-to-run noise.
- `d1-real-dev` weighs the twelve types equally; `d1-real` is a quarter construction callouts. T1-real's
  +5.3 on the dev set was -6.9 under the test's mix and -10.1 on the test.
- A mean hides the behaviour: more 100s and more 0s average to "level".
- `d1-real` has been opened once for a checkpoint that had passed nothing.

**7. The pipeline has failed quietly three times.** T1's first file was the base (adapter keys did not
match); imported files ran at repeat penalty 1.1 (14.9 points on `d1-dev`); the T1-real files have
carried a 10,000-token turn cap since part-way through step 96's `d1-dev` run, and the base and T1 rows
have none. The first two are fixed in code that is not committed (10 modified files and 3 new, beside
the Word file). The `d1-dev` and `d1-real` reads of Nov 28-29 are in no run sheet.

**8. One recipe, one decode setting, never varied.** Every assistant token is a target, and 30 to 70% of
the assistant text, by characters, is narration. The requests carry the base's card settings
(temperature 1.0, presence penalty 1.5). They were never checked on a trained file, though a repeat
penalty of 1.1 against 1.0 moved the same weights 14.9 points.

**9. The money plan is void.** It was "a 10,000-conversation run if T1 beats the base". T1 did not beat
the base across the board, and a larger draw of the same conversations repeats issues 3 to 5 for about
$107.

## 4. What "fixed" means: two gates

Read on the dev sets only, three runs a side, with `eval delta`.

**Gate A, no harm.** A checkpoint that fails it goes no further.

| | passes when |
|---|---|
| each dev set (`d1-dev`, `d1-real-dev` under the test's mix) | the paired gap is not below -3 |
| any one task type | does not lose 20 points or more with every task worse |
| calls that fail | within 5 points of the base's share |
| episodes with one failure 3 times running, and episodes without a submit | each within 2 in 100 of the base's |
| the drawing's own entities deleted | none |
| a submit at 0 that claims the work done | no more often than the base's |

**Gate B, a gain worth a row.** The gap is separated from zero on `d1-dev` and on `d1-real-dev` under
the test's mix. Then, and only then, the test sets, once: `d1-test` and `d1-real`, then the hard sets,
the text pilots, and the probes as a guard.

The numbers are my proposal (decision 2).

**How the lines are read (2026-12-01, Robert: "Yes, fix both").** The first version read each line from the
numbers as they fell, and failed the base against itself in five readings of six (Stage 1, "Read 2026-12-01").
The numbers stand; each line now has three answers:

- it **passes** at its number;
- past its number it **fails** only when the excess is more than the runs' own noise (the gap and a task type,
  by `eval delta`'s interval from each task's run-to-run spread, a type's interval widened for the number of
  types looked at) or more than chance (the episode counts, 1 in 20 by Fisher's exact test; the calls that fail,
  past the allowance above the worst of the base's own runs);
- otherwise it is **not settled**, and more runs a side or more tasks settle it.

"With every task worse" is gone from the type line: at three tasks a type it happened between the base's own
runs in every reading. The drawing's own entities deleted is as it was: none. A fail stops a checkpoint; it has
passed when every line passes. Gate B's "separated from zero" is read by the same interval.

## 5. The plan

### Stage 0. The record and the checks (free, one session)

1. Write the Nov 28-29 reads into `T1_REAL.md` (the two tables of §2).
2. Commit the uncommitted training work: the merge guard, the repeat-penalty default, `eval delta`'s
   behaviour table, the run sheets. Not the Word file.
3. One protocol for both sides of a comparison: the turn cap goes on the base too, under an entry of its
   own in `models.json` (the published entry is not touched).
4. `eval delta` reads several runs a side, and prints Gate A: pass or fail, line by line. The three
   counts made by hand today (the identical call, the drawing's own entities deleted, "Done" at 0) go in.

### Stage 1. A dev read that can see 5 points (free, about two PC nights)

1. The base three times on `d1-dev` and `d1-real-dev`, with the cap: the standing baseline, and the
   noise measured on real sheets (today's figure is from `d1-dev`).
2. `d1-real-dev-b`: the 9 catalogue tasks on the three dev sheets that are in no set (33 with the 24).
   No more exist: the dev sheets hold 3 construction-callout tasks in all, so that type is read by
   repeating runs.
3. `d1-dev-b`: 100 new seeded tasks in `d1-test`'s mix, on seeds no set uses.
4. Four of the 21 real training sheets, one stretch of each project, come out of training and become
   `d1-real-held` (about 30 tasks). It answers what the loss could not: does a new sheet of a seen
   project work. The validation loss is split by sheet from here on.

With these: 150 seeded tasks at three runs a side reads to ±2.1, 33 real tasks at three runs to ±4.5.
(Wrong, corrected 2026-12-01 from the base's three runs, below: those are one side's mean with every task
weighing the same. A difference of 150 seeded tasks at three runs a side reads to about ±3.2; the real set
under `d1-real`'s mix to ±12.4 on the 24 tasks and about ±10 with the 9 of `-b`.)

**Done 2026-11-30.** The capped base is `models.json` `qwen3.5-9b-cap` (the board entry untouched); its three
runs on `d1-dev` and `d1-real-dev` (suffixes `pin1`, `pin1-r2`, `pin1-r3`) went to the PC that evening, followed
by Stage 2's decode check, in `results/e3-lms/chain-2026-11-30-stage1.sh`. `d1-dev-b` (seeds 3000-3099, `d1-test`'s
rule `_entry(3000 + i, i)`) and `d1-real-dev-b` (9 tasks) are written and checked (`eval.taskset.DEV_B_NAMES`). The
pin cannot run them as it stands: it reads sets from its own folder and knows a real set by name. They need a
second tag, `pin/training-1b`: the pin plus the two manifests and the two names, no task, prompt, tool or verifier
change. Robert, 2026-11-30: commit only, so the tag is not cut and nothing runs these two sets until he says so. The held-out sheets are one whole stretch of each project, so no training sheet shows the road they show:
Route 70 SC-1 (PPM-128, stations 199+50 to 209+50, the only sheet of it, 11 tasks) and Route 121 TH-1, TH-3, TH-5
(PPM-145, 147, 149, the three stages of 93+40 to 108+50, 33 tasks): 44 tasks, a quarter of `d1-train-real`.
The pin cannot build tasks on the rebuilt training sheets, so `d1-real-held` is made, and those sheets kept out
of a draw, with Stage 3's draw (item 7). `eval delta` takes `--run-also` and `--base-also` and prints Gate A.

**Cut 2026-12-06** (Robert: yes). `pin/training-1b` is commit `b9aeef6e`, in a worktree of its own
(`.claude/worktrees/pin-1b`; the first pin's worktree stays at `pin/training-1`, so its runs can still be carried
on). It adds three sets to the pin and touches no task type, prompt, tool or verifier file:

- `d1-dev-b` and `d1-real-dev-b`: the two names and the two manifests. Both rebuild on the pin to the ids main
  wrote.
- `d1-real-held`: 48 tasks, four of each of the twelve real types, twelve a sheet, on the four held sheets. (The
  plan said 44: the training sheets' catalogue has since gained the construction callouts. The 8 whole jobs on
  those sheets are in no set.) The four sheets were rebuilt after the pin was cut, so their folders, their rows
  of the redraft manifest and the training sheets' catalogue are brought from main. The pin leaves them out of
  its own catalogue, which holds the 67 sheets it held, and `d1-real`, `d1-real-dev`, `d1-real-hard` and `d1-dev`
  check clean against a fresh build as they do at the first pin. All 48 tasks build on the pin to main's ids;
  the reference scores 100 and an empty answer 0 on every one. On main the set is `eval.taskset.HELD_NAMES`,
  outside `NAMES`, with `held_problems` as its tripwire and `d1-real` as the mix `eval delta` reads it under.

A `d1-dev` episode started on the new pin carries the tool hash, prompt hash, verifier, harness, spec and
generator that the capped base's runs carry, so a run at 1b is like for like with a run at 1.
`queue-base-pin.sh` runs the three sets when `SETS` names them and refuses them on a pin without them. The
base's three runs on them are written as `results/e3-lms/chain-2026-12-06-base-pin1b.sh` (157 episodes a pass,
about 13 hours for the three) and are not started.

**Tag moved 2026-12-11** (Robert: "Align, then run"). `pin/training-1b` is now commit `45f07d22`, one commit on
`b9aeef6e`: the twelve drawings of the four held sheets are saved with the annotation setting every catalogue
sheet carries (Stage 3, 2026-12-11). Nothing else in them changes, and no task id, manifest, prompt, tool or
verifier file changes; a test in the pin holds the held sheets to the catalogue's setting. No run had been made
at the old commit. On the new one the seven sets (`d1-dev`, `d1-real-dev`, `d1-real`, `d1-real-hard`, `d1-dev-b`,
`d1-real-dev-b`, `d1-real-held`) check clean against a fresh build, and the reference scores 100 and an empty
answer 0 on all 48 held tasks. The tag is local and not pushed.

The base's three runs were started the same day (`chain-2026-12-06-base-pin1b.sh`, log beside it). They wait
for the queue ahead of them on the PC (`queue-2026-12-09-bonsai-resume.sh`, another session's), and that queue
is waiting for the PC: RobertsPC has been off the LM Link since Dec 9. Nothing runs until it is back.

**Read 2026-12-01: the base's three runs.** (The Mac restarted at 23:41 on Nov 30, out of memory, with run 3
at 23 of 24 on `d1-real-dev`; it was carried on with `--resume` and ended at 00:02. Every read is kept in
`results/e3-lms/reads-2026-12-01/`, with `read.sh` and `noise.py` that made them.)

| | `d1-dev` (50 tasks) | `d1-real-dev` (24), every task alike | `d1-real-dev` under `d1-real`'s mix |
|---|---:|---:|---:|
| the capped base, runs 1, 2, 3 | 70.2, 66.7, 65.0 | 67.9, 54.5, 55.6 | 75.5, 56.0, 61.1 |
| their mean | 67.3 | 59.4 | 64.2 |
| the base without the cap, its one run | 64.2 | 58.0 | 64.9 |
| the cap's effect (`eval delta`'s interval) | +3.1 (-3.4 to +9.8) | +1.3 (-2.8 to +5.5) | -0.7 (-7.6 to +6.0) |
| SD of one run's mean: seen over the three, and from each task's own spread | 2.7, 3.4 | 7.5, 3.9 | 10.1, 7.0 |
| a gap that is noise at 95%: one run against three, three against three (`eval delta`, as fixed below) | ±8.2, ±5.5 | ±10.4, ±6.6 | ±19.8, ±12.4 |

A task's score moves by an SD of 23.9 from run to run on `d1-dev` and 19.3 on `d1-real-dev`. Under `d1-real`'s
mix the 24 real tasks weigh as 13: construction callouts and draw-alignment carry a quarter each on two tasks.
The last row is from each task's own spread with the tasks taken as independent (Student's t on Satterthwaite's
degrees of freedom: under the mix four tasks carry half the weight, so few); on the real set the three runs
spread wider than that (run 1 was high on many tasks at once), and three runs cannot say whether by chance.

1. **The cap does not move the base.** The capped base is the standing baseline.
2. **`eval delta`'s interval is too narrow for one run.** It resamples the tasks within a type, two or three a
   type, and holds little of the run-to-run noise. Each base run read against the other two: on `d1-dev` +4.4,
   -1.0, -3.4, none separated; on `d1-real-dev` +12.9 (+5.8 to +20.0) and -7.2 (-13.9 to -0.6), both called
   separated, and -5.7; under the mix +17.0 (+9.3 to +24.5), called separated, -12.3 and -4.7. The same file
   against itself. The one "separated" on `d1-real-dev` so far (`T1_REAL.md` §8, step 96 under the mix, -8.1)
   does not hold; `T1.md`'s reads there were not separated.
3. **Gate A fails the base against itself**: in three readings of three on `d1-dev` and two of three on
   `d1-real-dev`. The type line trips every time on `d1-dev` (between the base's own runs a type moves by up to
   50 points; curve-callouts -33.3, sheet-setup -31.5 and draw-alignment -37.5 with every task worse) and once
   on the real set (plan sheet -35.3). The -3 floor trips at -3.4, and at -12.3 and -4.7 on the real set. One
   run had 4% of its episodes stuck against none in the others (2 in 100 allowed), on each set; one had a
   "done" at 0 against none.
4. **The trained files against the three runs.** What holds is what lies outside the base's own range:

| | `d1-dev` | outside the base's own range (its three runs in brackets) | `d1-real-dev` under the mix |
|---|---|---|---|
| T1 (the v2 file, repeat penalty 1.0) | 79.2, **+11.9** (+3.8 to +20.1): a gain | `d1-dev`: calls that fail 17.5% (3.3 to 5.9%), episodes stuck 16.0% (0 to 4.0%), no submit 4.0% (none), "done" at 0 in 4 of 50 (0 or 1); real: stuck 8.3% (0 to 4.2%), no submit 4.2% (none), "done" at 0 in 7 of 24 (none in 72) | 54.4, -9.8: inside ±19.8 |
| T1-real, step 48 | 56.0, **-11.3** (-19.6 to -3.1): a loss | `d1-dev`: stuck 14.0%, no submit 8.0%, "done" at 0 in 14 of 50; real: stuck 16.7%, "done" at 0 in 4 of 24 | 58.0, -6.2: inside |
| T1-real, step 96 | 53.8, **-13.5** (-21.7 to -5.2): a loss | `d1-dev`: stuck 12.0%, no submit 12.0%, "done" at 0 in 15 of 50; real: calls that fail 8.5% (2.1 to 3.4%), stuck 16.7%, no submit 16.7%, "done" at 0 in 3 of 24 | 56.8, -7.4: inside |

   T1's gain on the seeded set and T1-real's loss there are real. On the real dev sheets no score gap is: the
   harm shows there in how the episodes went, not in the mean. `d1-real`'s own read of step 48 (-10.1 on 100
   tasks, one run a side, noise about ±6) stands.

**Fixed 2026-12-01** (Robert: "Yes, fix both"; `src/roaddraft/eval/delta.py`, `tests/test_eval_delta.py`).

- **The interval.** Where a side has two runs or more, `eval delta` makes the gap's interval from each task's
  run-to-run spread (its docstring has the arithmetic) and leads with it; the board's interval is given beside
  it. A side with one run is taken to be as noisy, task for task, as the other; `--noise-from` lends two files
  with one run each the spread of other runs of the same tasks (the base's three). The report also prints each
  of a side's runs read against its other runs, which is the same file against itself with no model at all.
  In simulation a file read against itself is called different 2 to 6 times in 100 (5 is the aim), 7.8 in the
  worst corner tried (24 tasks under the real mix, most tasks never varying).
- **Gate A** has three answers a line (§4).
- **The base against itself, read again**: ten readings (each run against the other two, the three against the
  uncapped run, the three against themselves, on both sets), none fails. The gap is past -3 and inside the
  noise in three (-3.4 on `d1-dev`; -12.3 and -4.7 under the mix), a type is 20 down and inside the noise in
  six, a count is past its number and no rarer than chance in four.
- **The trained files, read again**, one run against the base's three (every report in
  `results/e3-lms/reads-2026-12-01/after/`):

| | `d1-dev` | `d1-real-dev` under the mix | Gate A fails on |
|---|---|---|---|
| T1 (the v2 file) | +11.9 (+3.8 to +20.1) | -9.8 (-29.6 to +10.0) | `d1-dev`: calls that fail 17.5% (the base's runs 3.3 to 5.9%), 8 of 50 episodes stuck (the base 2 of 150; chance 1 in 3,516), "done" at 0 in 4 of 50 (1 of 150; 1 in 69). Real: "done" at 0 in 7 of 24 (none of 72; 1 in 34,438) |
| T1-real, step 48 | -11.3 (-19.6 to -3.1) | -6.2 (-26.0 to +13.6) | `d1-dev`: the gap, 7 of 50 stuck, 4 of 50 without a submit, "done" at 0 in 14 of 50. Real: 4 of 24 stuck (1 in 76), "done" at 0 in 4 of 24 (1 in 313) |
| T1-real, step 96 | -13.5 (-21.7 to -5.2) | -7.4 (-27.2 to +12.4) | `d1-dev`: the gap, stationing -29.4 beyond its noise, 6 of 50 stuck, 6 of 50 without a submit, "done" at 0 in 15 of 50. Real: calls that fail 8.5% (2.1 to 3.4%), 4 of 24 stuck, 4 of 24 without a submit, "done" at 0 in 3 of 24 |

  Not settled for all three: the gap on the real dev sheets, and the types 20 down there (bearings -53 for T1
  and step 48, construction callouts -34 to -49 for all three), which two tasks a type cannot settle.

What it leaves:

- The real dev read cannot carry a -3 floor or show a gain under about 12 points, three runs a side. It needs
  the tasks of `d1-real-dev-b` and `d1-real-held` in the heavy types (both wait on `pin/training-1b`, not cut),
  or it is read by its behaviour lines.
- Tonight's strength files run once each: on `d1-dev` a gap beyond ±8.2 and the behaviour lines can be read; on
  `d1-real-dev` only the behaviour lines.

### Stage 2. How much is the strength of the fit (about $3, needs a go)

No training. One A40 session ($0.59/h, about 3 hours) merges adapters already on disk at part strength
and sends home four files for the PC:

| file | what it is | what it answers |
|---|---|---|
| T1 at half strength | the seeded adapter, its change to the weights halved | does the seeded gain outlast the harm |
| T1 at a quarter | | the same, further down |
| T1-real step 48 at half | | the same for the real adapter |
| T1 at half plus T1-real step 48 at half | both adapters in one file | do the seeded and the real gains add, or fight |

Needs `--scale` and a second `--adapter` in `scripts/training_merge_quantize.py`, checked on the tiny
model first (strength 0 must give the base's logits, strength 1 today's merge).

- If a part-strength file passes Gate A and keeps a separated gain: strength is a lever. Stage 4's gentle
  arm becomes the control, and every later checkpoint gets the same sweep (minutes on a pod).
- If the harm and the gain fall together: the data carries the plan.

Beside it, free on the PC: the trained T1 file and the base on the dev sets at presence penalty 0, and
at presence penalty 0 with temperature 0.6. A setting counts only if it moves the trained file by more
than the noise, and then the base runs at it too. No published row is touched.

**Done 2026-11-30** (`STRENGTH.md`): the four files merged, checked and home for **$0.57** (an A40 for an hour;
llama.cpp built for the CPU, since it only converts and checks). They wait for Robert to import them on the PC;
`results/e3-lms/chain-2026-11-30-stage2.sh` then runs each once on `d1-dev` and `d1-real-dev`. The decode check
runs at the end of the Stage 1 chain (`models.json` `qwen3.5-9b-t1-v2-pp0`, `-pp0t06`).

**The decode check, read 2026-12-01** (it ended at 05:55; one run each, against T1 as run before at presence
penalty 1.5, the spread lent by the base's three runs with `--noise-from`):

| T1 at | `d1-dev` | against T1 before | `d1-real-dev` under the mix | against T1 before | Gate A against the base's three |
|---|---:|---|---:|---|---|
| presence penalty 1.5 (as run before) | 79.2 | | 54.4 | | fails |
| presence penalty 0 | 79.4 | +0.1 (-9.9 to +10.2) | 54.3 | -0.1 (-24.4 to +24.1) | fails: 6 of 50 stuck, "done" at 0 in 5 of 50; real: bearings -92.5, "done" at 0 in 7 of 24 |
| presence penalty 0, temperature 0.6 | 80.5 | +1.3 (-8.8 to +11.3) | 62.2 | +7.8 (-16.4 to +32.1) | fails: 5 of 50 stuck, "done" at 0 in 5 of 50; real: 3 of 24 stuck, "done" at 0 in 3 of 24 |

Neither setting moves the trained file by more than the noise where the plan reads it, and the gate fails at
both, so the base is not run at them: the harm is not the decode settings'. One reading clears its noise, the
24 real tasks taken alike at temperature 0.6 (+14.3, +1.2 to +27.3; 52.4 to 66.7), on a set where the base's
own three runs span 54.5 to 67.9; under the mix it is +7.8 and inside. Not followed unless a later file is
close on the real sheets.

**The strength read, 2026-12-05** (`STRENGTH.md` §4; the four files ran on the PC on Dec 3 and 4, one run each
against the capped base's three). No part-strength file passes Gate A and keeps a gain. T1 at half keeps +3.9 on
`d1-dev` (inside the noise; +11.9 at full strength) and still sticks in 6 episodes of 50; at a quarter every harm
line passes and nothing is gained (-7.4). T1-real's step 48 at half still loses on `d1-dev` beyond the noise
(-8.7) and sticks as often as at full strength. Both adapters at half in one file: -3.3, with 22 tasks at 100
against the base's 8 and 12 at 0 against 2, 11 of the 12 handed in as done. The second outcome above: the harm
and the gain fall together, and the data carries the plan. Stage 4's gentle arm (B) asks nearly what this sweep
asked; I would drop it, which leaves two arms and about $17 (Robert's call).

### Stage 3. Rebuild the data (free, on the Mac; the bulk of the work)

In the order I would build it. No tool definition changes, so the pin stands.

1. **Construction callouts.** (Found 2026-11-30: the 21 training sheets' configs say `text_mode: strokes`, their
   lettering drawn as outlines, so the digitizer, which finds a callout from a text run and its thin leader,
   finds none; each note's words and leader tip are read off the sheet by eye. The largest piece of this stage.)
   A notes phase in the reference drafter (`place_callout` by station and
   offset or by entity, the text set clear, read back). A training-only type on bulk sheets. On the 21
   real training sheets the notes are strokes: each sheet's notes are read off the published sheet into
   its config, as the station hints were, which frees the 21 construction-callout tasks and the 22 whole
   jobs those sheets could not carry.
2. **The other eight real types on bulk sheets.** Today the bulk sheets carry stationing, bearings and
   curve callouts. Add the title block (on the FDOT border as well as Caltrans and Federal Lands,
   filling what the brief gives under the border's own names), the curve table, alignment data, the
   annotated sheet, sheet set-up, the plan sheet, attach-reference and draw-alignment. Both scales,
   twisted and not, lines named as each agency's CADD manual names them.
3. **Break the script**, then record every set again (about an hour of Mac time to record, a few hours
   more for the faulted copies and the conversion):
   - no fixed first turn, and the independent reads in an order that varies;
   - the closing note built from the journal, with no fixed first word;
   - two or three wordings a step, and a second copy of every conversation with the narration cut to the
     worked sums (Stage 4 says which trains better);
   - one copy of a task in a draw (a level drawn at random, a faulted copy for a third at most).
4. **The model's own good work.** The base on about 1,000 training tasks over PC nights (600 seeded on
   T2's round seeds, the real set, 300 bulk), kept at 100 by T2's keep rule. The base scores 100 on 26%
   of `d1-dev`, so about 250 to 300 conversations, mostly the easy types: the ones a checkpoint must not
   lose, in the model's own words, with its own way of recovering. `conversations rollouts` takes only a
   T2 round today.
5. **Recovery from its own mistakes.** T1 on about 300 training tasks on the PC; each failure that
   repeats becomes a fault kind: the broken call (weight 0), the engine's error, the query the error's
   hint names, then the corrected call. Never one call twice. Seen on the dev runs so far: a line's or a
   layer's name where an id is wanted, a referenced line named as the document's own, a sum handed over
   as a station (`'12+50 - 30'`), a string quoted twice.
   *Begun 2026-11-30:* the opening turn is one of twelve wordings, its two reads in either order, chosen from a
   hash of the request (`grounded.OPENINGS`, `_voice`), and the closing note starts with the first thing done
   ("Stationed …", "Filled …"), never "Done" (`grounded.closing_note`). Sixteen `d1-train` tasks recorded with
   it all scored 100. The wordings a step and the narration-cut copy are still to do.
6. **Endings that say what happened** (after the others, and only if Gate A's last row still fails):
   failed rollouts on training tasks, cut before the submit, closed with a note built from the journal;
   only that turn is trained.
7. **A mix the trainer is held to** (`--mix`): shares by source and type, every eval type present, real
   and bulk sheets at least half.

**Built 2026-12-01** (Robert: "start building out the data as much as possible"). All of it is on main
(committed that night); nothing was spent and nothing touches the pin or a published row.

- *Item 1, the notes phase.* `trajectories.grounded` drafts a sheet's construction callouts (`_notes`,
  `COVERED` now holds every phase). Each note is placed by `place_callout` in sheet space, aimed by
  `target_anchor` (station and offset) through the referenced line (`AA01:A`), never at a point worked out
  by hand. The text is first set at the point's own station, further off the line on the point's side, where
  `station_to_xy` says that falls on the paper. The drafter reads the sheet's head for the viewport's frame,
  reads once the lettering the sheet shows from the model round the notes, matches the size of a callout
  the sheet already carries, sets every note, reads each back for its text's box and its leader's tip, and
  searches the paper under the text and round the leader. A note stays when its text is inside the frame
  and off all lettering and its leader runs through none; plain linework it may cross (Robert, 2026-10-12).
  One that does not stay is set again at the first place round its point that clears everything read so
  far. On the 21 training sheets with the notes the notes session read off them (in its worktree, not in
  main): 20 make a valid task (PPM-142 starts at 30, not 0), and the drafter records 18 of the 20 at 100
  with a clean audit, in 22 to 112 tool calls; PPM-134 and PPM-145 run out of clear places.
- *Item 1, a training-only type on bulk sheets.* `base-notes` (`tasks.bulk.NOTES_TYPE`): a finished bulked
  sheet that carries 6 to 14 callouts, placed where the verifier's own legibility finds them clear; a spread
  of 3 to 8 is taken off and handed back as the task. Three sheets in four have a level of their own for
  callouts, at 0.10, 0.12 or 0.14 in. The request is worded as a real sheet's is. Set `d1-train-notes`,
  seeds 27000 to 27399: 400 tasks (no seed skipped), 395 recorded at 100 with a clean audit; the other
  five have a note with no clear place round its point.
- *Item 2, the other eight real types on bulk sheets.* Eight more training-only types (`tasks.bulk.MORE_TYPES`):
  `base-alignment-data`, `base-curve-table`, `base-title-block` (an agency's border, the fields under the
  border's own names, every field asked for stated in the request), `base-annotate-sheet` (the sheet blank),
  `base-sheet-setup` and `base-plan-sheet` (no sheet yet; the hard type, now bulked on one sheet),
  `base-attach-reference` (two to four base drawings) and `base-draw-alignment` (the task's own document is
  the design file). Set `d1-train-bulk-jobs`, seeds 28000 to 29039, 130 seeds a type: 999 tasks, 914
  recorded at 100.

  | type | tasks | recorded |
  |---|---|---|
  | `base-alignment-data` | 129 | 115 |
  | `base-curve-table` | 130 | 117 |
  | `base-title-block` | 90 | 90 |
  | `base-annotate-sheet` | 130 | 113 |
  | `base-sheet-setup` | 130 | 130 |
  | `base-plan-sheet` | 130 | 89 |
  | `base-attach-reference` | 130 | 130 |
  | `base-draw-alignment` | 130 | 130 |

  The title block makes a task only on an agency's border (40 seeds keep the seeded one). What is not
  recorded is a curve table with no clear corner (the drafter stops rather than guess). Two types are
  under the 100 the checks below ask for: the plan sheet (89) and the title block (90); more seeds would
  close both. Not built: the FDOT border on bulk sheets (Caltrans and Federal Lands only), and "lines
  named as each agency's CADD manual names them" beyond what the dial already draws.
- *Item 3, two or three wordings a step.* `grounded.WORDINGS`: 105 of the drafter's stock sentences each
  have two to four other wordings, and `solve` says each step one way by dice of the task's own
  (`reworded`); no wording carries a number, and no sum is touched. Applied to the 50,167 assistant turns of
  the existing vague conversations, distinct turns (names and numbers masked) go from 6.7% to 19.2% (21.0%
  past the first turn, which the openings of 2026-11-30 vary). Short of the 25% target: the long
  comparison sentences of the clearing step are still said one way.
  *The dice are the task's, not the request's.* Every set was recorded again with the wordings that evening
  (`results/grounded-3`, eleven sets before the Mac was restarted at 22:40): 5,658 conversations, 18.1% of
  69,527 turns distinct, and one opening in 968 of them (17.1%), half of `d1-train-breaks`. The dice came
  from the request's text, and a vague request is the same words for every sheet of its type ("Station
  ALIGN-1."). They now take the task's id too (`_voice(text, salt)`; words only, nothing a call sends), the
  openings are sixteen, and every set was recorded a second time (`chain-2026-12-01-b.sh`). On the same
  eleven sets, with the same tasks kept: 20.0% of the turns distinct (13,938 of 69,527), and the commonest
  opening in 6.9% of the conversations (389 of 5,658; the sixteen run from 319 to 389). The commonest turn
  of all is the wordless one that hands the drawing in (2,817, 4.1%).
- *The sets against the pin's recordings.* Recorded on main, the eight seeded sets keep what they kept at
  the pin but for five tasks (`d1-train-hard` 290 of 297, 294 at the pin; `d1-train-twist-widths` 290 of
  293, 291): the drafter of 2026-11-25 stops on a layout of several sheets where two short tangents'
  bearings stand closer than their lettering is long. Not today's change.
- *Tools for the above.* `scripts/record_seeded_set.py` draws a set and records it in one pass;
  `grounded.record(..., workers=N)` and `ROADDRAFT_WORKERS` share a set among processes;
  `ROADDRAFT_TASK_CACHE` keeps drawn bulked sheets (half a minute each) so that recording again does not
  draw them again. All off by default.
- *Not done.* The sign tags and work-item bubbles on the training sheets (about 45, not entered); the whole
  jobs with notes on real sheets; the 21 sheets' callout tasks in `d1-train-real` (waits on the notes
  session's data coming into main); faulted copies of the new sets; items 4 and 5 (PC nights, need the new
  pin); `d1-real-held`; the lean copy and the mix (built in other sessions' branches, not merged).

**Brought together 2026-12-03** (Robert: "Yes, both"). The three sessions' work is merged into main, each
from its own branch: the training sheets' notes and the real catalogue (`cf7a5913`), the trainer's draw and
mix (`e2120997`), the lean copy (`7b644051`). The 165 tests the merges touch pass.

- *The real training set with its notes.* `d1-train-real` is 212 tasks (172 before): 20 construction-callout
  tasks and 20 whole jobs are new, and five ids changed with the rebuilt sheets. The drafter records 210 at
  100: every type whole but the callouts, 18 of 20 (one sheet has a note with no clear place, one runs out
  of calls). The whole jobs, which place the notes after drafting the sheet, record 20 of 20.
- *The reference drafter on the real practice sets* (the check below; it reads practice sheets only):
  19 of 33 at 100 with a clean audit, 13 of 24 on `d1-real-dev` and 6 of 9 on `d1-real-dev-b`. It was 4 of
  24 on Nov 25. What it still misses: the title block (0 of 3: the request states two fields and the check
  wants every field of the border filled), sheet set-up (0 of 4: "the stretch falls off the paper from where
  the view was started"), the blank sheet and the whole plan sheet (0 of 2 each, short on the title block
  alone at 96 to 97), a table on a crowded sheet (2), one bearing. Construction callouts 3 of 3.
- *Counts a type.* Every real type has 111 or more recorded conversations when its bulk counterpart is
  counted (the title block fewest, the callouts 395 on bulk sheets and 18 on real ones). Five seeded types
  stand at 75 to 78, as they did before this stage: draw-alignment, layer-setup, pavement-edges,
  attach-reference, create-alignment (`d1-train` alone holds them).
- *Kept sheets.* The mark that says which drawn sheets may be read back leaves the memory guard out, as it
  leaves the recorders out: adding that module on Dec 1 had set 1,800 drawn sheets aside.

Done when, all free:

| check | target |
|---|---|
| every eval task type (16 seeded, 12 real) | at least 100 training tasks, on at least 50 different sheets |
| the reference drafter run on `d1-real-dev` and `-b` as a diagnostic | 30 of 33 at 100 (it finished 4 of 24 on Nov 25); what it cannot do, no conversation shows |
| distinct assistant turns, names and numbers masked | 25% or more (7.4% today) |
| the commonest first turn | under 10% of conversations (80% today) |
| no conversation of a held-out sheet in training | a failing test |

Where the checks stand, 2026-12-03, on the recording in `results/grounded-3` (converted to
`results/training-3`: 6,294 references in twelve sets and 5,966 faulted copies of them, 12,260 conversations):

| check | stands at |
|---|---|
| 100 training tasks a type | the 12 real types: 111 to 413 with their bulk counterparts. 11 of the 16 seeded types; five stand at 75 to 78 |
| the reference drafter on the 33 real practice tasks | 19 at 100 (target 30) |
| distinct assistant turns | 20.7% (15,713 of 75,901; target 25%) |
| the commonest first turn | 7.0% of conversations (439 of 6,294; sixteen openings, 365 to 439 each) |
| no conversation of a held-out sheet | the draw's own test, in main since the merge |

Not met: the drafter on real sheets, the distinct turns, five seeded types. Met: the first turn, the real
types' counts, the held-out sheets.

**2026-12-06**, on the Mac, free:

- *The five seeded types.* `d1-train-thin`: 150 tasks, thirty of each of the five, on seeds 30000 to 30149 and
  `d1-test`'s other dials. The drafter records 150 of 150 at 100, and 120 faulted copies are made. Every seeded
  type now has 105 or more training tasks. The recording is thirteen sets: 6,444 references and 6,086 faulted
  copies, 12,530 conversations. The check is met.
- *The drafter on the 33 real practice tasks.* 25 at 100 with a clean audit (19 on Dec 3): 17 of 24 on
  `d1-real-dev` and 8 of 9 on `-b`. Sheet set-up is 4 of 4 and the table on a crowded sheet 2 of 2:
  - Set-up failed on the sheets' annotation setting (next item). The drafter read the scale off the lettering
    and got 18.75 ft to the inch, at which the stretch falls off the paper. It now takes a scale from lettering
    only when it is one the office plots at, and otherwise tries the office's own, larger first.
  - Where the top-left corner of the paper holds the sheet's own lettering, the table is now moved on, corner by
    corner, each place searched on the paper and through the view (the routine a turned sheet already used).

  Neither change alters a kept recording: every scale read off lettering in the thirteen sets is 40 or 50, and
  no task was left unrecorded for either reason. What it still misses: the title block (3) and the blank sheet
  and whole plan sheet short on the title block alone (4), which wait on a ruling (the request states two
  fields, the check wants every field of the border), and one bearing. 30 of 33 is out of reach without that
  ruling.
- *A difference between the training sheets and the eval's, found on the way.* Every real sheet of the eval's
  catalogue (67) carries the annotation setting it was redrafted with on Oct 10 (`annotation_paper`: station
  numbers 0.32 in off the line, tick half-length 0.2 in). The 21 training sheets, rebuilt on Nov 26, carry
  today's (0.12 in and 0.07 in). A task letters the model at the spec's 0.12 in on either. So the rule the training conversations
  show for a sheet with no scale given (the numbers stand 6 ft off the line, the file says 0.12 in, so 50 ft to
  the inch) gives 6 / 0.32 = 18.75 on every eval sheet. The drafter now handles that, and no training
  conversation shows it, because no training sheet has the old setting. What the runs show: on the 4 tasks of
  `d1-real-dev` that make a view, the base set 50 ft to the inch (the sheets' scale) in 11 of 12 episodes over
  its three runs; T1, step 48 and step 96 at full strength set 50 in 5 of 12, 40 first in four, and 30, 60 and
  100 once each. None set 18.75. Not settled as a cause. The fix would give the training sheets the eval
  sheets' setting and record `d1-train-real` again (about 21 conversations would then show the turn to the
  office's scales). It changes those sheets' task ids, `d1-real-held`'s among them, so it is decided before the
  base runs on that set (Robert's call). Done on 2026-12-11, below; the ids did not change.

| check | stands at, 2026-12-06 |
|---|---|
| 100 training tasks a type | met: the 16 seeded types 105 or more, the 12 real types 111 to 413 |
| the reference drafter on the 33 real practice tasks | 25 at 100 (target 30; 7 of the 8 misses are the title block) |
| distinct assistant turns | not measured again (20.7% on Dec 3; target 25%) |

**2026-12-11**, on the Mac, free (Robert: "Align, then run"):

- *The training sheets carry the eval sheets' annotation setting.* The 63 drawings of the 21 training sheets
  now say what every catalogue sheet says: station numbers 0.32 in off the line, tick half-length 0.2 in. That
  one block is the whole change to each file. `examples/ppm_redraft/ppmbuild.py` saves every drawing with that
  setting (`REDRAFT_PAPER`), so a rebuild keeps it: PPM-129 rebuilt gives its three drawings byte for byte. A
  test holds every redrafted sheet, eval or training, to the one setting.
- *No task id changes.* I wrote on Dec 6 that the ids would change; they do not, because the id is not made
  from that setting. The catalogue (212 tasks, the same 3 pairings left out, reference 100 and start 0 on every
  one) and the manifests of `d1-train-real` and `d1-real-held` are byte for byte what they were. What changes is
  the start drawing each task hands over, so the held sheets in the pin had to change too (Stage 1, tag moved).
- *`d1-train-real` recorded again.* 208 of 212 at 100 (210 before), 187 faulted copies (189). The recording is
  thirteen sets and 12,526 conversations. The recording of before is kept in `results/grounded-3-before-align`.
  All 21 sheet set-ups are kept, and each now shows the turn an eval sheet needs: the lettering gives 18.75 ft
  to the inch, the office plots no plan at that, so the office's scales are tried, 40 first, and 50 is taken
  when 40 does not fit the paper.
- *What the change brought out.* The drafter letters stationing at the drawing's own setting (it sets the
  annotation scale and gives `annotate_stationing` no sizes). On a training sheet that was the spec's 0.12 in
  off the line with 0.14 in ticks until today; it is now 0.32 in and 0.4 in ticks, which is what the same calls
  have always given on an eval sheet. The check passes both at the vague level (any tick from 0.05 to 1.0 in,
  the label read where it stands). The cost is room: the two whole jobs on PPM-140 are no longer recorded,
  because with the numbers 16 ft off the line no clear place is left for one note. Open, Robert's call: have
  the drafter give the office's sizes outright where the drawing's setting is not the office's. That would
  change the 62 kept recordings that letter stationing on a real sheet, and no seeded one.

| check | stands at, 2026-12-11 |
|---|---|
| 100 training tasks a type | met, as on Dec 6 (the real set is 4 conversations smaller) |
| the reference drafter on the 33 real practice tasks | 25 at 100, unchanged (those sheets did not change) |
| distinct assistant turns | not measured again (20.7% on Dec 3; target 25%) |

### Stage 4. Choose the recipe (about $30, needs a go)

One pod session, three adapters on the same draw of about 800 conversations of the new mix (about 41M
tokens and $8.60 an arm at T1's measured rate, $0.21 a million tokens), one thing changed in each:

| arm | recipe | data |
|---|---|---|
| A, control | T1's: rank 32, learning rate 1e-4 | the new mix, narration as recorded |
| B, gentle | rank 8, learning rate 3e-5, dropout 0.05 | the same |
| C, lean | A's | the same conversations, narration cut to the sums |

Each arm keeps its half-epoch adapter. The PC reads the three end files once on `d1-dev` and
`d1-real-dev`, then the best two at three runs with the `-b` sets. The arm that passes Gate A with the
larger gain is the recipe. If Stage 2 has already answered B, B is dropped and the session costs $20.

### Stage 5. The main run (about $42, needs a go)

About 3,000 conversations of the winning mix and recipe (about 150M tokens, T1's size), an adapter kept
every quarter epoch, the strength sweep on the last two. The PC reads them through both gates. A
checkpoint that passes B goes to the test sets, once.

### Stage 6. After

- **Passed:** the row is Robert's to publish. Then T2 as planned (`T2.md`): the passing checkpoint's own
  passes on fresh seeds, weighted to the types it still fails. About $40, a go of its own.
- **No arm passes Gate A in Stage 4:** no main run. One last cheap arm is open (attention projections
  only, rank 4, about $9). Past that, imitation of the reference drafter is not making this model
  better, and that is a result for the paper, not a reason to spend the rest.

## 6. Money

| | cost | balance after |
|---|---:|---:|
| today | | $163.07 |
| Stage 2, the strength sweep | ~$3 | $160 |
| Stage 4, three small runs | ~$30 | $130 |
| Stage 5, the main run | ~$42 | $88 |
| Stage 6, one T2 round (optional) | ~$40 | $48 |

Stages 0, 1 and 3 are free. Spent on training so far: about $47.60 (smoke $1.60, T1 $34.51, the re-merge
$0.74, T1-real $10.74). Each paid stage needs its own go.

## 7. Order of work

| step | where | waits on |
|---|---|---|
| Stage 0 | Mac, one session | nothing |
| Stage 1 | Mac half a session, PC two nights | Stage 0 |
| Stage 2 | pod 3 hours, PC two or three nights | a go; Robert copies four files to the PC |
| Stage 3 | Mac, five or six sessions; PC nights for items 4 and 5 | nothing: runs beside 1 and 2 |
| Stage 4 | pod about 14 hours, PC two nights | Stage 3's checks, a go |
| Stage 5 | pod about 17 hours, PC nights; the test package is about three PC days | an arm through Gate A, a go |

## 8. Decisions for Robert

1. **Drop the 10,000-conversation run of the present data.** My recommendation: yes.
2. **The gates of §4.** Take the numbers, or change them.
3. **Stage 2's merge session, about $3.** It is the cheapest thing that can change the plan.
4. **Read the 21 training sheets' construction notes into their configs** (Stage 3, item 1). It makes
   real construction-callout tasks; without it that type trains on bulk sheets only.
5. **Four real training sheets held out as a dev set** (Stage 1, item 4): 19% of the real set leaves
   training for the one check that a new real sheet works.
6. **Decode settings tried on the dev sets** (Stage 2). Published rows stay as they are.
7. **The test sets stay shut** until a checkpoint passes both gates, and are never read to design data.

## 9. What stays as decided, and the risks

Stays: the pin and the PC rig, thinking off, k = 1 on published rows, no frontier teacher data, no eval
sheet in training, no altered sheets, no agency with another drafting standard, nothing that moves a
published score.

| risk | guard |
|---|---|
| The mix fixes coverage and the model is still brittle on a sheet unlike any it trained on | `d1-real-held` and the three-run dev read see it before money is spent on the main run; Stage 6's stop rule |
| Part-strength adapters lose the gain with the harm | it costs $3 to know, and the plan does not depend on it |
| The dev sheets are one agency; `d1-real` is four | the bulk sheets carry every border the engine has (Caltrans, FDOT, Federal Lands, the standard one) and each agency's naming; the test read is once, at the end |
| The base's own passes teach a sloppy habit that happens to score 100 | T2's keep rule, the twist and stale checks, and a share capped by the mix |
| Fault kinds written from a checkpoint's mistakes teach it to expect errors | broken turns stay at weight 0, at most a third of a draw is faulted, Gate A counts failed calls |
| Many checkpoint files for Robert to copy by hand | at most four a stage, and the pod sends one tar |
| A pod is lost mid-run | adapters every quarter epoch, sent home as they are written |

## 10. How today's numbers were counted

- Scores and the first seven behaviour rows: `python -m roaddraft.eval delta RUN BASE` on the run
  folders under `results/e3-lms` (`e3-<set>-qwen3.5-9b[-t1-v2-rp1|-t1real-s48|-t1real-s96]-q4km-lms-single-vague-nothink-pin1`).
- The identical call, the "Done" notes, the deletions, the failed calls by message, the distinct turns of
  the training data and the noise figure: scratch scripts over the same episode files and over
  `results/training/*-vague.jsonl`, not in the repo. A deletion counts as "the drawing's own" when the id
  was in a read made before the episode's first change, so 55 is a floor. A task at 0 that ended on a
  budget or an error has no submit, so the "Done" row counts fewer episodes than the row of tasks at 0.
  Stage 0, item 4 puts these counts into `eval delta`.
- The noise: the hub base and the same weights through our conversion at repeat penalty 1.0, `d1-dev`,
  50 tasks, means 64.2 and 65.1, SD of the paired difference 23.0.
- `d1-real` is used here only in sum, to show the harm. The fault kinds of Stage 3 name failures seen on
  the dev runs.
