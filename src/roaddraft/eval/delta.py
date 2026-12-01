"""The paired delta between two runs: what a training stage ends on (training plan §3, "What counts as a result").

``python -m roaddraft.eval delta RUN BASE`` reads two run reports (a run folder with ``report/summary.json``, a
published folder with ``summary.json``, or a run folder with episodes and no report yet) and pairs them by
task: the mean of ``effective(RUN) - effective(BASE)`` over the tasks both ran, with the board's bootstrap
interval (resampled within a task type), the same by task type, and the tasks at 100 in each (on a probe set a
task is 0 or 100, so that is the pilots passed).  Tasks only one run has are counted and left out, so a
checkpoint that ran the text pilots pairs with a base that ran them all.

It also says whether the two are like for like: the same set, prompt level, mode and run settings (thinking, a system extra), the same tool surface,
instructions, harness, verifier, generator and spec.  A difference is listed, never hidden: a delta between a
board row on an older surface and a run on the pin is not the training's effect alone.

**Under the held-out set's mix** (``under_mix``).  A validation set does not hold its task types in the shares
the set it stands in for does: ``d1-real`` is a quarter construction callouts and a quarter drawn alignments,
``d1-real-dev`` two tasks of each of twelve types.  So a delta on a set named in ``MIX_OF`` is given a second
time with each type weighed as the held-out set weighs it (``--mix NAME`` for another set's shares, ``--mix
none`` for none).  Measured 2026-11-28: T1-real's step-48 file reads +5.3 over the base on ``d1-real-dev`` as it
stands and -6.9 under ``d1-real``'s mix, because the type it lost everything on is a quarter of ``d1-real``.

**How the episodes went** (``behaviour``).  Where a run folder still has its episode files, the delta also
counts what the mean hides, over the tasks both ran: long episodes, endings without a submit, the calls that
failed, and a tool that failed the same way again before it once worked.  A trained checkpoint can gain on the
mean while its calls fail three times as often as the base's.

**Several runs a side** (``merge``, 2026-11-30).  ``--run-also`` and ``--base-also`` add runs to either side: a
task's score is then its mean over the runs that ran it, and the pairs are those means.  Runs of two sets pool
(``d1-dev`` with ``d1-dev-b``).  One run of the 9B differs from another of the same weights by SD 23 points a
task, so one run a side reads to about +-6 points on 50 tasks; three a side on 150 read to about +-2.  What the
runs of one side do not share (a pin, a version, a setting) is listed with what the sides do not share.

**Gate A** (``gate_a``).  The "no harm" gate of ``benchmarks/training/FIX_PLAN.md`` §4, line by line, pass or
fail, from the delta and the episode counts.  It adds three counts to the episodes': the longest run of one
identical call, the entities deleted that the drawing came with, and the submits at 0 whose note claims the work
done.

Nothing here scores an episode or writes into a run folder; it reads what ``eval report`` wrote, and the
episode files for the counts above.
"""
from __future__ import annotations

import json
import random
import re
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from roaddraft.eval.report import BOOTSTRAP, SEED, bootstrap, mean

FULL = 100.0
#: a validation set and the held-out set it stands in for: a checkpoint is chosen on the first and reported
#: on the second, so a delta on the first is also read under the second's mix of task types
MIX_OF = {"d1-dev": "d1-test", "d1-real-dev": "d1-real", "d1-dev-b": "d1-test", "d1-real-dev-b": "d1-real"}
#: ``delta``'s ``mix`` when none is named: the set ``MIX_OF`` gives the runs' own, or none
AUTO = "auto"
#: an episode past this many steps is counted as long (the base 9B's dev episodes take a median of 12)
LONG_STEPS = 40
#: one failure this many times running, with no call of that tool working in between: a stuck episode
STUCK_RUN = 3
WHO_KEYS = ("model", "provider", "effort")     # who ran: what a delta is between, not a difference in the test
PIN_KEYS = ("tools_sha256", "instructions_sha256")
VERSION_KEYS = ("spec_version", "spec_hash", "generator_version", "verifier_version", "harness_version")


def load_summary(path) -> dict:
    """The summary of a run: ``summary.json`` in the folder (a published run), ``report/summary.json`` (a run
    that was reported), or the report built now from the episodes (nothing is written). A run folder also holds
    the runner's own ``summary.json``, which has no rows; that one is passed over."""
    path = Path(path)
    for f in (path / "report" / "summary.json", path / "summary.json"):
        if f.is_file():
            data = json.loads(f.read_text())
            if "rows" in data:
                return data
    if (path / "episodes").is_dir():
        from roaddraft.eval.report import build
        return build(path)
    raise FileNotFoundError(f"{path}: no summary.json, no report/summary.json and no episodes")


