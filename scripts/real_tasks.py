"""Build the catalogue of D1 tasks on the redrafted example plan sheets.

    PYTHONPATH=src .venv/bin/python scripts/real_tasks.py [--out benchmarks/real_tasks/catalog.json]
    PYTHONPATH=src .venv/bin/python scripts/real_tasks.py --jobs   # catalog-jobs.json
    PYTHONPATH=src .venv/bin/python scripts/real_tasks.py --train  # catalog-train.json

Every (sheet, alignment, task type) pairing ``roaddraft.tasks.real.candidates``
finds is built and validated (reference solution 100, starting document 0, at
both prompt levels); the catalogue lists the tasks that pass, with their ids,
and every pairing left out with the reason.  Rebuild it whenever the redrafts,
the spec, the generator or the verifier change.  ``--jobs`` builds the
whole-job types (``tasks.types.REAL_JOB_TYPES``, the ``d1-real-hard`` set's
own) into their own catalogue, so the main one and ``d1-real`` stay as they
are.  ``--train`` builds every type, whole jobs included, on the sheets kept for
training (``tasks.real.TRAIN_SHEET_IDS``, in no eval set) into
``catalog-train.json``, the source of ``d1-train-real``; its pairings are built
side by side (``--workers``), in the order ``candidates`` lists them.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
import time
from pathlib import Path

from roaddraft.tasks.real import catalog
from roaddraft.tasks.types import REAL_JOB_TYPES


def _train_row(pairing):
    """One training pairing built and validated: its catalogue row (``real.catalog``'s)."""
    from roaddraft.design.horizontal import Alignment
    from roaddraft.tasks import real
    agency, sheet_id, alignment, type_name = pairing
    row = {"agency": agency, "sheet_id": sheet_id, "alignment": alignment, "type": type_name}
    try:
        task = real.build_real_task(sheet_id, alignment, type_name)
    except ValueError as why:
        row["why"] = str(why)
        return row
    v = real.validate(task)
    sheet = task.brief.deliverable["sheets"][0]
    align = Alignment.from_dict(task.brief.design["alignments"][alignment])
    row.update(task_id=task.task_id, sheet=sheet["name"], per_sheet=type_name in real.SHEET_TYPES,
               start=real.START_KIND[type_name], feet_per_inch=task.brief.deliverable["feet_per_inch"],
               twist_deg=round(task.brief.deliverable["view_rotation"], 2),
               tangents=len(align.tangents()), curves=len(align.curves()),
               labels=len(task.truth.labels), ticks=len(task.truth.ticks))
    if task.truth.callouts:
        row["callouts"] = len(task.truth.callouts)
    if not v["ok"]:
        row.update(why="the reference does not verify 100 or the start 0",
                   oracle=v["oracle"], start=v["start"], findings=v["findings"])
    return row


def catalog_train(progress, workers: int) -> dict:
    """The training sheets' catalogue: every real type and every whole job."""
    from concurrent.futures import ProcessPoolExecutor

    from roaddraft.tasks import real
    from roaddraft.tasks.spec_v1 import SPEC_VERSION, spec_hash
    from roaddraft.verify import VERIFIER_VERSION
    pairings = [(s.agency, s.id, a, t) for s, a, t in real.candidates(train=True)]
    pairings += [(s.agency, s.id, a, t) for s, a, t in real.candidates(REAL_JOB_TYPES, train=True)]
    tasks, excluded = [], []
    with ProcessPoolExecutor(max_workers=max(1, workers)) as pool:
        for row in pool.map(_train_row, pairings):
            (excluded if "why" in row else tasks).append(row)
            progress(row)
    return {"generator_version": real.REAL_GENERATOR_VERSION, "spec_version": SPEC_VERSION,
            "spec_hash": spec_hash(), "verifier_version": VERIFIER_VERSION,
            "note": "the training sheets (tasks.real.TRAIN_SHEET_IDS): scripts/real_tasks.py --train",
            "tasks": tasks, "excluded": excluded}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out")
    ap.add_argument("--jobs", action="store_true",
                    help="the whole-job types, into benchmarks/real_tasks/catalog-jobs.json")
    ap.add_argument("--train", action="store_true",
                    help="every type on the training sheets, into benchmarks/real_tasks/catalog-train.json")
    ap.add_argument("--workers", type=int, default=3, help="with --train: pairings built side by side")
    ap.add_argument("--quiet", action="store_true")
    ns = ap.parse_args(argv)
    t0 = time.time()

    def progress(row):
        if not ns.quiet:
            mark = "ok " if "task_id" in row and "why" not in row else "-- "
            print(mark, row["sheet_id"], row["alignment"], row["type"], row.get("why", ""),
                  flush=True)

    cat = catalog_train(progress, ns.workers) if ns.train else \
        catalog(progress, REAL_JOB_TYPES if ns.jobs else None)
    out = Path(ns.out or ("benchmarks/real_tasks/catalog-train.json" if ns.train
                          else "benchmarks/real_tasks/catalog-jobs.json" if ns.jobs
                          else "benchmarks/real_tasks/catalog.json"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cat, indent=1, ensure_ascii=False) + "\n")
    tasks = cat["tasks"]
    by_agency = collections.Counter(t["agency"] for t in tasks)
    by_type = collections.Counter(t["type"] for t in tasks)
    print(f"{len(tasks)} tasks ({len(cat['excluded'])} pairings left out) on "
          f"{len({t['sheet_id'] for t in tasks})} sheets, "
          f"{len({(t['sheet_id'], t['alignment']) for t in tasks})} alignments, "
          f"in {time.time() - t0:.0f} s -> {out}")
    print("  by agency:", dict(by_agency))
    print("  by type:", dict(by_type))
    return 0


if __name__ == "__main__":
    sys.exit(main())
