"""The rest of a real sheet's jobs on bulked sheets (2026-12-01, FIX_PLAN.md Stage 3 item
2): the eight training-only counterparts of the real task types that ``d1-train-bulk`` and
``d1-train-notes`` do not cover, and their set, ``d1-train-bulk-jobs``."""
import json
from collections import Counter

import pytest

from roaddraft.eval import taskset as ts
from roaddraft.tasks import bulk
from roaddraft.tasks.prompts import PROMPTS
from roaddraft.tasks.reference import session_for_task
from roaddraft.tasks.types import (BASE_LETTER_TYPES, HARD_TASK_TYPES, REAL_TASK_TYPES,
                                   TRAIN_TASK_TYPES, task_type)
from roaddraft.trajectories import grounded as g

#: each bulked type and the real type it is the seeded counterpart of
COUNTERPART = {
    "base-stationing": "real-stationing", "base-bearings": "real-bearings",
    "base-callouts": "real-callouts", "base-notes": "real-construction-callouts",
    "base-alignment-data": "real-alignment-data", "base-curve-table": "real-curve-table",
    "base-title-block": "real-title-block", "base-annotate-sheet": "real-annotate-sheet",
    "base-sheet-setup": "real-sheet-setup", "base-plan-sheet": "real-plan-sheet",
    "base-attach-reference": "real-attach-reference", "base-draw-alignment": "real-draw-alignment"}


def test_every_real_task_type_has_a_seeded_counterpart_the_bulk_dial_fits():
    fitted = bulk.BULK_TYPES + bulk.MORE_TYPES
    assert sorted(fitted) == sorted(COUNTERPART)
    assert sorted(COUNTERPART.values()) == sorted(REAL_TASK_TYPES)
    # what each asks for is what its real counterpart asks for
    for name, real in COUNTERPART.items():
        assert task_type(name).asks == task_type(real).asks, name
        assert name in PROMPTS
    # training-only, but for the whole plan sheet, which the hard sets draw unbulked
    assert {n for n in fitted if n not in TRAIN_TASK_TYPES} == {"base-plan-sheet"}
    assert "base-plan-sheet" in HARD_TASK_TYPES
    # the three lettering types and their set are what they were
    assert bulk.BULK_TYPES == BASE_LETTER_TYPES
    assert set(ts.BULK_JOB_TYPES) == set(bulk.MORE_TYPES) - {bulk.NOTES_TYPE}


def test_the_jobs_set_meets_every_type_with_every_curve_count_turned_and_not():
    dials = [ts.jobs_dials(i) for i in range(len(ts.TRAIN_BULK_JOBS_SEEDS))]
    assert Counter(d["task_type"] for d in dials) == {t: 130 for t in ts.BULK_JOB_TYPES}
    for ttype in ts.BULK_JOB_TYPES:
        mine = {(d["curves"], d["twist"]) for d in dials if d["task_type"] == ttype}
        turns = (False,) if ttype == bulk.DRAW_TYPE else (False, True)  # no sheet, nothing to turn
        assert mine == {(c, t) for c in ts.CURVES for t in turns}, ttype
    eval_seeds = {t["seed"] for n in ts.NAMES for t in ts.load(n)["tasks"] if "seed" in t}
    assert not eval_seeds & set(ts.TRAIN_BULK_JOBS_SEEDS)
    assert not set(ts.TRAIN_BULK_JOBS_SEEDS) & (set(ts.TRAIN_NOTES_SEEDS) | set(ts.TRAIN_BULK_SEEDS))


def _calls(row):
    turns = [json.loads(line) for line in open(row["path"])][1:]
    return [c for t in turns for c in (t.get("assistant") or {}).get("tool_calls") or []]


def test_a_finished_sheets_base_drawings_are_attached_again_under_the_offices_names(tmp_path):
    entry, task = ts._jobs_task(28006, 6)
    assert entry["task_type"] == bulk.ATTACH_TYPE and entry["bulk"] is True
    D = task.brief.deliverable
    start = session_for_task(task)
    assert not start.doc.references  # the finished sheet, its base drawings taken off
    wanted = {D["design_reference"]: D["basefile"]}
    wanted.update({r["name"]: r["file"] for r in D["references"]})
    assert 2 <= len(wanted) <= 4
    for name, path in wanted.items():
        assert f"{path} as {name}" in task.brief.prompts["vague"]
    row = g.record_task(task, "vague", out_root=tmp_path)
    assert row["kept"], (row["termination"], row["effective"], row["error"], row["lost"])
    attached = {c["params"]["name"]: c["params"]["path"] for c in _calls(row)
                if c["name"] == "attach_reference"}
    assert attached == wanted


def test_one_line_of_a_projects_design_file_is_drawn_in_the_file_itself(tmp_path):
    entry, task = ts._jobs_task(28007, 7)
    assert entry["task_type"] == bulk.DRAW_TYPE and "twist" not in entry
    D = task.brief.deliverable
    start = session_for_task(task)
    # the task's own document is the design file: it holds the design, at a project's size
    assert task.brief.alignment_name in start.doc.design.alignments
    assert "basefile" not in D and D["design_file"].endswith((".rdraft", ".rdoc.json"))
    assert len(start.doc.model_entities) > 100 and not start.doc.sheets
    assert task.brief.prompts["vague"] == f"Draw the {task.brief.alignment_name} line in this alignment file."
    row = g.record_task(task, "vague", out_root=tmp_path)
    assert row["kept"], (row["termination"], row["effective"], row["error"], row["lost"])
    drawn = [c["params"] for c in _calls(row) if c["name"] == "draw_alignment"]
    assert [p["alignment"] for p in drawn] == [task.brief.alignment_name]


def test_an_agency_title_block_is_asked_for_under_the_borders_own_names(tmp_path):
    task = ts.make_task(28000, 1, False, bulk.TITLE_TYPE, 1, False, bulk=True)
    sh = task.brief.deliverable["sheets"][0]
    assert sh["template"] in ("caltrans", "wfl")
    asked = sh["title_block_fields"]
    # every field asked for is stated at both levels, and the rest of the block is lettered
    assert sh["title_stated"] == {"explicit": list(asked), "vague": list(asked)}
    assert sh["required_title_fields"] == list(asked) and not set(asked) & set(sh["title_given"])
    start = session_for_task(task).doc.sheet_by_ref(sh["name"])
    assert not set(asked) & {k for k, v in start.title_block_fields.items() if str(v).strip()}
    assert set(sh["title_given"]) <= set(start.title_block_fields)
    for key, value in asked.items():
        assert f"{sh['title_labels'][key].lower()} {value}" in task.brief.prompts["vague"]
    row = g.record_task(task, "vague", out_root=tmp_path)
    assert row["kept"], (row["termination"], row["effective"], row["error"], row["lost"])
    filled = [c["params"]["fields"] for c in _calls(row) if c["name"] == "fill_title_block"]
    assert len(filled) == 1 and {k: v for k, v in filled[0].items() if k in asked} == asked
    # a sheet on the seeded border makes no such task
    with pytest.raises(ValueError, match="seeded border"):
        ts.make_task(28001, 2, False, bulk.TITLE_TYPE, 1, True, bulk=True)