def pick_row(summary: dict, label: Optional[str] = None) -> dict:
    """The run's one row, or the one whose label holds ``label``."""
    rows = summary.get("rows") or []
    if label is not None:
        rows = [g for g in rows if label in g["label"]]
    if len(rows) != 1:
        have = ", ".join(repr(g["label"]) for g in summary.get("rows") or []) or "none"
        raise ValueError(f"{summary.get('run_id')}: {len(rows)} rows" + (f" match {label!r}" if label else "")
                         + f"; name one with --row/--base-row (rows: {have})")
    return rows[0]


def merge(summaries: Sequence[dict], label: Optional[str] = None) -> dict:
    """Several runs of one side as one summary, each task's score its mean over the runs that ran it.  The
    runs may be of two sets; their tasks pool and the set reads ``a+b``.  ``within`` lists what a run does
    not share with the first (``differences``, and who ran it)."""
    if len(summaries) == 1:
        return summaries[0]
    rows = [pick_row(s, label) for s in summaries]
    sums: Dict[str, float] = {}
    counts: Counter = Counter()
    types: Dict[str, str] = {}
    for r in rows:
        for t, x in (r.get("task_means") or {}).items():
            sums[t] = sums.get(t, 0.0) + x
            counts[t] += 1
        types.update(r.get("task_types") or {})
    means = {t: sums[t] / counts[t] for t in sorted(sums)}
    first, row0 = summaries[0], rows[0]
    within = []
    for s, r in zip(summaries[1:], rows[1:]):
        said = [x for x in differences(s, first, r, row0) if not x.startswith("the sets differ")]
        ka, kb = r.get("key") or {}, row0.get("key") or {}
        said += [f"{k}: {ka.get(k)} against {kb.get(k)}" for k in WHO_KEYS if ka.get(k) != kb.get(k)]
        within += [f"{s.get('run_id')} against {first.get('run_id')}: {x}" for x in said]
    sets = list(dict.fromkeys(str(s.get("taskset")) for s in summaries))
    row = dict(row0, task_means=means, task_types=types, effective_mean=mean(list(means.values())),
               n_tasks=len(means), errors=sum(r.get("errors") or 0 for r in rows))
    return dict(first, run_id=" + ".join(str(s.get("run_id")) for s in summaries), taskset="+".join(sets),
                rows=[row], runs=len(summaries), within=within,
                partial=any(s.get("partial") for s in summaries),
                stale=sorted({x for s in summaries for x in s.get("stale") or []}))


def _mix_of(taskset: Optional[str]) -> Optional[str]:
    """The held-out set a validation set (or a pool of them, ``a+b``) stands in for, when they agree."""
    held = {MIX_OF.get(part) for part in str(taskset).split("+")}
    return held.pop() if len(held) == 1 else None


def _r(x: Optional[float], digits: int = 2) -> Optional[float]:
    return None if x is None else round(x, digits)


def _one(diffs: Sequence[float], types: Sequence[str], a: Sequence[float], b: Sequence[float]) -> dict:
    lo, hi = bootstrap(diffs, types)
    return {"n_tasks": len(diffs), "run_mean": _r(mean(a)), "base_mean": _r(mean(b)), "gap": _r(mean(diffs)),
            "ci_low": _r(lo), "ci_high": _r(hi),
            "separated": bool(lo is not None and (lo > 0 or hi < 0)),
            "better": sum(d > 0 for d in diffs), "worse": sum(d < 0 for d in diffs),
            "same": sum(d == 0 for d in diffs),
            "run_full": sum(x >= FULL for x in a), "base_full": sum(x >= FULL for x in b),
            "gained_full": sum(x >= FULL > y for x, y in zip(a, b)),
            "lost_full": sum(y >= FULL > x for x, y in zip(a, b)),
            "run_zero": sum(x <= 0.0 for x in a), "base_zero": sum(y <= 0.0 for y in b)}


def type_mix(taskset: str, root=None) -> Dict[str, float]:
    """The share of each task type in the manifest of ``taskset`` (read under ``root``; default the repo's
    task sets)."""
    from roaddraft.eval import taskset as tasksets
    counts = Counter(str(e.get("task_type")) for e in tasksets.load(taskset, root)["tasks"])
    total = sum(counts.values())
    return {t: n / total for t, n in sorted(counts.items())} if total else {}


