"""The D1 task types: what a task starts with and what it asks for.

A plan sheet is drafted in phases -- layers, linework, pavement edges,
stationing, bearings, callouts, width dimensions, the sheet, the curve table,
the north arrow, the title block -- and a task hands the drafter a document
with some phases done and asks for others (decided 2026-10-10: one piece of
work per task, a few whole sheets from scratch, a few across two sheets, and
the general plan-prep jobs: layers, references, pavement edges and widths).
Each phase produces a *group* of truth items; the verifier grades only the
groups a task asks for (its ``scope``) and renormalises the rubric to 100
over the checks those groups drive.  Phases a task neither gives nor asks
for are simply absent and ungraded (a sheet-setup task has no table to show
yet).

A *basefile* type splits the drawing the way an office does: the model work
lives in a base drawing shipped with the task, the task's own document is the
sheet file, and the job is to attach the base as a reference.

``design`` is the alignment itself: every task but ``create-alignment`` is
handed it (seeded into the document, never drafted), and that one creates it
from the geometry the prompt states.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, FrozenSet, List, Optional, Tuple

#: the drafting phases in reference order, and the truth group each produces
PHASES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("design", ("design",)),
    ("layers", ("layers",)),
    ("linework", ("linework",)),
    ("edges", ("edges",)),
    ("stationing", ("ticks", "stations", "curve_points")),
    ("bearings", ("bearings",)),
    ("callouts", ("callouts",)),
    ("widths", ("widths",)),
    ("reference", ("reference",)),
    ("sheet", ("sheet",)),
    ("table", ("table",)),
    ("north", ("north",)),
    ("title", ("title",)),
    # a real plan sheet's construction callouts (tasks.real, 2026-10-24): notes with
    # leaders on the points they call out, placed on the sheet after everything else
    ("notes", ("notes",)),
)
PHASE_ORDER = [name for name, _ in PHASES]
GROUPS: Tuple[str, ...] = tuple(g for _, gs in PHASES for g in gs)
GROUP_PHASE: Dict[str, str] = {g: name for name, gs in PHASES for g in gs}

#: the phases of a layout sheet: what ``plan-sheet`` draws and ``annotate-sheet`` annotates
LAYOUT_PHASES = ("layers", "linework", "stationing", "bearings", "callouts", "sheet", "table",
                 "north", "title")
#: the model-space phases a base drawing carries
MODEL_PHASES = ("layers", "linework", "edges", "stationing", "bearings", "callouts", "widths")

#: the groups each verifier check draws its items from; a check is in scope
#: when any of them is
LABEL_GROUPS = ("stations", "curve_points", "callouts", "bearings")
CHECK_GROUPS: Dict[str, Tuple[str, ...]] = {
    "D1-00": ("sheet",),
    "D1-01": ("linework",),
    "D1-02": ("ticks",),
    "D1-03": ("stations",),
    "D1-04": ("curve_points", "callouts"),
    "D1-05": ("bearings",),
    "D1-06": ("table",),
    "D1-07": LABEL_GROUPS,
    "D1-08": LABEL_GROUPS + ("table", "north", "sheet", "widths", "notes"),
    # (the "sheet" group joins D1-09 only on a two-sheet layout, whose match line and labels
    # have a level of their own; see verify.check_groups)
    "D1-09": LABEL_GROUPS + ("ticks", "linework", "table", "edges", "widths", "layers", "north"),
    "D1-10": ("title",),
    "D1-11": ("north",),
    "D1-12": ("edges",),
    "D1-13": ("widths",),
    "D1-14": ("reference",),
    "D1-15": ("design",),
    # the verifier's own check (verify.checks.EXTRA_CHECKS), outside the frozen spec v1 list
    "D1-16": ("notes",),
}
#: which spec layer role each group's work is drawn on (D1-09)
GROUP_LAYER_ROLE: Dict[str, str] = {
    "linework": "alignment", "ticks": "ticks", "stations": "labels", "curve_points": "labels",
    "callouts": "labels", "bearings": "labels", "table": "tables", "edges": "edges",
    "widths": "dims", "north": "symbols", "sheet": "match",
}


@dataclass(frozen=True)
class TaskType:
    name: str
    asks: FrozenSet[str]   # groups the task asks for (the verifier's scope)
    given: FrozenSet[str]  # phases already done in the starting document
    summary: str           # one line for people
    basefile: FrozenSet[str] = frozenset()  # phases drafted in a shipped base drawing

    @property
    def start(self) -> str:
        """Where the drafter starts: ``model`` (no sheet yet) or ``sheet``."""
        return "sheet" if "sheet" in self.given else "model"

    @property
    def design_referenced(self) -> bool:
        """The design lives only in the attached base drawing: the task's own
        document neither holds it nor creates it, so every anchored label
        goes through the reference (``BASE:ALIGN-1``)."""
        return "design" not in self.given and "design" not in self.asks

    def solution_phases(self) -> List[str]:
        """Phases the reference solution runs on the starting document."""
        return [p for p, gs in PHASES
                if p not in self.given and p not in self.basefile
                and (p == "layers" or any(g in self.asks for g in gs))]

    def shown(self) -> List[str]:
        """Phases the reference drafts for the finished drawing: the layers,
        the design when it is the task (otherwise it is seeded, not drafted),
        and every phase given, asked for, or carried by the base drawing."""
        return [p for p, gs in PHASES
                if (p == "design" and "design" in self.asks)
                or (p != "design" and (p == "layers" or p in self.given or p in self.basefile
                                       or any(g in self.asks for g in gs)))]


def _type(name, asks, given, summary, basefile=(), owns_design=True) -> TaskType:
    given = set(given)
    if "design" not in asks and owns_design:
        given.add("design")  # the alignment is handed over unless creating it is the task
    return TaskType(name, frozenset(asks), frozenset(given), summary, frozenset(basefile))


def _layout_but(*phases) -> List[str]:
    return [p for p in LAYOUT_PHASES if p not in phases]


LAYOUT_GROUPS = tuple(g for p, gs in PHASES if p in LAYOUT_PHASES for g in gs if g != "layers")
#: groups an agent may add to the design: creating these is the task, not tampering
DESIGN_GROUPS = ("design",)
#: a mark a truth's scope may carry beside its groups (the revision dial's base-drawing
#: flavour, ``tasks.revise.BASE_KINDS``, 2026-11-13): the design the task asks the drafter to
#: change lives in the base drawing the sheet file references, so the design (D1-15), the
#: centerline drawn from it (D1-01) and the pavement edges (D1-12) are graded there, read
#: through the reference.  No group, so no check is in play for it; a truth without it is
#: graded as it always was.  ``eval.tools`` reads it too: with the revision mark it puts
#: ``open_document`` and ``reload_references`` on the drafter's tool list
BASE_SCOPE = "base"

TASK_TYPES: Dict[str, TaskType] = {t.name: t for t in (
    # -- the layout sheet, one phase at a time
    _type("draw-alignment", ["linework"], ["layers"],
          "draw the centerline in the model from the design"),
    _type("stationing", ["ticks", "stations", "curve_points"], _layout_but("stationing"),
          "station the drawn alignment: ticks, station labels, BC/EC"),
    _type("curve-callouts", ["callouts"], _layout_but("callouts"),
          "number the curves at their midpoints"),
    _type("bearings", ["bearings"], _layout_but("bearings"),
          "label the bearing of every tangent"),
    _type("curve-table", ["table"], _layout_but("table"),
          "add the curve data table to the sheet(s)"),
    _type("title-block", ["title", "north"], _layout_but("title", "north"),
          "fill the title block(s) and place the north arrow(s)"),
    _type("sheet-setup", ["sheet"], ["layers", "linework", "stationing", "bearings", "callouts"],
          "lay out the annotated model on plan sheet(s)"),
    _type("annotate-sheet", [g for g in LAYOUT_GROUPS if g not in ("linework", "sheet")],
          ["layers", "linework", "sheet"], "annotate an empty, set-up sheet from scratch"),
    _type("plan-sheet", list(LAYOUT_GROUPS), [], "draft the whole plan sheet from the design"),
    # -- general plan prep
    _type("layer-setup", ["layers"], [], "create the office's standard layer set"),
    _type("pavement-edges", ["edges"], LAYOUT_PHASES,
          "draw the edges of pavement at the typical section's width"),
    _type("pavement-widths", ["widths"], LAYOUT_PHASES + ("edges",),
          "dimension the pavement width across each tangent"),
    _type("pavement", ["edges", "widths"], LAYOUT_PHASES,
          "draw the pavement edges and dimension the width on each tangent"),
    _type("attach-reference", ["reference"], ["layers", "sheet"],
          "attach the base drawing to the sheet file as a reference",
          basefile=["linework", "edges", "stationing", "bearings", "callouts"]),
    # -- the sheet file annotates the base drawing it references: the design is in the base
    # only, and every label anchors through the reference (decided 2026-10-11, so the
    # benchmark's credit route is the one the Tier 3 probes use)
    _type("annotate-base", ["ticks", "stations", "curve_points", "bearings", "callouts", "table"],
          ["layers", "reference", "sheet"],
          "letter the alignment data of the referenced base drawing on the set-up sheet(s)",
          basefile=["linework", "edges"], owns_design=False),
    # -- design input
    _type("create-alignment", ["design", "linework"], ["layers"],
          "create the alignment from the PIs, radii and stationing the prompt gives, then draw it"),
)}

#: the harder seeded types (decided 2026-11-03, Robert: "build out harder versions of real
#: and tests"): whole-sheet jobs only, which ``d1-test-hard`` draws at three to five curves
#: on two or three sheets with a station equation.  They are kept out of ``TASK_TYPES`` so
#: the seeded sets' type cycle (``eval.taskset.SEEDED_TYPES``) and so their task ids stay as
#: they are; ``task_type`` finds them all the same.
HARD_TASK_TYPES: Dict[str, TaskType] = {t.name: t for t in (
    _type("plan-sheet-pavement", list(LAYOUT_GROUPS) + ["edges", "widths"], [],
          "draft the whole plan sheet from the design, with the pavement edges and a width "
          "dimension across each tangent"),
    _type("create-plan-sheet", ["design"] + list(LAYOUT_GROUPS), [],
          "create the alignment from the geometry the prompt states, then draft the whole plan "
          "sheet"),
    # the office route from nothing: the sheet file references the base drawing that holds
    # the design and its linework, and has no sheet yet
    _type("base-plan-sheet", [g for g in LAYOUT_GROUPS if g != "linework"],
          ["layers", "reference"],
          "lay out and letter plan sheets in a sheet file whose design lives in the attached base "
          "drawing", basefile=["linework", "edges"], owns_design=False),
)}

#: what a task's ``asks`` and its truth's scope carry, beside the groups, when the sheet
#: breaks are the drafter's to choose (``tasks.breaks``).  No group and no phase: the D1
#: checks never read it, it only sends the truth to ``verify.breaks``
OPEN_BREAKS = "breaks"

#: the training-only seeded types (2026-11-13, training plan section 6 decision 8): a whole
#: plan sheet job whose prompt gives the line, the scale and the first sheet's number and
#: leaves the number of sheets and the stations they break at to the drafter, which is what
#: the ``p05`` pilots ask and no held-out seeded task does.  A registry of its own: kept out
#: of ``TASK_TYPES`` and ``HARD_TASK_TYPES`` so the seeded sets' type cycles
#: (``eval.taskset.SEEDED_TYPES``, ``HARD_SEEDED_TYPES``) and so every held-out task id
#: stay as they are, and out of the frozen spec's ``task_types``; ``task_type`` finds it
TRAIN_TASK_TYPES: Dict[str, TaskType] = {t.name: t for t in (
    _type("plan-sheet-breaks", list(LAYOUT_GROUPS) + [OPEN_BREAKS], [],
          "draft the plan sheets from the design at the scale given, the number of sheets and "
          "the breaks between them left to the drafter"),
    # one piece of a line's lettering on a finished sheet whose design lives in the attached
    # base drawing (2026-11-25, Robert: "Go with 1"): the seeded counterparts of
    # ``real-stationing``, ``real-bearings`` and ``real-callouts``, which no seeded type was.
    # The sheet, its north arrow and title block and the rest of the line's lettering are
    # handed over, so every label anchors through the reference.  The bulk dial
    # (``tasks.bulk``) draws on them
    _type("base-stationing", ["ticks", "stations", "curve_points"],
          ["layers", "reference", "sheet", "bearings", "callouts", "table", "north", "title"],
          "station the alignment of the referenced base drawing on a finished sheet",
          basefile=["linework", "edges"], owns_design=False),
    _type("base-bearings", ["bearings"],
          ["layers", "reference", "sheet", "stationing", "callouts", "table", "north", "title"],
          "label the tangent bearings of the referenced base drawing's alignment on a finished "
          "sheet", basefile=["linework", "edges"], owns_design=False),
    _type("base-callouts", ["callouts"],
          ["layers", "reference", "sheet", "stationing", "bearings", "table", "north", "title"],
          "number the curves of the referenced base drawing's alignment on a finished sheet",
          basefile=["linework", "edges"], owns_design=False),
    # a finished sheet's construction notes (2026-12-01, FIX_PLAN.md Stage 3 item 1): the seeded
    # counterpart of ``real-construction-callouts``, which no seeded type was.  The sheet is
    # finished, its line living in the attached base drawing, and carries callouts already;
    # the task hands over a spread of notes, each with the station and offset its leader
    # points at.  Only the bulk dial makes one (``tasks.bulk.NOTES_TYPE``)
    _type("base-notes", ["notes"],
          ["layers", "reference", "sheet", "stationing", "bearings", "callouts", "table", "north",
           "title"],
          "place a finished sheet's construction callouts, each note with its leader on the "
          "point it calls out on the referenced base drawing's alignment",
          basefile=["linework", "edges"], owns_design=False),
    # the rest of a line's lettering jobs at a real sheet's size (2026-12-01, FIX_PLAN.md
    # Stage 3 item 2): the seeded counterparts of ``real-alignment-data`` and
    # ``real-curve-table``.  The sheet is finished but for the work asked: border, title
    # block, north arrow and the paper's furniture are there
    _type("base-alignment-data", ["ticks", "stations", "curve_points", "bearings", "callouts",
                                  "table"],
          ["layers", "reference", "sheet", "north", "title"],
          "letter all the alignment data of the referenced base drawing's alignment on a "
          "finished sheet", basefile=["linework", "edges"], owns_design=False),
    _type("base-curve-table", ["table"],
          ["layers", "reference", "sheet", "stationing", "bearings", "callouts", "north",
           "title"],
          "add the curve data table of the referenced base drawing's alignment to a finished "
          "sheet", basefile=["linework", "edges"], owns_design=False),
    # ... and of ``real-title-block``: the title block of a finished sheet on an agency's
    # border, the fields a drafter fills given under the border's own names and the rest of
    # the block (the seal, the plot stamp, the revisions) lettered already
    _type("base-title-block", ["title"],
          ["layers", "reference", "sheet", "stationing", "bearings", "callouts", "table",
           "north"],
          "fill in the title block of a finished sheet on an agency's border",
          basefile=["linework", "edges"], owns_design=False),
    # ... and of ``real-annotate-sheet``: the sheet set up on its border and blank, the
    # base files attached at a real project's size, and everything on the sheet to do
    _type("base-annotate-sheet", ["ticks", "stations", "curve_points", "bearings", "callouts",
                                  "table", "north", "title"],
          ["layers", "reference", "sheet"],
          "annotate a blank, set-up sheet from scratch: the referenced base drawing's "
          "alignment, the curve table, the north arrow and the title block",
          basefile=["linework", "edges"], owns_design=False),
    # ... and of ``real-sheet-setup``: the sheet file has its base files attached and the
    # line lettered in the model, and no sheet yet.  (The counterpart of ``real-plan-sheet``
    # is ``base-plan-sheet`` of ``HARD_TASK_TYPES``, which the bulk dial fits on one sheet)
    _type("base-sheet-setup", ["sheet"],
          ["layers", "reference", "stationing", "bearings", "callouts"],
          "lay out a plan sheet on the lettered model of a sheet file whose design lives in "
          "the attached base drawing", basefile=["linework", "edges"], owns_design=False),
    # ... and of ``real-attach-reference``: the sheet is finished, lettering and all, but
    # its base drawings (the design's and the survey's, two to four files) are not attached
    _type("base-attach-reference", ["reference"],
          ["layers", "sheet", "stationing", "bearings", "callouts", "table", "north", "title"],
          "attach a finished sheet file's base drawings as references",
          basefile=["linework", "edges"], owns_design=False),
    # ... and of ``real-draw-alignment``: the task's own document is the project's design
    # file (two lines in its design, the shoulders, slopes and drainage drawn, the survey's
    # files attached), and one line's centerline is not drawn yet
    _type("base-draw-alignment", ["linework"], ["layers", "reference", "edges"],
          "draw one alignment of a project's design file, the file at a real one's size"),
)}
#: the training-only types that letter one piece of a referenced line (``tasks.bulk``)
BASE_LETTER_TYPES: Tuple[str, ...] = ("base-stationing", "base-bearings", "base-callouts")

DEFAULT_TYPE = "plan-sheet"

#: phases a real plan sheet supplies (its base files, sheet, north arrow and title block)
REAL_SHEET_PHASES = ("layers", "linework", "reference", "sheet", "north", "title")


def _real(name, asks, given_annotation, summary) -> TaskType:
    return _type(name, asks, list(REAL_SHEET_PHASES) + list(given_annotation), summary,
                 owns_design=False)


#: tasks on the redrafted example plan sheets (``tasks.real``, decided 2026-10-13: the
#: benchmark's sheets come from real plan sets, not only the seeded generator).  The sheet
#: file references the real base files, so the design is referenced, never owned, and the
#: labels anchor through the reference (``AA01:TB1``); one alignment is lettered per task.
REAL_TASK_TYPES: Dict[str, TaskType] = {t.name: t for t in (
    _real("real-stationing", ["ticks", "stations", "curve_points"],
          ["bearings", "callouts", "table"],
          "station one alignment of a real plan sheet: ticks, station numbers, BC/EC"),
    _real("real-bearings", ["bearings"], ["stationing", "callouts", "table"],
          "label the tangent bearings of one alignment of a real plan sheet"),
    _real("real-callouts", ["callouts"], ["stationing", "bearings", "table"],
          "number the curves of one alignment of a real plan sheet"),
    _real("real-curve-table", ["table"], ["stationing", "bearings", "callouts"],
          "add one alignment's curve data table to a real plan sheet"),
    _real("real-alignment-data", ["ticks", "stations", "curve_points", "bearings", "callouts",
                                  "table"], [],
          "letter all the alignment data of one alignment on a real plan sheet"),
    # -- the rest of a sheet's jobs on the same real sets (decided 2026-10-13, Robert:
    # "convert"): drawing an alignment in its base file, re-attaching a sheet's base
    # files, its title block, and laying out or annotating a sheet from scratch
    _type("real-draw-alignment", ["linework"], ["layers"],
          "draw one alignment of a real plan set in its alignment base file"),
    _type("real-attach-reference", ["reference"],
          ["layers", "linework", "sheet", "north", "title", "stationing", "bearings",
           "callouts", "table"],
          "attach a real sheet file's base files as references", owns_design=False),
    _type("real-title-block", ["title"],
          ["layers", "linework", "reference", "sheet", "north", "stationing", "bearings",
           "callouts", "table"],
          "fill in a real sheet's title block", owns_design=False),
    _type("real-sheet-setup", ["sheet"],
          ["layers", "linework", "reference", "stationing", "bearings", "callouts"],
          "lay out a real sheet: its border and a viewport on the annotated model",
          owns_design=False),
    _type("real-annotate-sheet", ["ticks", "stations", "curve_points", "bearings", "callouts",
                                  "table", "north", "title"],
          ["layers", "linework", "reference", "sheet"],
          "annotate a blank real sheet from scratch: one alignment, table, north arrow, title",
          owns_design=False),
    _type("real-plan-sheet", ["sheet", "ticks", "stations", "curve_points", "bearings",
                              "callouts", "table", "north", "title"],
          ["layers", "linework", "reference"],
          "draft a real plan sheet from the base files: sheet, viewport, annotation",
          owns_design=False),
    # -- the sheet's construction callouts (decided 2026-10-24, Robert: "build
    # real-construction-callouts first"): the published notes taken off the sheet and
    # handed back as text with a station and offset each; the drafter places them as
    # callouts whose leader tips land on those points
    _type("real-construction-callouts", ["notes"],
          ["layers", "linework", "reference", "sheet", "north", "title", "stationing",
           "bearings", "callouts", "table"],
          "place a real plan sheet's construction callouts: each note with its leader on the "
          "point it calls out", owns_design=False),
)}


#: the whole job on a real sheet (decided 2026-11-03, Robert: "build out harder versions of
#: real and tests"): the sheet drafted or annotated from scratch with its construction
#: callouts too, every group of a sheet's work in one task.  The ``job`` question group; the
#: ``d1-real-hard`` set draws them (eval/taskset.py).  Kept out of ``REAL_TASK_TYPES`` so the
#: real catalogue, ``d1-real`` and ``d1-real-dev`` stay as they are; ``task_type`` finds them.
REAL_JOB_TYPES: Dict[str, TaskType] = {t.name: t for t in (
    _type("real-sheet-job", ["sheet", "ticks", "stations", "curve_points", "bearings",
                             "callouts", "table", "north", "title", "notes"],
          ["layers", "linework", "reference"],
          "draft a real plan sheet from its base files, its construction callouts included",
          owns_design=False),
    _type("real-annotate-job", ["ticks", "stations", "curve_points", "bearings", "callouts",
                                "table", "north", "title", "notes"],
          ["layers", "linework", "reference", "sheet"],
          "annotate a blank real sheet from scratch, its construction callouts included",
          owns_design=False),
)}


#: the real-sheet types by question type (decided 2026-10-24, Robert: "make sure real
#: sheets are separated similar to the probes for question type"), the way the probe
#: board's TIERS split the probes (runners/leaderboard.py): a key, a name, the types.
#: ``d1-real`` draws the same number of tasks from every group that has types, and the
#: real board shows a column per group beside the blended score (eval/taskset.py,
#: eval/report.py).  Reading and QA stay with the pilots (eval/probe_tasks.py).
REAL_GROUPS: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = (
    # drawing the linework itself; later create-alignment and construction limits
    ("draft", "draft linework", ("real-draw-alignment",)),
    # lettering one alignment's data: stationing, bearings, curve numbers, the table
    ("letter", "letter alignment data", ("real-stationing", "real-bearings", "real-callouts",
                                         "real-curve-table", "real-alignment-data")),
    # producing the sheet: references, title block, viewport, a sheet from scratch
    ("sheet", "produce the sheet", ("real-attach-reference", "real-title-block",
                                    "real-sheet-setup", "real-annotate-sheet",
                                    "real-plan-sheet")),
    # the sheet's notes and dimensions; later plus-station notes and match lines (the
    # edge-break station-and-offset callouts and their width dimensions were scrapped
    # by Robert on 2026-10-27)
    ("notes", "notes and dimensions", ("real-construction-callouts",)),
    # a composite "complete this layout" task across the groups (REAL_JOB_TYPES, built
    # 2026-11-03), on its own set and board, d1-real-hard; d1-real draws no job
    ("job", "the whole job", tuple(REAL_JOB_TYPES)),
)
#: the groups ``d1-real`` draws its quota from: every one but the whole job
D1_REAL_GROUPS: Tuple[str, ...] = ("draft", "letter", "sheet", "notes")
REAL_GROUP_OF: Dict[str, str] = {ty: key for key, _, types in REAL_GROUPS for ty in types}
REAL_GROUP_NAMES: Dict[str, str] = {key: name for key, name, _ in REAL_GROUPS}
REAL_GROUP_ORDER: Tuple[str, ...] = tuple(key for key, _, _ in REAL_GROUPS)


def real_group(name: str) -> str:
    """The question group of real task type ``name`` (``REAL_GROUPS``).  A
    real type without a group is a mistake to fix in ``REAL_GROUPS``, not a
    case to carry, so it raises."""
    try:
        return REAL_GROUP_OF[name]
    except KeyError:
        raise ValueError(f"real task type {name!r} has no question group; add it to "
                         "tasks.types.REAL_GROUPS") from None


def task_type(name: str) -> TaskType:
    try:
        return TASK_TYPES[name]
    except KeyError:
        pass
    try:
        return REAL_TASK_TYPES[name]
    except KeyError:
        pass
    for extra in (HARD_TASK_TYPES, REAL_JOB_TYPES, TRAIN_TASK_TYPES):
        if name in extra:
            return extra[name]
    raise ValueError(f"unknown task type {name!r}; types: "
                     f"{', '.join(list(TASK_TYPES) + list(REAL_TASK_TYPES) + list(HARD_TASK_TYPES) + list(REAL_JOB_TYPES) + list(TRAIN_TASK_TYPES))}")


def checks_in_scope(scope, check_ids, check_groups: Optional[Dict[str, Tuple[str, ...]]] = None
                    ) -> List[str]:
    """The check ids whose groups intersect ``scope`` (all of them for an
    empty scope, which is how a truth without one reads).  ``check_groups``
    overrides ``CHECK_GROUPS`` (the verifier adds the match level to D1-09 on
    a two-sheet layout)."""
    groups = CHECK_GROUPS if check_groups is None else check_groups
    scope = set(scope or GROUPS)
    return [c for c in check_ids if any(g in scope for g in groups.get(c, ()))]


__all__ = ["PHASES", "PHASE_ORDER", "GROUPS", "GROUP_PHASE", "LAYOUT_PHASES", "LAYOUT_GROUPS",
           "DESIGN_GROUPS", "BASE_SCOPE",
           "MODEL_PHASES", "LABEL_GROUPS", "CHECK_GROUPS", "GROUP_LAYER_ROLE", "TaskType",
           "TASK_TYPES", "REAL_TASK_TYPES", "HARD_TASK_TYPES", "REAL_JOB_TYPES", "REAL_SHEET_PHASES",
           "TRAIN_TASK_TYPES", "OPEN_BREAKS", "BASE_LETTER_TYPES",
           "DEFAULT_TYPE", "task_type",
           "REAL_GROUPS", "D1_REAL_GROUPS", "REAL_GROUP_OF", "REAL_GROUP_NAMES", "REAL_GROUP_ORDER",
           "real_group",
           "checks_in_scope"]
