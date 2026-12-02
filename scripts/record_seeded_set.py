#!/usr/bin/env python
"""Draw a seeded training set and record its grounded references in one pass.

A bulked sheet takes about half a minute to draw and check (``tasks.bulk``), so writing a
set's manifest and then recording it draws every sheet twice.  This draws each seed once
in a worker process, records the drafter on it there, and writes what the two commands
write: the manifest, exactly as ``python -m roaddraft.eval taskset --write SET`` would, and
the recordings with their ``index.json``, as ``python -m roaddraft.trajectories.grounded
--taskset SET --out OUT`` would.

    python scripts/record_seeded_set.py d1-train-notes --out results/grounded-new/d1-train-notes-vague
                                        [--level vague] [--workers 4] [--limit N] [--no-manifest]

Only sets in ``roaddraft.eval.taskset.SEEDED_MAKERS``.  ``--limit`` is for a trial: it
writes no manifest.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path


def _one(job: tuple):
    name, seed, index, level, out = job
    from roaddraft.eval import taskset as ts
    from roaddraft.trajectories import grounded
    _seeds, maker = ts.SEEDED_MAKERS[name]
    try:
        entry, task = maker(seed, index)
    except RuntimeError as why:
        return seed, None, str(why)
    ts.keep_task(entry, task)  # for a later recording, when ROADDRAFT_TASK_CACHE is set
    missing = grounded.covers(task)
    if missing:
        return seed, entry, {"task_id": task.task_id, "task_type": entry["task_type"],
                             "level": level, "covered": False, "missing": missing,
                             "kept": False}
    row = grounded.record_task(task, level, out_root=out, run_id=Path(out).name)
    return seed, entry, {"covered": True, **row}


def main(argv=None) -> int:
    from roaddraft.eval import taskset as ts
    from roaddraft.eval.pools import process_pool
    from roaddraft.tasks.generator import GENERATOR_VERSION
    from roaddraft.tasks.spec_v1 import DRAFTING_SPEC_V1, spec_hash
    from roaddraft.trajectories.grounded import COVERED
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("taskset", choices=sorted(ts.SEEDED_MAKERS))
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--level", default="vague", choices=("vague", "explicit"))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--no-manifest", action="store_true")
    args = parser.parse_args(argv)
    seeds, _maker = ts.SEEDED_MAKERS[args.taskset]
    jobs = [(args.taskset, seed, i, args.level, str(args.out))
            for i, seed in enumerate(seeds)][:args.limit]
    done = []
    with process_pool(args.workers) as pool:
        for n, result in enumerate(pool.map(_one, jobs, chunksize=1), start=1):
            done.append(result)
            if n % 20 == 0 or n == len(jobs):
                kept = sum(bool(row and row.get("kept")) for _s, e, row in done if e)
                print(f"{n}/{len(jobs)} seeds: {sum(e is not None for _s, e, _r in done)} tasks, "
                      f"{kept} kept", flush=True)
    entries = [entry for _seed, entry, _row in done if entry is not None]
    skipped = [seed for seed, entry, _row in done if entry is None]
    rows = [row for _seed, entry, row in done if entry is not None]
    by_type: dict = {}
    for row in rows:
        tally = by_type.setdefault(row["task_type"], Counter())
        tally["tasks"] += 1
        tally["covered"] += bool(row.get("covered"))
        tally["kept"] += bool(row["kept"])
    index = {"taskset": args.taskset, "level": args.level, "covered_phases": list(COVERED),
             "tasks": len(rows), "covered": sum(bool(r.get("covered")) for r in rows),
             "kept": sum(bool(r["kept"]) for r in rows),
             "by_type": {t: dict(c) for t, c in sorted(by_type.items())}, "rows": rows}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "index.json").write_text(json.dumps(index, indent=1) + "\n")
    if not args.limit and not args.no_manifest:
        manifest = {"taskset": args.taskset, "generator_version": GENERATOR_VERSION,
                    "spec_version": DRAFTING_SPEC_V1["version"],
                    "spec_hash": spec_hash(DRAFTING_SPEC_V1), "skipped_seeds": skipped,
                    "tasks": entries}
        path = ts.manifest_path(args.taskset)
        path.write_text(json.dumps(manifest, indent=1) + "\n")
        print(f"{args.taskset}: {len(entries)} tasks, {len(skipped)} seeds skipped -> {path}")
    print(f"{args.taskset} at the {args.level} level: {index['tasks']} tasks, "
          f"{index['covered']} covered, {index['kept']} kept (scored 100, nothing ungrounded)")
    why = Counter((row.get("error") or row.get("termination") or "")[:90]
                  for row in rows if not row["kept"])
    for reason, count in why.most_common(8):
        print(f"  not kept x{count}: {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