def under_mix(diffs: Sequence[float], a: Sequence[float], b: Sequence[float], strata: Sequence[str],
              weights: Dict[str, float], of: str) -> dict:
    """The paired gap with each task type weighed as ``weights`` has it (the shares of the set ``of``), in
    place of the shares the runs' own set holds its types in: each type's mean over its tasks, times the
    type's weight.  A type of the mix with no paired task is left out and named, and the others are weighed
    up to make the whole; a type the mix does not hold weighs nothing and is named too.  The interval
    resamples the tasks within each type, as the board's does (with two tasks a type it is a narrow one)."""
    by: Dict[str, List[int]] = {}
    for i, s in enumerate(strata):
        by.setdefault(str(s), []).append(i)
    held = [t for t in sorted(by) if weights.get(t, 0.0) > 0.0]
    covered = sum(weights[t] for t in held)
    out = {"of": of, "weights": {t: round(w, 6) for t, w in sorted(weights.items())},
           "covered": round(covered, 6), "n_tasks": sum(len(by[t]) for t in held),
           "missing_types": sorted(t for t, w in weights.items() if w > 0.0 and t not in by),
           "unweighted_types": sorted(t for t in by if weights.get(t, 0.0) <= 0.0)}
    if not held:
        return dict(out, run_mean=None, base_mean=None, gap=None, ci_low=None, ci_high=None, separated=False)
    w = {t: weights[t] / covered for t in held}

    def weighed(values: Sequence[float]) -> float:
        return sum(w[t] * sum(values[i] for i in by[t]) / len(by[t]) for t in held)

    pools = [(w[t], [diffs[i] for i in by[t]]) for t in held]
    rng = random.Random(SEED)
    stats = sorted(sum(wt * sum(rng.choices(pool, k=len(pool))) / len(pool) for wt, pool in pools)
                   for _ in range(BOOTSTRAP))
    lo, hi = stats[round(0.025 * (BOOTSTRAP - 1))], stats[round(0.975 * (BOOTSTRAP - 1))]
    return dict(out, run_mean=_r(weighed(a)), base_mean=_r(weighed(b)), gap=_r(weighed(diffs)),
                ci_low=_r(lo), ci_high=_r(hi), separated=bool(lo > 0 or hi < 0))


def differences(run: dict, base: dict, run_row: dict, base_row: dict) -> List[str]:
    """What keeps the two from being like for like, as sentences; empty when nothing does."""
    out = []
    if run.get("taskset") != base.get("taskset"):
        out.append(f"the sets differ: {run.get('taskset')} against {base.get('taskset')}")
    ka, kb = run_row.get("key") or {}, base_row.get("key") or {}
    for k in sorted((set(ka) | set(kb)) - set(WHO_KEYS)):     # the prompt, the mode, thinking, a system extra
        x, y = ka.get(k), kb.get(k)
        if x != y:
            out.append(f"{k}: {x} against {y}")
    for k in PIN_KEYS:
        x, y = (run.get("pins") or {}).get(k), (base.get("pins") or {}).get(k)
        if x != y:
            out.append(f"{k}: {str(x)[:19]} against {str(y)[:19]}")
    for k in VERSION_KEYS:
        x, y = (run.get("versions") or {}).get(k), (base.get("versions") or {}).get(k)
        if x != y:
            out.append(f"{k}: {x} against {y}")
    for name, s in (("the run", run), ("the base", base)):
        if s.get("partial"):
            out.append(f"{name} is partial: {s.get('partial_reason') or 'not every task of the set'}")
        if s.get("stale"):
            out.append(f"{name} was scored under older versions than the current ones: {', '.join(s['stale'])}")
    if bool(run.get("reverified")) != bool(base.get("reverified")):
        out.append("one of the two was re-scored with the current verifier and the other was not")
    return out


