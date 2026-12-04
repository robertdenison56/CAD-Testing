"""The layout-sheet style of the bulk dial (``tasks.layoutsheet``, ``bulk="layout"``).

Robert, 2026-12-03, on the varied copies of two real sheets: "still too similar, use different
pavement edges etc. focus on layout sheets for now"; every redrafted layout sheet is an eval
sheet, so he chose sheets drawn new.  Of the first three (a two-lane road each) he said "Not
yet" and asked for different road types and more detail on each sheet.  What is held here: a
layout task is a task (it starts at 0 and its reference scores 100), a seed draws one sheet,
seeds draw different kinds of road, each kind is made of what it should be, what stands round
the road is shown whole, and the plain bulked task is as it was.
"""
import json

import pytest

from roaddraft.core.geometry import ViewportTransform
from roaddraft.design.horizontal import Alignment
from roaddraft.tasks import bulk, layoutsheet
from roaddraft.tasks.generator import generate_task
from roaddraft.tasks.reference import reference_solution, session_for_task
from roaddraft.verify import verify

#: a seed of each kind of road and what joins it (the kind is the seed's, whatever the task)
SEEDS = {("rural", None): 41005, ("rural", "cross"): 41002, ("rural", "frontage"): 41026,
         ("divided", "ramp"): 41008, ("divided", "cross"): 41001, ("divided", "frontage"): 41027,
         ("urban", None): 41010, ("urban", "cross"): 41006}
SEED = SEEDS[("divided", "ramp")]


def _task(seed=SEED, ttype="base-notes", curves=2, twist=True):
    return generate_task(seed, curves=curves, task_type=ttype, twist=twist, bulk="layout")


def _plan(task):
    return task.brief.deliverable["bulk"]["layout"]


@pytest.fixture(scope="module")
def task():
    return _task()


@pytest.fixture(scope="module")
def tasks():
    """One finished-but-for-its-table sheet of each kind."""
    return {key: _task(seed, "base-curve-table") for key, seed in SEEDS.items()}


def test_a_layout_sheet_is_a_task(task):
    D = task.brief.deliverable
    assert D["bulk"]["style"] == "layout" and _plan(task)["version"] == layoutsheet.LAYOUT_VERSION
    sh = D["sheets"][0]
    assert sh["name"].startswith("L-") and sh["template"] == "caltrans"
    session = session_for_task(task)
    assert verify(session.doc, task.truth).effective_score == 0.0
    reference_solution(task, session)
    assert verify(session.doc, task.truth).effective_score == 100.0


def test_a_seed_draws_one_sheet(task):
    again = _task()
    assert again.task_id == task.task_id
    assert json.dumps(again.baseline, sort_keys=True) == json.dumps(task.baseline, sort_keys=True)
    assert json.dumps(again.files, sort_keys=True) == json.dumps(task.files, sort_keys=True)


def test_seeds_draw_different_kinds_of_road(tasks):
    """The point of the style: not the same road bent another way."""
    for (kind, feature), t in tasks.items():
        assert (_plan(t)["kind"], _plan(t)["feature"]) == (kind, feature)
    assert {k for k, _f in tasks} == set(layoutsheet.KINDS)
    made = {json.dumps({k: [(s["kind"], s["w"]) for s in side["strips"]] for k, side in _plan(t)["sides"].items()})
            for t in tasks.values()}
    assert len(made) == len(tasks)


def test_each_kind_is_made_of_what_it_should_be(tasks):
    for (kind, feature), t in tasks.items():
        p = _plan(t)
        for side in p["sides"].values():
            kinds = [s["kind"] for s in side["strips"]]
            if kind == "urban":
                assert kinds[-1] == "walk" and side["fence"] is None and side["catch"] is None
            else:
                assert kinds[-1] == "shoulder"
            assert kinds[:2] == ["lane", "lane"] if kind == "divided" else True
            # a line a side road opens is never inside one that runs through
            through = [s["through"] for s in side["strips"]]
            assert through == sorted(through, reverse=True)
        assert (p["median"] is not None) == (kind == "divided")
        assert (p["ramp"] is not None) == (feature == "ramp")
        assert (p["frontage"] is not None) == (feature == "frontage")
        assert any(st["major"] and st["side"] == "both" for st in p["streets"]) == (feature == "cross")
        if kind == "urban":
            assert p["streets"] and not p["culverts"] and not p["osds"]


