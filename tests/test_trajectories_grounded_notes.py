"""A sheet's construction callouts (2026-12-01, FIX_PLAN.md Stage 3 item 1): the bulk
dial's notes type (``tasks.bulk.NOTES_TYPE``) and the grounded drafter's notes phase."""
import json

import pytest

from roaddraft.eval import taskset as ts
from roaddraft.tasks import bulk
from roaddraft.tasks.generator import generate_task
from roaddraft.tasks.reference import reference_solution, session_for_task
from roaddraft.tasks.types import BASE_LETTER_TYPES, TRAIN_TASK_TYPES, task_type
from roaddraft.trajectories import grounded as g
from roaddraft.verify import verify

BRIEF = """THE TASK:
Add these construction notes to sheet PP-30 as callouts, each pointing at the place given:
- 15.9 ft left of RTE-2 at 149+59.76:
    SAWCUT EXIST PAVEMENT
    (BY OTHERS)
- on RTE-2 at 150+84.63:
    LIMIT OF WORK
- 51.4 ft right of RTE-2 at 153+02.26:
    End FENCE (TYPE BW)
"""


@pytest.fixture(scope="module")
def task():
    """One notes task: seed 27001 of ``d1-train-notes``, its dials the set's own."""
    d = ts.notes_dials(1)
    return ts.make_task(27001, d["curves"], False, d["task_type"], 1, d["twist"], bulk=True)


def test_the_notes_a_task_hands_over_are_read_from_its_text():
    notes = g.stated_notes(g.request_of(BRIEF))
    assert notes == [
        {"line": "RTE-2", "station": "149+59.76", "offset": -15.9,
         "content": "SAWCUT EXIST PAVEMENT\n(BY OTHERS)"},
        {"line": "RTE-2", "station": "150+84.63", "offset": 0.0, "content": "LIMIT OF WORK"},
        {"line": "RTE-2", "station": "153+02.26", "offset": 51.4, "content": "End FENCE (TYPE BW)"}]
    assert g.stated_notes("Station the RTE-2 line on sheet PP-30.") == []


def test_a_note_of_several_lines_is_grounded_by_the_lines_the_task_gives():
    seen = g.Seen(BRIEF)
    assert seen.string("SAWCUT EXIST PAVEMENT\n(BY OTHERS)", "")
    assert not seen.string("SAWCUT EXIST PAVEMENT\n(SEE NOTE 4)", "")
    assert not seen.string("(BY OTHERS)\nSAWCUT EXIST PAVEMENT", "")


def test_a_leader_is_judged_by_the_corners_of_lettering_not_the_box_round_them():
    # lettering along a line at 45 degrees: its box holds the point (1.5, 0.3), its corners do not
    quad = [[0.0, 0.0], [2.0, 2.0], [1.9, 2.1], [-0.1, 0.1]]
    assert not g._crossed([(1.5, 0.3), (2.5, 0.3), (2.75, 0.3)], quad)
    assert g._crossed([(0.0, 2.0), (2.0, 0.0), (2.25, 0.0)], quad)
    assert g._on((0.8, 0.8, 1.2, 1.2), quad)
    assert not g._on((1.4, 0.1, 2.4, 0.5), quad)


def test_the_notes_type_is_a_training_type_the_bulk_dial_alone_makes():
    assert bulk.NOTES_TYPE in TRAIN_TASK_TYPES and bulk.NOTES_TYPE in bulk.MORE_TYPES
    # the three lettering types and their set are what they were
    assert bulk.BULK_TYPES == BASE_LETTER_TYPES
    ttype = task_type(bulk.NOTES_TYPE)
    assert ttype.asks == {"notes"} and ttype.solution_phases() == ["notes"]
    with pytest.raises(ValueError, match="bulked"):
        generate_task(27001, curves=1, task_type=bulk.NOTES_TYPE)