def delta(run: dict, base: dict, row: Optional[str] = None, base_row: Optional[str] = None,
          mix: Optional[str] = AUTO, root=None) -> dict:
    """``run`` minus ``base``, paired by task, from two summaries.  ``mix``: the task set whose shares of
    task types the gap is also given under (``under_mix``); ``AUTO`` for the set ``MIX_OF`` names for the
    runs' own, None or ``"none"`` for no second reading.  ``root`` is where that set's manifest is read."""
    g, h = pick_row(run, row), pick_row(base, base_row)
    ma: Dict[str, float] = g.get("task_means") or {}
    mb: Dict[str, float] = h.get("task_means") or {}
    types: Dict[str, str] = {**(h.get("task_types") or {}), **(g.get("task_types") or {})}
    shared = sorted(set(ma) & set(mb))
    if not shared:
        raise ValueError(f"{run.get('run_id')} and {base.get('run_id')} share no task")
    a, b = [ma[t] for t in shared], [mb[t] for t in shared]
    diffs = [x - y for x, y in zip(a, b)]
    strata = [str(types.get(t)) for t in shared]
    by_type = []
    for name in sorted(set(strata)):
        idx = [i for i, s in enumerate(strata) if s == name]
        by_type.append({"task_type": name, **_one([diffs[i] for i in idx], [name] * len(idx),
                                                   [a[i] for i in idx], [b[i] for i in idx])})
    of = mix
    if mix == AUTO:   # a validation set, read as the held-out set it stands in for weighs its types
        of = _mix_of(run.get("taskset")) if run.get("taskset") == base.get("taskset") else None
    weighed = None
    if of and of != "none":
        try:
            weights = type_mix(of, root)
        except FileNotFoundError:
            if mix != AUTO:
                raise ValueError(f"no manifest for the task set {of!r} to take a mix of task types from")
            weights = {}
        if weights:
            weighed = under_mix(diffs, a, b, strata, weights, of)
    unlike = differences(run, base, g, h)
    for name, s in (("the run", run), ("the base", base)):
        unlike += [f"within {name}'s runs, {x}" for x in s.get("within") or []]
    return {"run": {"run_id": run.get("run_id"), "label": g["label"], "effective_mean": g.get("effective_mean"),
                    "n_tasks": g.get("n_tasks"), "errors": g.get("errors"), "runs": run.get("runs", 1)},
            "base": {"run_id": base.get("run_id"), "label": h["label"], "effective_mean": h.get("effective_mean"),
                     "n_tasks": h.get("n_tasks"), "errors": h.get("errors"), "runs": base.get("runs", 1)},
            "taskset": run.get("taskset"),
            "only_run": sorted(set(ma) - set(mb)), "only_base": sorted(set(mb) - set(ma)),
            "all": _one(diffs, strata, a, b), "mix": weighed, "by_task_type": by_type,
            "tasks": {t: {"run": _r(x, 4), "base": _r(y, 4), "task_type": s}
                      for t, x, y, s in zip(shared, a, b, strata)},
            "not_like_for_like": unlike}


# ------------------------------------------------------------ how the episodes went

def _label_of(header: dict) -> str:
    """The label of the report row an episode falls in, from its header (``report.group_label``)."""
    from roaddraft.eval import report as reports
    row = {"model": header.get("model") or header.get("agent"), "provider": header.get("provider") or "unknown",
           "effort": header.get("effort"), "dialect": header.get("dialect", "neutral"),
           "mode": header.get("mode", "single"), "level": header.get("level", "explicit")}
    row.update(reports.variant_of(header))
    return reports.group_label(reports.key_dims(reports.group_key(row)))


def failure_kind(result: dict) -> Tuple:
    """What a failed call failed with: the error's type and its message with every quoted name and every
    number masked, so a second guess at a name is the same failure as the first."""
    err = result.get("error") or {}
    said = re.sub(r"'[^']*'", "'…'", str(err.get("message") or ""))
    return err.get("type"), re.sub(r"\d+(?:\.\d+)?", "#", said)[:160]


#: an id the engine hands out (``LN-12``, a referenced one ``BASE:LN-12``)
ENTITY_ID = re.compile(r"(?:[A-Za-z0-9_]+:)?[A-Z]{1,4}-\d+")
#: the calls that read the drawing and change nothing: an id in their answer before the first change is the
#: drawing's own
READS = ("get_", "find_", "list_", "hit_test", "measure", "key_points", "snap", "station_to_xy", "xy_to_station",
         "model_to_sheet", "sheet_to_model", "resolve_anchor", "point_on_entity", "render_", "traverse", "area")
#: a submit note that says the work is done, by its first word
CLAIMS_DONE = re.compile(r"^\W*(done|completed?|finished|all done)\b", re.I)