def test_the_base_files_carry_the_road_and_what_stands_round_it(tasks):
    for t in tasks.values():
        D, p = t.brief.deliverable, _plan(t)
        design, topo = t.files[D["basefile"]], t.files[D["references"][0]["file"]]
        assert len(D["references"]) == 1
        on = lambda content: {e["layer"] for e in content["model"]["entities"].values()}
        assert {"V-ROAD-EDGE", "V-ROW"} <= on(design)
        assert not on(topo) & on(design)
        assert ("E-BLDG" in on(topo)) == bool(p["buildings"])
        assert ("E-UTIL" in on(topo)) == bool(p["lines"] or p["poles"])
        assert ("V-STRM" in on(design)) == bool(p["drains"] or p["osds"])
        assert not any(e["type"] == "text" for f in (design, topo) for e in f["model"]["entities"].values())


def test_what_stands_round_the_road_is_shown_whole(tasks):
    """Nothing is put outside the view, or under the border's title block."""
    for t in tasks.values():
        D, p = t.brief.deliverable, _plan(t)
        vp = D["sheets"][0]["viewport"]
        view = ViewportTransform(vp["center_paper"], vp["model_center"], vp["feet_per_inch"],
                                 vp.get("rotation_deg", 0.0))
        (cx, cy), w, h = vp["center_paper"], vp["width_in"], vp["height_in"]
        align = Alignment.from_dict(t.brief.design["alignments"][t.brief.alignment_name])
        block = bulk._border("caltrans", 34.0, 22.0, vp)["blocked"]
        for o in p["buildings"]:
            sign = -1.0 if o["side"] == "L" else 1.0
            for pt in layoutsheet._rect(align, o["d"], sign * o["off"], o["len"], o["depth"], o["notch"]):
                x, y = view.to_paper(pt)
                assert abs(x - cx) < w / 2.0 and abs(y - cy) < h / 2.0
                assert not any(b[0] < x < b[2] and b[1] < y < b[3] for b in block)
            # ... and beyond the right of way
            assert o["off"] > layoutsheet._row(p, o["side"])(o["d"])


def test_the_paper_is_lettered_as_a_layout_sheet(tasks):
    for t in tasks.values():
        session = session_for_task(t)
        D, p = t.brief.deliverable, _plan(t)
        sheet = session.doc.sheet_by_ref(D["sheets"][0]["name"])
        texts = [e.content for e in sheet.entities.values() if getattr(e, "content", None)
                 and e.layer == "S-ANNO-NOTE"]
        assert "NOTE:" in texts and "R/W" in texts
        assert any(x.endswith("’") for x in texts)                      # widths
        assert f"MATCH LINE ({p['before']})" in texts and f"MATCH LINE ({p['after']})" in texts
        assert f"ROUTE {p['route']}" in texts
        assert {st["name"] for st in p["streets"]} <= set(texts)
        # none of the plain dial's furniture
        assert not {e.layer for e in sheet.entities.values()} & {row[0] for row in bulk.PAPER_LAYERS}
        assert sheet.title_block_fields["sheet_title"] == "LAYOUT"
        # ... and its construction notes stand on it, as given
        assert sum(1 for e in sheet.entities.values() if e.layer == layoutsheet.CALLOUT_LAYER) >= 3


def test_a_note_stands_on_its_own_side_of_the_road(task):
    """No leader crosses the roadway (``layoutsheet.NOTE_PLACES``)."""
    D = task.brief.deliverable
    session = session_for_task(task)
    view = session.doc.sheet_by_ref(D["sheets"][0]["name"]).viewports[0].transform()
    align = Alignment.from_dict(task.brief.design["alignments"][task.brief.alignment_name])
    rows = [r for r in D["callouts"] if abs(r["offset"]) > 1.0]
    assert len(D["callouts"]) >= 3 and rows
    for row in rows:
        at = align.xy_to_station(view.to_model(row["position"]))
        assert (at["offset"] > 0) == (row["offset"] > 0), row["content"]


@pytest.mark.parametrize("ttype", ["base-stationing", "base-alignment-data", "base-title-block",
                                   "base-annotate-sheet", "base-plan-sheet",
                                   "base-attach-reference", "base-draw-alignment"])
def test_the_other_bulked_types_take_a_layout_sheet(ttype):
    from roaddraft.tasks.types import task_type
    task = _task(SEEDS[("urban", "cross")], ttype, curves=1, twist="sheet" in task_type(ttype).shown())
    assert task.brief.deliverable["bulk"]["style"] == "layout"


def test_the_plain_bulked_task_is_as_it_was():
    """The style is a dial of its own: a task bulked the first way keeps its id."""
    manifest = json.load(open("benchmarks/tasksets/d1-train-notes.json"))
    entry = manifest["tasks"][0]
    task = generate_task(entry["seed"], curves=entry["curves"], task_type=entry["task_type"],
                         twist=entry.get("twist", False), bulk=True)
    assert task.task_id == entry["task_id"]
    assert "style" not in task.brief.deliverable["bulk"]