def test_a_notes_task_hands_back_a_spread_of_the_callouts_its_sheet_carries(task):
    D = task.brief.deliverable
    rows = D["callouts"]
    assert bulk.TASK_NOTES[0] <= len(rows) < bulk.TASK_NOTES[1]
    assert [row["ref"] for row in rows] == [f"N-{n}" for n in range(1, len(rows) + 1)]
    assert len({row["content"] for row in rows}) == len(rows)
    name = D["sheets"][0]["name"]
    line = f"{D['design_reference']}:{task.brief.alignment_name}"
    start = session_for_task(task)
    # the callouts left on the sheet were placed by the callout command, on the sheet's level
    there = start.query("find_entities", {"space": name, "type": "text", "limit": 500,
                                          "anchor": {"kind": "callout"}})["entities"]
    assert len(there) == D["callout_style"]["kept"]
    assert {row["layer"] for row in there} <= {D["callout_style"]["layer"]}
    assert not {row["content"].split("\n")[0][:20] for row in there} & {
        row["content"].split("\n")[0][:20] for row in rows}
    # the start scores nothing and the oracle everything, and the sheet's state is cut
    assert verify(start.doc, task.truth).effective_score == 0.0
    reference_solution(task, start)
    assert verify(start.doc, task.truth).effective_score == 100.0
    assert bulk.describe(task)["state_chars"] > bulk.STATE_FLOOR
    # the brief gives each note with its place, at both levels
    for level in ("vague", "explicit"):
        text = task.brief.prompts[level]
        assert g.stated_notes(text) == [
            {"line": task.brief.alignment_name, "station": row["station_text"],
             "offset": row["offset"], "content": row["content"]} for row in rows], level
    assert line in task.brief.prompts["explicit"]


def test_the_drafter_places_a_sheets_notes_through_the_line_and_keeps_them_legible(task, tmp_path):
    assert g.covers(task) == []
    row = g.record_task(task, "vague", out_root=tmp_path)
    assert row["kept"], (row["termination"], row["effective"], row["error"], row["lost"],
                         row["ungrounded"][:3])
    turns = [json.loads(line) for line in open(row["path"])][1:]
    calls = [c for t in turns for c in (t.get("assistant") or {}).get("tool_calls") or []]
    D = task.brief.deliverable
    name = D["sheets"][0]["name"]
    line = f"{D['design_reference']}:{task.brief.alignment_name}"
    placed = [c["params"] for c in calls if c["name"] == "place_callout"]
    # every note is aimed by station and offset through the referenced line, on the sheet:
    # never at a point worked out by hand
    assert len(placed) >= len(D["callouts"])
    assert all(p["space"] == name and p["alignment"] == line and "target" not in p
               and set(p["target_anchor"]) == {"station", "offset"} for p in placed)
    assert {p["content"] for p in placed} == {c["content"] for c in D["callouts"]}
    # the sheet's level for callouts, and the size of the callouts it already has
    assert {p["layer"] for p in placed} == {D["callout_style"]["layer"]}
    if D["callout_style"]["kept"]:
        assert {p.get("height") for p in placed} == {D["callout_style"]["height"]}
    # the sheet's state came back cut and was not asked for again
    assert [c["name"] for c in calls].count("get_sheet_state") == 1
    note = calls[-1]["params"]["note"]
    assert calls[-1]["name"] == "submit" and note.startswith("Placed ") and "Done" not in note


def test_the_notes_set_is_seeds_of_its_own_on_the_notes_type():
    assert "d1-train-notes" in ts.TRAIN_NAMES
    eval_seeds = {t["seed"] for n in ts.NAMES for t in ts.load(n)["tasks"] if "seed" in t}
    assert not eval_seeds & set(ts.TRAIN_NOTES_SEEDS)
    dials = [ts.notes_dials(i) for i in range(9)]
    assert {d["task_type"] for d in dials} == {bulk.NOTES_TYPE}
    assert {(d["curves"], d["twist"]) for d in dials} == {
        (c, t) for c in ts.CURVES for t in (False, True)}
    assert sum(d["twist"] for d in dials) == 6