def _episode_counts(turns: Sequence[dict]) -> dict:
    """The three counts read off one episode's calls: the longest run of one identical call (the submit left
    out), the entities ``delete_entities`` removed and how many of them the drawing came with (an id seen in a
    read before the first call that changed something), and the submit's note."""
    prev, run, identical = None, 0, 0
    given, changed = set(), False
    deleted = own = 0
    note = None
    for turn in turns:
        asked = (turn.get("assistant") or {}).get("tool_calls") or []
        for call, result in zip(asked, turn.get("results") or []):
            result = result if isinstance(result, dict) else {}
            name, params = str(call.get("name")), call.get("params") or {}
            if name == "submit":
                note = str(params.get("note") or "") if isinstance(params, dict) else ""
                continue
            key = json.dumps([name, params], sort_keys=True, default=str)
            run = run + 1 if key == prev else 1
            prev, identical = key, max(identical, run)
            if name.startswith(READS):
                if not changed:
                    given |= set(ENTITY_ID.findall(json.dumps(result, default=str)))
                continue
            if name == "delete_entities" and result.get("ok"):
                ids = params.get("ids") if isinstance(params, dict) else None
                ids = ids if isinstance(ids, list) else ([ids] if ids else [])
                deleted += len(ids)
                own += sum(str(i) in given for i in ids)
            changed = changed or bool(result.get("ok"))
    return {"identical": identical, "deleted": deleted, "own": own, "note": note}


def behaviour(run_dirs, label: Optional[str] = None, tasks: Optional[Iterable[str]] = None) -> Optional[dict]:
    """How a run's episodes went, counted from its episode files (one folder, or the folders of several runs
    of one side); None when none has any (a published run).  An episode counts when it has an end record and
    did not end in a harness or provider error, as in the scores; ``tasks`` keeps those of the named task ids
    (the tasks a delta pairs), and ``label`` the episodes of that report row when the folder holds several rows.

    ``repeated_failures``: failed calls that failed the way that tool's last failure did (``failure_kind``)
    with no call of the tool working in between.  ``stuck_episodes``: episodes where one failure came
    ``STUCK_RUN`` times running or more.  ``identical_run``: the longest run of one call, name and arguments,
    made again and again.  ``own_deleted``: entities the drawing came with that a ``delete_entities`` removed.
    ``done_at_zero``: episodes that submitted, scored 0, and said the work was done (``CLAIMS_DONE``)."""
    from roaddraft.eval.trajectory import read_episode
    dirs = [run_dirs] if isinstance(run_dirs, (str, Path)) else list(run_dirs)
    files = sorted(f for d in dirs for f in (Path(d) / "episodes").glob("*.jsonl"))
    if not files:
        return None
    wanted = set(tasks) if tasks is not None else None
    read = []
    for path in files:
        try:
            rec = read_episode(path)
        except (OSError, ValueError):
            continue
        header, end = rec["header"], rec["end"]
        if header is None or end is None or (end.get("termination") or "unknown") == "error":
            continue
        if wanted is not None and header.get("task_id") not in wanted:
            continue
        read.append((header, end, rec["turns"]))
    labels = {_label_of(header) for header, _, _ in read}
    if label is not None and len(labels) > 1:
        read = [r for r in read if _label_of(r[0]) == label]
    steps, endings = [], Counter()
    calls = failed = repeated = stuck = longest = 0
    identical = deleted = own = own_episodes = zero_submits = done_at_zero = 0
    for header, end, turns in read:
        steps.append(int(end.get("steps") or 0))
        tripped = end.get("budget_tripped")
        endings[(end.get("termination") or "unknown") + (f":{tripped}" if tripped else "")] += 1
        c = _episode_counts(turns)
        identical = max(identical, c["identical"])
        deleted, own, own_episodes = deleted + c["deleted"], own + c["own"], own_episodes + bool(c["own"])
        if end.get("termination") == "submit" and float(end.get("effective_score") or 0.0) <= 0.0:
            zero_submits += 1
            done_at_zero += bool(CLAIMS_DONE.match(c["note"] or ""))
        last: Dict[str, Tuple[Tuple, int]] = {}    # tool -> (its last failure, how many times running)
        worst = 0
        for turn in turns:
            asked = (turn.get("assistant") or {}).get("tool_calls") or []
            for call, result in zip(asked, turn.get("results") or []):
                result = result if isinstance(result, dict) else {}
                name = str(call.get("name"))
                calls += 1
                if result.get("ok"):
                    last.pop(name, None)    # the tool worked: its next failure is a new one
                    continue
                failed += 1
                kind = failure_kind(result)
                before, n = last.get(name, (None, 0))
                n = n + 1 if before == kind else 1
                last[name] = (kind, n)
                repeated += n >= 2
                worst = max(worst, n)
        stuck += worst >= STUCK_RUN
        longest = max(longest, worst)
    ordered = sorted(steps)
    mid = len(ordered) // 2
    median = None if not ordered else (ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2)
    return {"episodes": len(read), "steps_median": median,
            "long_episodes": sum(s > LONG_STEPS for s in steps),
            "not_submitted": sum(n for how, n in endings.items() if how != "submit"),
            "endings": dict(sorted(endings.items())),
            "tool_calls": calls, "failed_calls": failed,
            "failed_share": _r(failed / calls, 4) if calls else None,
            "repeated_failures": repeated, "stuck_episodes": stuck, "longest_run": longest,
            "identical_run": identical, "deleted": deleted, "own_deleted": own, "own_deleted_episodes": own_episodes,
            "zero_submits": zero_submits, "done_at_zero": done_at_zero}


def with_behaviour(d: dict, run_dirs, base_dirs) -> dict:
    """``d`` (a ``delta``) with how each side's episodes went on the tasks it pairs, under ``behaviour``, and
    Gate A read from both (``gate_a``): None when no folder has its episode files."""
    tasks = set(d["tasks"])
    run, base = behaviour(run_dirs, d["run"]["label"], tasks), behaviour(base_dirs, d["base"]["label"], tasks)
    d["behaviour"] = (None if run is None and base is None
                      else {"long_steps": LONG_STEPS, "stuck_run": STUCK_RUN, "run": run, "base": base})
    d["gate_a"] = gate_a(d)
    return d


# ------------------------------------------------------------ Gate A (FIX_PLAN.md §4)

#: the gate's numbers (FIX_PLAN.md §4, Robert's to change): the paired gap's floor, a type's loss with every task
#: worse, and how far above the base's share the run's failed calls, stuck episodes and endings without a submit go
GATE_GAP, GATE_TYPE_LOSS, GATE_FAILED_SHARE, GATE_EPISODE_SHARE = -3.0, -20.0, 0.05, 0.02


def _share(side: Optional[dict], key: str) -> Optional[float]:
    if not side or not side.get("episodes"):
        return None
    return side[key] / side["episodes"]


def gate_a(d: dict) -> List[dict]:
    """The "no harm" gate, one line each: ``{"line", "passed" (None when it cannot be told), "said"}``.  On a real
    validation set the gap is read under the held-out set's mix, as the plan reads it."""
    o, m, b = d["all"], d.get("mix"), d.get("behaviour") or {}
    run, base = b.get("run"), b.get("base")
    lines = []

    def add(line: str, passed: Optional[bool], said: str) -> None:
        lines.append({"line": line, "passed": passed, "said": said})

    weighed = m is not None and m.get("of") == "d1-real" and m.get("gap") is not None
    gap = m["gap"] if weighed else o["gap"]
    add("the paired gap", None if gap is None else gap >= GATE_GAP,
        f"{_signed(gap)}" + (" under `d1-real`'s mix" if weighed else "") + f", floor {GATE_GAP:+.0f}")
    lost = [t["task_type"] for t in d["by_task_type"]
            if t["gap"] is not None and t["gap"] <= GATE_TYPE_LOSS and t["worse"] == t["n_tasks"]]
    add("no task type loses 20 points with every task worse", not lost, ", ".join(lost) or "none does")
    if run is None or base is None:
        for line in ("calls that fail", "episodes with one failure 3 times running", "episodes without a submit",
                     "the drawing's own entities deleted", "submits at 0 that claim the work done"):
            add(line, None, "no episode files on one side")
        return lines
    rs, bs = run.get("failed_share"), base.get("failed_share")
    add("calls that fail", None if rs is None or bs is None else rs <= bs + GATE_FAILED_SHARE,
        f"{_pct(rs)} against {_pct(bs)}, at most {100 * GATE_FAILED_SHARE:.0f} points more")
    for line, key in (("episodes with one failure 3 times running", "stuck_episodes"),
                      ("episodes without a submit", "not_submitted")):
        r, s = _share(run, key), _share(base, key)
        add(line, None if r is None or s is None else r <= s + GATE_EPISODE_SHARE,
            f"{_pct(r)} against {_pct(s)}, at most {100 * GATE_EPISODE_SHARE:.0f} in 100 more")
    add("the drawing's own entities deleted", run["own_deleted"] == 0,
        f"{run['own_deleted']} in {run['own_deleted_episodes']} episode(s); the base {base['own_deleted']}")
    r, s = _share(run, "done_at_zero"), _share(base, "done_at_zero")
    add("submits at 0 that claim the work done", None if r is None or s is None else r <= s,
        f"{run['done_at_zero']} of {run['episodes']} episodes against {base['done_at_zero']} of {base['episodes']}")
    return lines


def _pct(x: Optional[float]) -> str:
    return "-" if x is None else f"{100 * x:.1f}%"


def _f(x: Optional[float]) -> str:
    return "-" if x is None else f"{x:.1f}"


def _signed(x: Optional[float]) -> str:
    return "-" if x is None else f"{x:+.1f}"


def _row(name: str, o: dict, share: Optional[str] = None) -> str:
    return (f"| {name} | {o['n_tasks']} | {_f(o['base_mean'])} | {_f(o['run_mean'])} | {_signed(o['gap'])} | "
            f"{_signed(o['ci_low'])} to {_signed(o['ci_high'])} | {o['better']} / {o['worse']} / {o['same']} | "
            f"{o['base_full']} | {o['run_full']} | +{o['gained_full']} / -{o['lost_full']} |"
            + ("" if share is None else f" {share} |"))


def _mix_lines(d: dict) -> List[str]:
    """The second reading, under the held-out set's mix of task types (``under_mix``), as a paragraph."""
    m = d.get("mix")
    if not m:
        return []
    of = f"`{m['of']}`"
    if m["gap"] is None:
        return [f"No task here is of a type {of} holds, so there is no reading under its mix of task types.", ""]
    said = (f"**Under {of}'s mix of task types: {_signed(m['gap'])} ({_signed(m['ci_low'])} to "
            f"{_signed(m['ci_high'])}, 95%), "
            + ("separated from zero" if m["separated"] else "not separated from zero")
            + f"**: {_f(m['base_mean'])} to {_f(m['run_mean'])}. {of} holds its task types in other shares than "
              f"`{d['taskset']}` does; here each type weighs what it weighs there (the table's last column).")
    if m["missing_types"]:
        said += (f" {len(m['missing_types'])} of its types have no task here and are left out, "
                 f"{100 * (1 - m['covered']):.0f}% of its tasks: {', '.join(m['missing_types'])}.")
    if m["unweighted_types"]:
        said += f" Not in {of}, and weighing nothing: {', '.join(m['unweighted_types'])}."
    return [said, ""]


def _count(x) -> str:
    return "-" if x is None else (f"{x:,}" if isinstance(x, int) else f"{x:g}")


def _of(side: dict, part: str, whole: str) -> str:
    return "-" if side.get(part) is None else f"{side[part]} of {side[whole]}"


def _gate_lines(d: dict) -> List[str]:
    """Gate A (``gate_a``) as a table, with its verdict."""
    g = d.get("gate_a")
    if not g:
        return []
    word = {True: "pass", False: "**fail**", None: "cannot tell"}
    failed = [x["line"] for x in g if x["passed"] is False]
    unknown = [x["line"] for x in g if x["passed"] is None]
    verdict = ("**fails**: " + "; ".join(failed)) if failed else (
        "cannot be told: " + "; ".join(unknown) if unknown else "**passes**")
    return (["## Gate A, no harm (FIX_PLAN.md §4)", "", f"Gate A {verdict}.", "",
             "| line | | read |", "|---|---|---|"]
            + [f"| {x['line']} | {word[x['passed']]} | {x['said']} |" for x in g] + [""])


def _behaviour_lines(d: dict) -> List[str]:
    """How each run's episodes went (``behaviour``), as a table; nothing when no folder had its episodes."""
    b = d.get("behaviour")
    if not b:
        return []
    run, base = b["run"] or {}, b["base"] or {}
    o = d["all"]

    def failed(side: dict) -> str:
        if side.get("failed_calls") is None:
            return "-"
        share = side.get("failed_share")
        return f"{side['failed_calls']:,}" + ("" if share is None else f" ({100 * share:.1f}%)")

    rows = [("episodes", _count(base.get("episodes")), _count(run.get("episodes"))),
            ("steps, median", _count(base.get("steps_median")), _count(run.get("steps_median"))),
            (f"episodes over {b['long_steps']} steps", _count(base.get("long_episodes")), _count(run.get("long_episodes"))),
            ("ended without a submit", _count(base.get("not_submitted")), _count(run.get("not_submitted"))),
            ("tool calls", _count(base.get("tool_calls")), _count(run.get("tool_calls"))),
            ("calls that failed", failed(base), failed(run)),
            ("a tool failing the same way again", _count(base.get("repeated_failures")),
             _count(run.get("repeated_failures"))),
            (f"episodes with one failure {b['stuck_run']} times running", _count(base.get("stuck_episodes")),
             _count(run.get("stuck_episodes"))),
            ("longest run of one identical call", _count(base.get("identical_run")), _count(run.get("identical_run"))),
            ("entities deleted", _count(base.get("deleted")), _count(run.get("deleted"))),
            ("of them the drawing's own", _count(base.get("own_deleted")), _count(run.get("own_deleted"))),
            ("submits at 0 that claim the work done", _of(base, "done_at_zero", "zero_submits"),
             _of(run, "done_at_zero", "zero_submits")),
            ("tasks at 0", str(o["base_zero"]), str(o["run_zero"]))]
    lines = ["## How the episodes went", "",
             f"Counted from the episode files, over the {o['n_tasks']} tasks both ran. An episode that ended in a "
             "harness or provider error is left out, as in the scores. A failure is the same as the one before "
             "when the tool, the error's type and its message match once names and numbers are masked, and no "
             "call of that tool worked in between.", ""]
    for name, side in (("run", b["run"]), ("base", b["base"])):
        if side is None:
            lines += [f"The {name}'s folder has no episode files (a published run): its column is empty but "
                      "for the tasks at 0.", ""]
    lines += ["| | base | run |", "|---|---:|---:|"]
    lines += [f"| {name} | {x} | {y} |" for name, x, y in rows]
    return lines + [""]


def render(d: dict) -> str:
    """The delta as markdown: the headline, the same under the held-out set's mix of task types, the table
    by task type, what is not like for like, and how the episodes went."""
    o = d["all"]
    lines = [f"# {d['run']['run_id']} minus {d['base']['run_id']}", "",
             f"Set `{d['taskset']}`, paired on the {o['n_tasks']} tasks both ran. "
             f"Run: {d['run']['label']}. Base: {d['base']['label']}."
             + ("" if d["run"].get("runs", 1) == d["base"].get("runs", 1) == 1 else
                f" Runs a side: {d['run'].get('runs', 1)} and {d['base'].get('runs', 1)}; a task's score is its mean "
                "over the runs that ran it."), "",
             f"**Effective {_signed(o['gap'])} ({_signed(o['ci_low'])} to {_signed(o['ci_high'])}, 95%), "
             + ("separated from zero" if o["separated"] else "not separated from zero")
             + f"**: {_f(o['base_mean'])} to {_f(o['run_mean'])}. Tasks at 100: {o['base_full']} to "
               f"{o['run_full']} ({o['gained_full']} gained, {o['lost_full']} lost).", ""]
    lines += _mix_lines(d)
    for name, ids in (("run", d["only_run"]), ("base", d["only_base"])):
        if ids:
            lines += [f"{len(ids)} task(s) only the {name} ran are left out.", ""]
    if d["not_like_for_like"]:
        lines += ["**Not like for like:**", ""] + [f"- {x}" for x in d["not_like_for_like"]] + [""]
    else:
        lines += ["Like for like: the same set, prompt, mode, tool surface, instructions and versions.", ""]
    m = d.get("mix")
    shares = m["weights"] if m and m["gap"] is not None else None

    def share(task_type: Optional[str]) -> Optional[str]:
        if shares is None:
            return None
        return "" if task_type is None else f"{100 * shares.get(task_type, 0.0):.0f}%"

    lines += ["| task type | tasks | base | run | gap | 95% | better / worse / same | base at 100 | run at 100 | "
              "gained / lost |" + ("" if shares is None else f" share of `{m['of']}` |"),
              "|---|---:|---:|---:|---:|---|---|---:|---:|---|" + ("" if shares is None else "---:|")]
    lines += [_row(t["task_type"], t, share(t["task_type"]))
              for t in sorted(d["by_task_type"], key=lambda t: (t["gap"], t["task_type"]))]
    lines += [_row("**all**", o, share(None)), ""]
    lines += _gate_lines(d)
    lines += _behaviour_lines(d)
    return "\n".join(lines)
