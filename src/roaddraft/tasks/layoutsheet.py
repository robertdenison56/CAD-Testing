"""A seeded sheet drawn as a Caltrans layout sheet (2026-12-03).

Robert, 2026-12-03, on the varied copies of two real sheets (``examples/ppm_redraft/vary.py``):
"still too similar, use different pavement edges etc. focus on layout sheets for now".  Every
redrafted layout sheet is in an eval set (ten Caltrans Route 65 sheets and one Federal Lands
sheet: eight in ``d1-real``, two in ``d1-real-dev``), so a varied copy of one cannot train
without giving the sheet away.  Asked which way to go, he chose "Generate new ones": layout
sheets drawn new, in the style of the real ones, each a road of its own.  Of the first three
(a two-lane road each, ``layout-v1``) he said "Not yet", and asked for two things: different
road types, and more detail on each sheet.  This is ``layout-v2``.

This is the bulk dial's second style (``tasks.bulk``, ``bulk="layout"``).  Where the first
gives a seeded sheet a real sheet's *size* (survey bases, schedules, legends), this one gives
it a layout sheet's *content*.  A seed draws:

- *a kind of road* (``KINDS``): a two-lane rural highway with shoulders; a four-lane divided
  highway, the line down its median; or an urban street, four lanes between curbs with
  parking or bicycle lanes, planters and sidewalks.  Each side is made of ``strips`` from
  the generator's own edge of pavement out, each a width along the line: so a lane is added,
  dropped, let out into a pocket over a taper, or a shoulder or sidewalk changes width;
- *what joins it* (``FEATURES``): a road across with turn pockets through it, large returns
  and corner islands; a ramp leaving or joining a divided highway past a gore; a frontage
  road beside it; and side roads and driveways, each with returns and a right of way of its
  own;
- *the right of way* each side, with jogs, a fence marked along a stretch of it, an existing
  fence to be removed, railing, dike, the line where the new slope catches the ground;
- *drainage*: inlets at the curb with their laterals and trunk, overside drains down a fill,
  pipes under the road;
- *the existing ground* in a base file of its own, dropped out: the old pavement or curb, a
  ditch, buildings, trees, an orchard, a pole line, buried utilities and their manholes,
  roadside signs;
- *the sheet's lettering, on the paper* as a redrafted sheet carries it: the width of every
  lane, shoulder and sidewalk between its lines, the plus station where each taper begins
  and ends, the route and the line's name, the direction of travel each side with its
  arrow, every road's name, R/W, F or C on the catch line, a letter on each utility, a note
  block, and a match line at each end;
- *construction notes* with leaders, each on the thing it calls out and on its own side of
  the road.

Names are the redraft's own: the design's base drawing is ``AA01`` with levels ``V-ROAD``,
``V-ROAD-EDGE``, ``V-ROW``; the existing ground is ``BB01`` with ``E-TOPO``; the paper's
levels are ``S-ANNO-NOTE``, ``S-ANNO-CALL``, ``S-ANNO-MTCH``, ``S-ANNO-SYMB``; the sheet is
``L-n`` on the Caltrans border.  Nothing is taken from an eval sheet but those names, the
lettering's heights, the standard wording of a layout sheet's notes and the kinds of thing
one shows, all read on the two practice sheets; no test-set sheet was read, and no sheet's
geometry is used.

``plan`` is the road's make-up for a seed and ``detail`` what stands round it once the view
is known; both are kept in the task's deliverable (so in the task's id).  ``draw_design``
and ``draw_topo`` draw the two base files from it; ``letter`` puts the lettering on the
paper, each piece where it stands clear of the line's own labels; ``note_rows`` are its
construction notes, for ``tasks.bulk`` to place.
"""
from __future__ import annotations

import math
import random
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from roaddraft.design.horizontal import Alignment

LAYOUT_VERSION = "layout-v2"
#: the kinds of road a layout sheet shows, and what may join each
KINDS = ("rural", "divided", "urban")
FEATURES = {"rural": (None, None, "cross", "cross", "frontage"),
            "divided": (None, "ramp", "ramp", "frontage", "cross"),
            "urban": (None, None, "cross", "cross")}
#: the levels a redrafted Caltrans design base carries (``examples/ppm_redraft``)
DESIGN_LAYERS = (
    ("V-ROAD", "black", "continuous", 0.25, "Proposed roadway features"),
    ("V-ROAD-THIN", "black", "continuous", 0.13, "Edges of traveled way, minor lines"),
    ("V-ROAD-EDGE", "black", "continuous", 0.35, "Edges of shoulder and structure, heavy"),
    ("V-ROW", "black", "continuous", 0.35, "Right of way"),
    ("V-STRM", "black", "continuous", 0.18, "Drainage systems"),
)
#: ... and its base of existing ground
TOPO_LAYERS = (
    ("E-TOPO", "gray", "dot", 0.13, "Existing topography (dropped out)"),
    ("E-TOPO-SYMB", "gray", "continuous", 0.13,
     "Existing features drawn solid: fence marks, symbols"),
    ("E-BLDG", "gray", "continuous", 0.18, "Existing buildings"),
    ("E-UTIL", "gray", "dashed", 0.13, "Existing utilities"),
)
#: ... and its sheet file
PAPER_LAYERS = (
    ("S-ANNO-NOTE", "black", "continuous", 0.25, "Sheet lettering"),
    ("S-ANNO-CALL", "black", "continuous", 0.18, "Callouts"),
    ("S-ANNO-MTCH", "black", "continuous", 0.5, "Match lines"),
    ("S-ANNO-SYMB", "black", "continuous", 0.25, "Sheet symbols"),
)
CALLOUT_LAYER = "S-ANNO-CALL"
#: paper kept between one piece of a layout's lettering and the next, and between one of
#: its construction notes and any other lettering (a line's height: two notes closer than
#: that read as one)
GAP_IN = 0.06
NOTE_GAP_IN = 0.15
#: how far past the right of way a side road is drawn, and how far its own right of way
#: stands off its edge
STUB_PAST_FT = 70.0
STUB_ROW_FT = 12.0
#: the heights a Caltrans layout sheet letters at (paper inches)
TEXT_IN = 0.14
TITLE_IN = 0.175
SHOULDERS_FT = {"rural": (2.0, 4.0, 5.0, 8.0, 10.0), "divided": (8.0, 10.0)}
ADDED_FT = (12.0, 12.0, 11.0, 10.0)
TAPERS_FT = (120.0, 150.0, 180.0, 240.0, 300.0)
#: how a lane is added beside the through lanes, by kind (None: it is not)
AUX = {"rural": (None, None, "pocket", "pocket", "add", "drop", "full"),
       "divided": (None, None, None, "pocket", "add", "drop")}
GUARDS = (("MBGR", 1.5), ("AC DIKE (TYPE E)", 0.0), ("CONCRETE BARRIER (TYPE 60)", 1.0),
          ("AC DIKE (TYPE A)", 0.0), ("MIDWEST GUARDRAIL SYSTEM", 1.5))
FENCES = ("FENCE (TYPE CL-6)", "FENCE (TYPE BW)", "FENCE (TYPE WM)", "CHAIN LINK FENCE (TYPE CL-4)")
BARRIERS = (None, "CONCRETE BARRIER (TYPE 60M)", "THRIE BEAM BARRIER")
ROUTES = (12, 16, 20, 29, 36, 41, 49, 70, 88, 89, 99, 108, 116, 128, 132, 140, 152, 162, 191, 299)
ROADS = ("OAK", "MILL", "RANCH", "QUARRY", "ORCHARD", "CANAL", "SCHOOL", "DEPOT", "VALLEY VIEW",
         "CEDAR", "LINCOLN", "HARRIS", "WALNUT", "FERRY", "SUMMIT", "CREEK", "MAPLE", "GRANGE",
         "FOOTHILL", "ALDER", "MISSION", "PIONEER", "LAUREL", "BRIDGE")
NOTES = (("FOR ACCURATE RIGHT OF WAY DATA, CONTACT", "RIGHT OF WAY ENGINEERING AT THE DISTRICT OFFICE."),
         ("FOR COMPLETE RIGHT OF WAY AND ACCURATE ACCESS DATA,", "SEE RIGHT OF WAY RECORD MAPS AT THE DISTRICT OFFICE."),
         ("EXACT LIMITS OF PAVEMENT REMOVAL", "SHALL BE DETERMINED BY THE ENGINEER."),
         ("LOCATIONS OF EXISTING UTILITIES ARE APPROXIMATE.", "VERIFY IN THE FIELD BEFORE EXCAVATING."))
SIDES = (("L", -1.0), ("R", 1.0))
CORNERS = ("L-", "L+", "R-", "R+")
#: where a construction note's text is tried (``tasks.bulk.NOTE_PLACES``): always on its
#: point's own side of the road, so that no leader crosses the roadway
NOTE_PLACES = ((0, 1.5, True), (0, 2.5, True), (1, 2, True), (-1, 2, True), (0, 3.5, True),
               (2, 3, True), (-2, 3, True), (1, 1.2, True), (-1, 1.2, True), (0, 1.0, True),
               (3, 2.5, True), (-3, 2.5, True), (2, 1.5, True), (-2, 1.5, True), (0, 4.5, True),
               (4, 3.5, True), (-4, 3.5, True), (0, 5.5, True))


def _r(v: float, places: int = 2) -> float:
    return round(float(v), places)


def _fn(points: Sequence[Sequence[float]]) -> Callable[[float], float]:
    """A value along the line from its breakpoints ``[[d, value], ...]``, straight between."""
    pts = [(float(d), float(v)) for d, v in points]

    def at(d: float) -> float:
        if d <= pts[0][0]:
            return pts[0][1]
        for (d0, v0), (d1, v1) in zip(pts, pts[1:]):
            if d <= d1:
                return v1 if d1 <= d0 else v0 + (v1 - v0) * (d - d0) / (d1 - d0)
        return pts[-1][1]
    return at


def _breaks(points: Sequence[Sequence[float]]) -> List[float]:
    return [float(d) for d, _v in points]


def _const(L: float, w: float) -> List[List[float]]:
    return [[0.0, float(w)], [float(L), float(w)]]


def _strip(kind: str, w: Sequence[Sequence[float]], through: bool, layer: str, label: bool = True,
           marks: Sequence[float] = (), gaps: Sequence[Sequence[float]] = (), span=None) -> dict:
    """One strip of a side's cross section: its ``kind``, its width along the line, whether
    its outer line runs ``through`` a side road's opening (a lane's does; a shoulder's, a
    curb's and a sidewalk's turn the corner), the level that line is drawn on, the stations
    lettered where its width changes (``marks``), and where its line is not drawn."""
    return {"kind": kind, "w": [[_r(d), _r(v)] for d, v in w], "through": bool(through),
            "layer": layer, "label": bool(label), "marks": [_r(m) for m in marks],
            "gaps": [[_r(a), _r(b)] for a, b in gaps],
            "span": [_r(span[0]), _r(span[1])] if span else None}


def _sum(lane: float, strips: Sequence[dict]) -> List[Callable[[float], float]]:
    fns: List[Callable[[float], float]] = [lambda d: lane]
    for s in strips:
        fns.append(lambda d, prev=fns[-1], w=_fn(s["w"]): prev(d) + w(d))
    return fns


def _bounds(p: dict, key: str) -> List[Callable[[float], float]]:
    """One side's lines as offsets from the centerline along the line, all positive: the
    generator's own edge of pavement, then the outer line of each strip in turn."""
    return _sum(float(p["lane"]), p["sides"][key]["strips"])


def _base(p: dict, key: str) -> int:
    """Which of a side's lines (``_bounds``) is its edge of pavement: the first a side road
    opens, and the one its returns spring from."""
    strips = p["sides"][key]["strips"]
    return next((i + 1 for i, s in enumerate(strips) if not s["through"]), len(strips))


def _row(p: dict, key: str) -> Callable[[float], float]:
    return _fn(p["sides"][key]["row"])


def _street_sides(st: dict) -> Tuple[str, ...]:
    return ("L", "R") if st["side"] == "both" else (st["side"],)


def _streets_on(p: dict, key: str) -> List[dict]:
    return sorted((st for st in p["streets"] if key in _street_sides(st)), key=lambda st: st["at"])


def _opening(p: dict, key: str, st: dict, j: Optional[int] = None) -> Tuple[float, float]:
    """The stations between which a side road opens line ``j`` of a side (its edge of
    pavement unless given): the road's width, a return each way, and for a line further out
    whatever of the return its distance leaves."""
    b, base = _bounds(p, key), _base(p, key)
    more = b[base if j is None else j](st["at"]) - b[base](st["at"])
    half = st["width"] / 2.0 + more
    return (st["at"] - half - max(st["returns"][key + "-"] - more, 0.0),
            st["at"] + half + max(st["returns"][key + "+"] - more, 0.0))


def _street_row(p: dict, key: str, st: dict) -> float:
    """How far each side of a side road's centerline its own right of way stands."""
    b, base = _bounds(p, key), _base(p, key)
    more = b[-1](st["at"]) - b[base](st["at"])
    past = max(_row(p, key)(st["at"]) - b[-1](st["at"]), 1.0) if p["kind"] == "urban" else STUB_ROW_FT
    return st["width"] / 2.0 + more + past


def _street_span(p: dict, key: str, st: dict) -> List[Tuple[float, Optional[float]]]:
    """Where a side road interrupts a side's right of way, back along the road and ahead:
    how far from the side road's centerline the right of way stops, and, where a return
    swings out past the corner, how far out the corner cut off it meets the side road's own
    right of way (else None: the corner is square)."""
    b, base, row = _bounds(p, key), _base(p, key), _row(p, key)
    h, half = _street_row(p, key, st), st["width"] / 2.0
    out = []
    for c in "-+":
        R = st["returns"][key + c]
        need = b[base](st["at"]) + R + 10.0
        cut = need > row(st["at"])
        out.append((max(h, half + R + 10.0) if cut else h, need if cut else None))
    return out


def _street_cut(p: dict, key: str, st: dict, more: float = 0.0) -> Tuple[float, float]:
    """The stations between which a side road takes a side's right of way."""
    (r0, _m0), (r1, _m1) = _street_span(p, key, st)
    return st["at"] - r0 - more, st["at"] + r1 + more


def _ramp_g(rp: dict, x: float) -> float:
    """How far a ramp has left the highway ``x`` feet past its nose: on a curve of its
    radius until it leaves at its steepest, straight on from there."""
    R, cap = float(rp["radius"]), float(rp["cap"])
    x = max(float(x), 0.0)
    xc = cap * R
    return x * x / (2.0 * R) if x <= xc else xc * xc / (2.0 * R) + cap * (x - xc)


def _ramp_span(rp: dict, L: float) -> Tuple[float, float]:
    return (float(rp["nose"]), float(L)) if rp["ahead"] else (0.0, float(rp["nose"]))


def _ramp_off(rp: dict) -> Callable[[float], float]:
    """A ramp's left edge of traveled way, as an offset along the highway's line."""
    nose, ahead, base = float(rp["nose"]), rp["ahead"], float(rp["base"])
    return lambda d: base + _ramp_g(rp, (d - nose) if ahead else (nose - d))


# ----------------------------------------------------------------- names


def names(seed: int, route: str = "") -> dict:
    """What a layout sheet's files are called, in the shape of ``tasks.bulk.names``: the line
    as an office names one, the sheet ``L-n``, the design's base drawing and the existing
    ground's as a district numbers them (``aa01``, ``bb01``: a job number and a doubled
    letter), one base of existing ground."""
    from roaddraft.tasks.bulk import names as bulk_names
    out = bulk_names(seed, route)
    rng = random.Random(f"layout-names:{int(seed)}")
    a, b = rng.sample("ABCDEFGH", 2)
    design, topo = f"{a}{a}{rng.randrange(1, 4):02d}", f"{b}{b}{rng.randrange(1, 4):02d}"
    job = rng.randrange(10 ** 9, 10 ** 10)
    topo_file = f"{job}{topo.lower()}.rdraft"
    return dict(out, sheet=f"L-{rng.randrange(2, 121)}", design=design, survey=topo,
                design_file=f"{job}{design.lower()}.rdraft", survey_file=topo_file,
                surveys=[{"name": topo, "file": topo_file, "parts": ["topo"]}],
                design_first=rng.random() < 0.6)


# ----------------------------------------------------------------- the road's make-up


def _aux(rng: random.Random, L: float, how: Optional[str], cross: Optional[Tuple[float, float]] = None):
    """A lane beside the through lanes: ``(how, width along the line, stations to letter)``,
    or ``(None, None, ())``.  ``cross`` is a road across, its station and its reach: the lane
    is then a turn pocket let out before it and taken back past it."""
    w = rng.choice(ADDED_FT)
    taper = rng.choice(TAPERS_FT)
    if cross is not None:
        at, reach = cross
        taper = min(taper, 180.0)
        run = reach + rng.uniform(60.0, 140.0)
        a1, b1 = max(at - run, 40.0 + taper), min(at + run, L - 40.0 - taper)
        if a1 > at - reach - 35.0 or b1 < at + reach + 35.0:
            return None, None, ()
        return "pocket", [[0.0, 0.0], [a1 - taper, 0.0], [a1, w], [b1, w], [b1 + taper, 0.0], [L, 0.0]], \
            (a1 - taper, a1, b1, b1 + taper)
    if how is None:
        return None, None, ()
    if how == "full":  # a lane the whole sheet long
        return how, [[0.0, w], [L, w]], ()
    if how == "pocket":
        run = rng.uniform(180.0, max(200.0, 0.4 * L))
        room = L - run - 2.0 * taper - 0.16 * L
        if room > 0.0:
            d1 = 0.08 * L + rng.uniform(0.0, room)
            return how, [[0.0, 0.0], [d1, 0.0], [d1 + taper, w], [d1 + taper + run, w],
                         [d1 + 2.0 * taper + run, 0.0], [L, 0.0]], \
                (d1, d1 + taper, d1 + taper + run, d1 + 2.0 * taper + run)
        how = "add"
    if how == "add":
        d1 = rng.uniform(0.12, 0.55) * L
        taper = min(taper, L - d1 - 60.0)
        return how, [[0.0, 0.0], [d1, 0.0], [d1 + taper, w], [L, w]], (d1, d1 + taper)
    d3 = rng.uniform(0.3, 0.7) * L
    taper = min(taper, L - d3 - 40.0)
    return "drop", [[0.0, w], [d3, w], [d3 + taper, 0.0], [L, 0.0]], (d3, d3 + taper)


def plan(seed: int, align: Alignment, lane: float, sheet: str, route: str = "") -> dict:
    """What a layout sheet's road is made of, for ``seed``: every width and place in feet,
    distances along the line from its start.  ``kind`` and ``feature`` say what road it is
    and what joins it; ``sides`` (``L``, ``R``) each give the ``strips`` beside the
    generator's own lane (``_strip``), the right of way's offset (``row``), the fence along
    it, a run of railing, and where the slope catches; ``streets`` are the roads let in or
    across, ``ramp`` and ``frontage`` the second roadway where there is one.  ``detail``
    adds what stands round the road once the sheet's view is known."""
    rng = random.Random(f"layout:{int(seed)}")
    L = _r(math.floor(float(align.length) * 100.0) / 100.0)  # never past the line's end
    lane = float(lane)
    kind = rng.choice(("rural",) * 3 + ("divided",) * 3 + ("urban",) * 4)
    feature = rng.choice(FEATURES[kind])
    out: dict = {"version": LAYOUT_VERSION, "kind": kind, "feature": feature, "lane": lane, "length": L}
    special = rng.choice("LR") if feature in ("ramp", "frontage") else None
    used: set = set()

    def road_name(major: bool = False) -> str:
        ends = ("AVENUE", "BOULEVARD", "ROAD", "STREET") if major else \
            ("ROAD", "ROAD", "LANE", "AVENUE", "STREET", "COURT", "WAY")
        name = ""
        for _try in range(40):
            name = f"{rng.choice(ROADS)} {rng.choice(ends)}"
            if name not in used:
                break
        used.add(name)
        return name

    # the road across, where there is one, is settled first: the turn pockets span it
    streets: List[dict] = []
    cross = None
    if feature == "cross":
        width = rng.choice({"rural": (28.0, 32.0, 40.0), "divided": (48.0, 56.0, 64.0),
                            "urban": (40.0, 48.0, 56.0, 64.0)}[kind])
        ret = rng.choice((25.0, 30.0, 35.0) if kind == "urban" else (30.0, 40.0, 50.0))
        islands = [c for c in CORNERS if kind != "urban" and rng.random() < 0.55]
        big = rng.choice((80.0, 90.0, 100.0))
        cross = {"side": "both", "at": _r(rng.uniform(0.34, 0.66) * L), "width": width,
                 "returns": {c: (big if c in islands else ret) for c in CORNERS},
                 "islands": islands, "slip": rng.choice((16.0, 18.0)),
                 "past": _r(rng.uniform(220.0, 340.0)), "major": True, "name": road_name(True)}
        streets.append(cross)

    def near_cross(d: float, margin: float) -> bool:
        return bool(cross) and abs(d - cross["at"]) < cross["width"] / 2.0 + max(
            cross["returns"].values()) + margin

    sides: Dict[str, dict] = {}
    ramp = frontage = None
    for key, _sign in SIDES:
        mine = special == key
        strips: List[dict] = []
        how = None
        reach_cross = (cross["width"] / 2.0 + max(cross["returns"][key + "-"], cross["returns"][key + "+"])
                       if cross else 0.0)
        if kind == "urban":
            # the second lane, a parking or bicycle lane, the curb, a planter, the sidewalk
            extra = rng.choice((None, None, "parking", "bike"))
            strips.append(_strip("lane", _const(L, rng.choice((11.0, 12.0, 12.0))), bool(extra),
                                 "V-ROAD-THIN" if extra else "V-ROAD-EDGE"))
            if extra:
                strips.append(_strip(extra, _const(L, 8.0 if extra == "parking" else 6.0), False,
                                     "V-ROAD-EDGE"))
            if rng.random() < 0.5:
                strips.append(_strip("planter", _const(L, rng.choice((4.0, 5.0, 6.0))), False,
                                     "V-ROAD-THIN", label=False))
            w0 = rng.choice((5.0, 6.0, 8.0, 10.0))
            walk = _const(L, w0)
            if rng.random() < 0.35:  # the sidewalk changes width once
                at = _r(rng.uniform(0.2, 0.75) * L)
                if not near_cross(at, 60.0) and at + 20.0 < L - 40.0:
                    walk = [[0.0, w0], [at, w0], [at + 20.0, rng.choice([w for w in (5.0, 6.0, 8.0, 10.0) if w != w0])],
                            [L, 0.0]]
                    walk[-1][1] = walk[-2][1]
            strips.append(_strip("walk", walk, False, "V-ROAD"))
        else:
            if kind == "divided":  # two lanes each way, outside the median
                strips.append(_strip("lane", _const(L, 12.0), True, "V-ROAD-THIN"))
                strips.append(_strip("lane", _const(L, 12.0), True, "V-ROAD"))
            sh0 = rng.choice(SHOULDERS_FT[kind])
            if mine and feature == "ramp":
                # a ramp: its lane beside the highway to the nose, and its own way from there
                w, R = rng.choice((12.0, 14.0)), rng.choice((350.0, 450.0, 550.0, 650.0))
                taper, par = rng.choice((250.0, 300.0)), rng.choice((0.0, 100.0, 150.0))
                ahead = rng.random() < 0.5
                nose = _r(rng.uniform(0.42, 0.56) * L)
                x_n = _r(math.sqrt(2.0 * R * (sh0 + 6.0)))
                if ahead:
                    a1 = nose - par
                    a0 = max(a1 - taper, 30.0)
                    pts = [[0.0, 0.0], [a0, 0.0], [a1, w], [nose, w], [nose + 0.01, 0.0], [L, 0.0]]
                    span, marks, gap = (a0, nose), (a0, a1, nose), (nose, nose + x_n)
                else:
                    b1 = nose + par
                    b2 = min(b1 + taper, L - 30.0)
                    pts = [[0.0, 0.0], [nose - 0.01, 0.0], [nose, w], [b1, w], [b2, 0.0], [L, 0.0]]
                    span, marks, gap = (nose, b2), (nose, b1, b2), (nose - x_n, nose)
                how = "ramp"
                strips.append(_strip("aux", pts, True, "V-ROAD", marks=sorted(set(marks)), span=span))
                strips.append(_strip("shoulder", _const(L, sh0), False, "V-ROAD-EDGE", gaps=[gap]))
                ramp = {"side": key, "ahead": ahead, "nose": nose, "width": w, "radius": R,
                        "cap": rng.choice((0.3, 0.4)), "shoulder": sh0, "inside": 4.0, "x_nose": x_n,
                        "base": lane + 24.0, "name": "OFF-RAMP" if (key == "R") == ahead else "ON-RAMP"}
            else:
                pts, marks = None, ()
                if cross:
                    if rng.random() < 0.8:
                        how, pts, marks = _aux(rng, L, "pocket", (cross["at"], reach_cross))
                elif not mine:
                    how, pts, marks = _aux(rng, L, rng.choice(AUX[kind]))
                if pts:
                    strips.append(_strip("aux", pts, True, "V-ROAD", marks=marks))
                shoulder = _const(L, sh0)
                if rng.random() < 0.4:  # the shoulder changes width once, over a short taper
                    sh1 = rng.choice([w for w in SHOULDERS_FT[kind] if w != sh0])
                    at = _r(rng.uniform(0.2, 0.7) * L)
                    run = rng.choice((50.0, 100.0, 150.0))
                    if at + run < L - 30.0 and not near_cross(at + run / 2.0, run / 2.0 + 40.0):
                        shoulder = [[0.0, sh0], [at, sh0], [at + run, sh1], [L, sh1]]
                strips.append(_strip("shoulder", shoulder, False, "V-ROAD-EDGE"))
        b = _sum(lane, strips)
        edge = b[-1]
        brk = sorted({0.0, L} | {d for s in strips for d in _breaks(s["w"])})
        reach = max(edge(d) for d in brk)
        if kind == "urban":
            # the right of way stands just behind the walk
            c = rng.choice((1.0, 2.0, 5.0, 10.0))
            row = [[d, _r(edge(d) + c)] for d in brk]
        elif mine and feature == "frontage":
            sep = rng.choice((30.0, 40.0, 50.0, 60.0))
            off = float(math.ceil(reach + sep))
            frontage = {"side": key, "off": off, "width": 24.0, "sep": sep, "name": "FRONTAGE ROAD",
                        "fence": rng.random() < 0.7, "driveways": []}
            row = _const(L, off + 24.0 + rng.choice((15.0, 20.0, 30.0)))
        else:
            least = math.ceil((reach + 18.0) / 5.0) * 5.0
            lo, hi = (45.0, 95.0) if kind == "rural" else (85.0, 140.0)
            base = max(round(rng.uniform(lo, hi) / 5.0) * 5.0, least)
            row = [[0.0, base]]
            at = 0.0
            for _jog in range(rng.choice((0, 1, 1, 2))):
                at = _r(at + rng.uniform(0.18, 0.45) * L)
                if at > L - 80.0:
                    break
                new = max(base + rng.choice((-20.0, -15.0, -10.0, 10.0, 15.0, 20.0, 25.0)), least)
                if new == row[-1][1] or near_cross(at, 70.0) or (ramp and ramp["side"] == key):
                    continue
                slant = rng.choice((0.0, 0.0, 40.0))  # square across, or at a slant
                row += [[at, row[-1][1]], [_r(at + slant), new]]
            row.append([L, row[-1][1]])
        if ramp and ramp["side"] == key:
            # the right of way opens out with the ramp
            lo, hi = _ramp_span(ramp, L)
            rowf, off = _fn(row), _ramp_off(ramp)
            n = max(2, int((hi - lo) // 25.0))
            ds = sorted(set(_breaks(row)) | {lo + (hi - lo) * k / n for k in range(n + 1)})
            row = [[_r(d), _r(max(rowf(d), off(d) + ramp["width"] + ramp["shoulder"] + 25.0)
                               if lo <= d <= hi else rowf(d))] for d in ds]
        rowf = _fn(row)
        fence = None
        if kind != "urban" and rng.random() < (0.9 if kind == "divided" else 0.7):
            whole = 0.7 if kind == "divided" else 0.5
            f1 = 0.0 if rng.random() < whole else _r(rng.uniform(0.1, 0.4) * L)
            f2 = L if rng.random() < whole else _r(rng.uniform(0.6, 0.92) * L)
            fence = {"from": f1, "to": f2, "kind": rng.choice(FENCES)}
        guard = None
        if kind != "urban" and not mine and rng.random() < 0.4:
            g1 = _r(rng.uniform(0.08, 0.55) * L)
            g2 = _r(min(L - 25.0, g1 + rng.uniform(150.0, 520.0)))
            name, off = rng.choice(GUARDS)
            if not (cross and g1 < cross["at"] + reach_cross + 40.0 and g2 > cross["at"] - reach_cross - 40.0):
                guard = {"from": g1, "to": g2, "kind": name, "off": off}
        # where the new slope catches the ground, between the shoulder and the right of way:
        # fill here, cut there
        catch = None
        if kind != "urban" and not mine and rng.random() < 0.7:
            pts, d = [], 0.0
            while d < L:
                room = rowf(d) - edge(d) - 5.0
                if room < 7.0:
                    pts = []
                    break
                pts.append([_r(d), _r(rng.uniform(5.0, min(24.0, room)), 1)])
                d += rng.uniform(90.0, 220.0)
            room = rowf(L) - edge(L) - 5.0
            if pts and room >= 7.0:
                pts.append([L, _r(rng.uniform(5.0, min(24.0, room)), 1)])
                kinds = [[0.0, rng.choice("FC")]]
                if rng.random() < 0.5:
                    kinds.append([_r(rng.uniform(0.3, 0.7) * L), "C" if kinds[0][1] == "F" else "F"])
                catch = {"out": pts, "kinds": kinds}
        old_curb = None
        if kind == "urban" and rng.random() < 0.55:  # the street is widened: the old curb, dropped out
            old_curb = {"in": _r(rng.uniform(3.0, 8.0), 1)}
        sides[key] = {"strips": strips, "how": how, "row": row, "fence": fence, "guard": guard,
                      "catch": catch, "old_curb": old_curb}
    out.update(sides=sides, ramp=ramp, frontage=frontage, streets=streets)
    out["median"] = None
    if kind == "divided":
        out["median"] = {"shoulder": rng.choice([w for w in (4.0, 5.0, 8.0) if w <= lane - 3.0]),
                         "barrier": rng.choice(BARRIERS)}

    def free(key: str, lo: float, hi: float) -> bool:
        """Whether one side of the road is of one width from ``lo`` to ``hi`` with nothing
        standing along it: where a side road or a driveway can come in."""
        s = sides[key]
        if special == key or lo < 25.0 or hi > L - 25.0:
            return False
        busy = [d for strip in s["strips"] for d in _breaks(strip["w"])[1:-1]] + _breaks(s["row"])[1:-1]
        if any(lo - 30.0 <= d <= hi + 30.0 for d in busy):
            return False
        g = s["guard"]
        if g and g["from"] < hi and g["to"] > lo:
            return False
        for st in streets:
            if key in _street_sides(st):
                a, c = _opening(out, key, st)
                if a - 40.0 < hi and c + 40.0 > lo:
                    return False
        return True

    # side roads: one, some sheets, on a rural road; a city's blocks on an urban street
    want = {"rural": rng.choice((0, 0, 1)), "divided": 0, "urban": rng.choice((1, 2, 2, 3))}[kind]
    if cross:
        want = max(want - 1, 0) if kind == "urban" else 0
    for _n in range(want):
        keys = rng.choice((("L",), ("R",), ("L", "R")))
        if special:
            keys = tuple(k for k in keys if k != special) or (("L",) if special == "R" else ("R",))
        width = rng.choice((30.0, 36.0, 40.0) if kind == "urban" else (20.0, 24.0, 28.0, 30.0))
        ret = rng.choice((15.0, 20.0, 25.0) if kind == "urban" else (20.0, 25.0, 30.0))
        for _try in range(14):
            at = _r(rng.uniform(0.12, 0.88) * L)
            lo, hi = at - width / 2.0 - ret - 20.0, at + width / 2.0 + ret + 20.0
            if any(abs(st["at"] - at) < 220.0 for st in streets) or not all(free(k, lo, hi) for k in keys):
                continue
            streets.append({"side": "both" if len(keys) == 2 else keys[0], "at": at, "width": width,
                            "returns": {c: ret for c in CORNERS}, "islands": [], "slip": 16.0,
                            "past": _r(rng.uniform(140.0, 300.0)) if kind == "urban" else STUB_PAST_FT,
                            "major": False, "name": road_name()})
            break
    for st in streets:
        for key in _street_sides(st):
            f = sides[key]["fence"]
            lo, hi = _opening(out, key, st)
            if f and lo - 15.0 < f["from"] < hi + 15.0:  # a fence begins and ends clear of the opening
                f["from"] = _r(hi + 15.0)
            if f and lo - 15.0 < f["to"] < hi + 15.0:
                f["to"] = _r(lo - 15.0)
            if f and f["to"] - f["from"] < 60.0:
                sides[key]["fence"] = None
    out["driveways"] = []
    for _n in range({"rural": rng.choice((0, 0, 1, 2, 3)), "divided": 0, "urban": rng.choice((2, 3, 4, 5, 6))}[kind]):
        key = rng.choice(("L", "R"))
        w = rng.choice((12.0, 16.0, 20.0, 24.0))
        at = _r(rng.uniform(0.08, 0.92) * L)
        if free(key, at - w / 2.0 - 10.0, at + w / 2.0 + 10.0) and not any(
                o["side"] == key and abs(o["at"] - at) < 60.0 for o in out["driveways"]):
            out["driveways"].append({"side": key, "at": at, "width": w})
    if frontage:
        for _n in range(rng.choice((1, 2, 3))):
            at = _r(rng.uniform(0.1, 0.9) * L)
            if not any(abs(o["at"] - at) < 70.0 for o in frontage["driveways"]):
                frontage["driveways"].append({"at": at, "width": rng.choice((16.0, 20.0, 24.0))})
    out["culverts"] = []
    for _n in range(0 if kind == "urban" else rng.choice((0, 1, 1, 2))):
        at = _r(rng.uniform(0.12, 0.88) * L)  # an existing pipe under the road, square to it or on a skew
        if any(abs(c["at"] - at) < 150.0 for c in out["culverts"]) or any(
                abs(st["at"] - at) < st["width"] / 2.0 + max(st["returns"].values()) + 30.0 for st in streets):
            continue
        size = rng.choice((18, 24, 24, 30, 36))
        out["culverts"].append({"at": at, "skew": rng.choice((0.0, 0.0, 15.0, -20.0, 30.0)),
                                "left": _r(_fn(sides["L"]["row"])(at) - rng.uniform(4.0, 14.0), 1),
                                "right": _r(_fn(sides["R"]["row"])(at) - rng.uniform(4.0, 14.0), 1),
                                "kind": f'{size}" {rng.choice(("CMP", "RCP", "CSP"))}',
                                "work": rng.choice(("EXTEND", "REMOVE", "ABANDON", "REPLACE"))})
    out["old_fence"] = None
    if kind != "urban" and rng.random() < 0.6:
        key = rng.choice([k for k in "LR" if k != special])
        a = _r(rng.uniform(0.1, 0.55) * L)
        c = _r(min(L - 20.0, a + rng.uniform(160.0, 420.0)))
        rowf = _fn(sides[key]["row"])
        out["old_fence"] = {"side": key, "from": a, "to": c, "o_from": _r(rowf(a)),
                            "o_to": _r(rowf(c) - rng.uniform(12.0, 28.0))}
    digits = "".join(ch for ch in str(route) if ch.isdigit())
    out["route"] = int(digits) if digits else rng.choice(ROUTES)
    n = int(sheet.rsplit("-", 1)[-1]) if sheet.rsplit("-", 1)[-1].isdigit() else rng.randrange(2, 90)
    prefix = sheet.rsplit("-", 1)[0]
    out["before"], out["after"] = f"{prefix}-{max(1, n - 1)}", f"{prefix}-{n + 1}"
    out["note"] = list(rng.choice(NOTES))
    for name in ("buildings", "trees", "lines", "manholes", "osds", "signs"):
        out[name] = []
    out["poles"] = None
    out["drains"] = []
    return out


def outline(p: dict, align: Alignment) -> List[List[float]]:
    """Points round everything ``plan`` draws, in the model: along the right of way each
    side, and out each side road to where it is drawn.  What a border's title block must be
    kept off."""
    from roaddraft.tasks.bulk import _at
    L = float(p["length"])
    pts: List[List[float]] = []
    for key, sign in SIDES:
        row = _row(p, key)
        n = max(2, int(L // 25.0))
        pts += [_at(align, L * k / n, sign * row(L * k / n)) for k in range(n + 1)]
        for st in _streets_on(p, key):
            h, near = _street_row(p, key, st), row(st["at"])
            for k in range(1, 7):
                for way in (-1.0, 1.0):
                    pts.append(_at(align, st["at"] + way * h, sign * (near + st["past"] * k / 6.0)))
    return pts


def rects(p: dict, align: Alignment, viewport: dict) -> List[tuple]:
    """The paper the road takes, as rectangles: its whole corridor out to the right of way,
    and each side road.  What a table is kept off."""
    from roaddraft.core.geometry import ViewportTransform
    from roaddraft.tasks.bulk import _at
    view = ViewportTransform(viewport["center_paper"], viewport["model_center"],
                             viewport["feet_per_inch"], viewport.get("rotation_deg", 0.0))
    L = float(p["length"])

    def box(points) -> tuple:
        q = [view.to_paper(pt) for pt in points]
        return (min(x for x, _y in q), min(y for _x, y in q), max(x for x, _y in q), max(y for _x, y in q))

    n = max(2, int(L // 25.0))
    out = [box([_at(align, L * k / n, sign * _row(p, key)(L * k / n))
                for key, sign in SIDES for k in range(n + 1)])]
    for key, sign in SIDES:
        row = _row(p, key)
        for st in _streets_on(p, key):
            h = _street_row(p, key, st)
            out.append(box([_at(align, st["at"] + way * h, sign * off)
                            for way in (-1.0, 1.0) for off in (row(st["at"]), row(st["at"]) + st["past"])]))
    return out


def _rect(align: Alignment, d: float, off: float, length: float, depth: float,
          notch: Optional[Sequence[float]] = None) -> List[List[float]]:
    """A building's corners in the model: a true rectangle standing square to the road at
    ``d``, its near face ``off`` from the line (left negative) and ``depth`` further out; an
    L where a ``notch`` (shares of its length and depth) is cut from a back corner."""
    from roaddraft.tasks.bulk import _at
    origin = _at(align, d, off)
    _pt, heading, _i = align.station_to_xy(float(align.begin_station) + min(max(d, 0.0), align.length), 0.0)
    a = math.radians(heading)
    ux, uy = math.cos(a), math.sin(a)
    side = -1.0 if off < 0 else 1.0
    vx, vy = side * math.sin(a), -side * math.cos(a)  # square off the line, away from it
    shape = [(0.0, 0.0), (length, 0.0), (length, depth), (0.0, depth)]
    if notch:
        nl, nd = length * notch[0], depth * notch[1]
        shape = [(0.0, 0.0), (length, 0.0), (length, depth - nd), (length - nl, depth - nd),
                 (length - nl, depth), (0.0, depth)]
    return [[_r(origin[0] + s * ux + t * vx), _r(origin[1] + s * uy + t * vy)] for s, t in shape]


def detail(p: dict, align: Alignment, viewport: dict, blocked: Sequence[Sequence[float]], seed: int) -> dict:
    """Fill ``p`` in with what stands round the road, now that the sheet's view is known:
    buildings and trees beyond the right of way, a pole line, buried utilities with their
    manholes, roadside signs, and the drainage (inlets at an urban street's curb with their
    trunk, overside drains down a rural road's fill).  Nothing is put where the view does
    not show it whole or where the border's title block, the north arrow or the curve table
    (``blocked``, paper rectangles) stands.  On a stream of its own."""
    from roaddraft.core.geometry import ViewportTransform
    from roaddraft.tasks.bulk import _at
    rng = random.Random(f"layout:{int(seed)}:detail")
    L, lane, kind = float(p["length"]), float(p["lane"]), p["kind"]
    view = ViewportTransform(viewport["center_paper"], viewport["model_center"],
                             viewport["feet_per_inch"], viewport.get("rotation_deg", 0.0))
    (cx, cy), w, h = viewport["center_paper"], viewport["width_in"], viewport["height_in"]
    frame = (cx - w / 2.0 + 0.3, cy - h / 2.0 + 0.3, cx + w / 2.0 - 0.3, cy + h / 2.0 - 0.3)
    special = (p["ramp"] or p["frontage"] or {}).get("side")

    def seen(pt, pad: float = 0.0) -> bool:
        x, y = view.to_paper(pt)
        if not (frame[0] + pad <= x <= frame[2] - pad and frame[1] + pad <= y <= frame[3] - pad):
            return False
        return not any(b[0] - 0.2 - pad <= x <= b[2] + 0.2 + pad and b[1] - 0.2 - pad <= y <= b[3] + 0.2 + pad
                       for b in blocked)

    def shown(d: float, off: float, pad: float = 0.0) -> bool:
        return 0.0 <= d <= L and seen(_at(align, d, off), pad)

    def cuts(key: str, more: float = 0.0) -> List[Tuple[float, float]]:
        """The stretches of a side its side roads take, right of way and all."""
        return [_street_cut(p, key, st, more) for st in _streets_on(p, key)]

    def clear(key: str, lo: float, hi: float, more: float = 0.0) -> bool:
        return not any(a < hi and c > lo for a, c in cuts(key, more))

    # -- buildings: a city's frontage on an urban street, a few farm buildings on a rural road
    for key, sign in SIDES:
        row = _row(p, key)

        def build(d: float, ln: float, dp: float, back: float) -> None:
            if d < 10.0 or d + ln > L - 10.0 or not clear(key, d, d + ln, 8.0):
                return
            off = max(row(d), row(d + ln / 2.0), row(d + ln)) + back
            if any(o["side"] == key and o["d"] < d + ln + 6.0 and o["d"] + o["len"] + 6.0 > d
                   and o["off"] < off + dp + 6.0 and o["off"] + o["depth"] + 6.0 > off for o in p["buildings"]):
                return
            notch = [_r(rng.uniform(0.3, 0.6)), _r(rng.uniform(0.3, 0.5))] if rng.random() < 0.3 else None
            if all(seen(pt, 0.1) for pt in _rect(align, d, sign * off, ln, dp)):
                p["buildings"].append({"side": key, "d": _r(d), "len": _r(ln), "off": _r(off),
                                       "depth": _r(dp), "notch": notch})

        if kind == "urban":
            d = rng.uniform(15.0, 60.0)
            while d < L - 40.0:
                ln = rng.uniform(30.0, 110.0)
                build(d, ln, rng.uniform(30.0, 80.0), rng.choice((2.0, 5.0, 10.0, 15.0, 25.0)))
                d += ln + rng.choice((0.0, 6.0, 12.0, 30.0, 60.0))
        else:
            for _n in range(rng.choice((0, 1, 1, 2, 3))):
                build(rng.uniform(30.0, L - 120.0), rng.uniform(30.0, 90.0), rng.uniform(24.0, 60.0),
                      rng.uniform(15.0, 90.0))

    def built(key: str, d: float, off: float, more: float = 4.0) -> bool:
        return any(o["side"] == key and o["d"] - more < d < o["d"] + o["len"] + more
                   and o["off"] - more < off < o["off"] + o["depth"] + more for o in p["buildings"])

    # -- trees: a street's trees in its planter; clumps, an orchard, and a tree or two inside
    #    the new slope (to be removed) beside a rural road
    for key, sign in SIDES:
        b, base, row = _bounds(p, key), _base(p, key), _row(p, key)
        strips = p["sides"][key]["strips"]
        if kind == "urban":
            for i, s in enumerate(strips):
                if s["kind"] != "planter":
                    continue
                d = rng.uniform(20.0, 50.0)
                while d < L - 15.0:
                    off = (b[i](d) + b[i + 1](d)) / 2.0
                    opens = [_opening(p, key, st) for st in _streets_on(p, key)]
                    if not any(a - 6.0 < d < c + 6.0 for a, c in opens) and not any(
                            o["side"] == key and abs(o["at"] - d) < o["width"] / 2.0 + 5.0 for o in p["driveways"]) \
                            and shown(d, sign * off):
                        p["trees"].append({"side": key, "d": _r(d), "off": _r(off), "r": rng.choice((4.0, 5.0)),
                                           "remove": False})
                    d += rng.uniform(35.0, 60.0)
            continue
        edge = b[-1]
        if key != special and rng.random() < 0.6:
            for _n in range(rng.choice((1, 1, 2))):
                d = rng.uniform(40.0, L - 40.0)
                off = edge(d) + rng.uniform(10.0, 22.0)
                if off < row(d) - 4.0 and clear(key, d - 10.0, d + 10.0) and shown(d, sign * off):
                    p["trees"].append({"side": key, "d": _r(d), "off": _r(off), "r": rng.choice((6.0, 8.0, 10.0)),
                                       "remove": True})
        for _n in range(rng.choice((1, 2, 3, 4))):
            d0, off0 = rng.uniform(30.0, L - 30.0), rng.uniform(8.0, 150.0)
            for _k in range(rng.randrange(2, 7)):
                d = d0 + rng.uniform(-30.0, 30.0)
                off = row(min(max(d, 0.0), L)) + off0 + rng.uniform(-25.0, 25.0)
                if off > row(min(max(d, 0.0), L)) + 4.0 and clear(key, d - 12.0, d + 12.0) \
                        and not built(key, d, off, 10.0) and shown(d, sign * off, 0.15):
                    p["trees"].append({"side": key, "d": _r(d), "off": _r(off), "r": rng.choice((5.0, 6.0, 8.0, 10.0, 12.0)),
                                       "remove": False})
    if kind == "rural" and rng.random() < 0.3:  # an orchard beyond the right of way, in its rows
        key, sign = rng.choice(SIDES)
        row = _row(p, key)
        d0, gap = rng.uniform(40.0, L - 300.0), rng.choice((22.0, 24.0, 28.0))
        for i in range(rng.randrange(6, 11)):
            for j in range(rng.randrange(3, 5)):
                d, off = d0 + i * gap, row(min(d0 + i * gap, L)) + 20.0 + j * gap
                if clear(key, d - 8.0, d + 8.0) and not built(key, d, off, 8.0) and shown(d, sign * off, 0.1):
                    p["trees"].append({"side": key, "d": _r(d), "off": _r(off), "r": 5.0, "remove": False})

    # -- a pole line just inside the right of way, a pole or two of it to be moved
    if rng.random() < (0.4 if kind == "divided" else 0.8):
        key, sign = rng.choice([s for s in SIDES if s[0] != special] or list(SIDES))
        row, inside = _row(p, key), (1.5 if kind == "urban" else 4.0)
        at, d = [], rng.uniform(30.0, 90.0)
        while d < L - 15.0:
            if clear(key, d - 4.0, d + 4.0) and shown(d, sign * (row(d) - inside)):
                at.append(_r(d))
            d += rng.uniform(110.0, 160.0) if kind == "urban" else rng.uniform(180.0, 280.0)
        if len(at) >= 2:
            p["poles"] = {"side": key, "in": inside, "at": at,
                          "move": sorted(rng.sample(range(len(at)), rng.choice((0, 1, 1, 2)) if len(at) > 2 else 0))}

    # -- buried utilities, each along the road at an offset of its own
    if kind == "urban":
        picks = rng.sample((("SS", "cl", None, -3.0), ("W", "cl", None, lane + 6.0), ("G", "cl", None, -(lane + 8.0)),
                            ("T", "row", "L", 3.0), ("E", "row", "R", 3.0)), rng.choice((2, 3, 3, 4)))
    else:
        picks = rng.sample((("T", "row", "L", 8.0), ("W", "cl", None, lane + 3.0), ("G", "row", "R", 12.0),
                            ("FO", "row", "R", 5.0)), rng.choice((0, 1, 1, 2)))
    for name, base, key, off in picks:
        if key != special or key is None:
            p["lines"].append({"kind": name, "base": base, "side": key, "off": off})
    for ln in p["lines"]:
        if ln["kind"] == "SS":  # the sewer's manholes, in the pavement: one or two to be adjusted
            d, k = rng.uniform(60.0, 200.0), 0
            while d < L - 30.0:
                if shown(d, ln["off"]):
                    p["manholes"].append({"d": _r(d), "off": ln["off"], "adjust": k < rng.choice((1, 1, 2))})
                    k += 1
                d += rng.uniform(260.0, 340.0)

    # -- drainage: inlets at the curb above each corner and along the block, on a trunk of
    #    their own; overside drains down a rural road's fill, an inlet at a dike's end
    for key, sign in SIDES:
        b, base, strips = _bounds(p, key), _base(p, key), p["sides"][key]["strips"]
        if kind == "urban":
            if rng.random() < 0.3:
                continue
            opens = [_opening(p, key, st) for st in _streets_on(p, key)]
            at = [(a - 8.0) if sign > 0 else (c + 8.0) for a, c in opens]  # above the corner, as the traffic runs
            d = rng.uniform(60.0, 200.0)
            while d < L - 40.0:
                if not any(a - 30.0 < d < c + 30.0 for a, c in opens):
                    at.append(d)
                d += rng.uniform(240.0, 360.0)
            at = sorted(_r(d) for d in at if 20.0 < d < L - 20.0 and shown(d, sign * (b[base](d) - 1.5)))
            if at:
                p["drains"].append({"side": key, "inlets": at, "type": rng.choice(("GO", "G1", "G2")),
                                    "trunk": [_r(max(at[0] - 15.0, 5.0)), _r(min(at[-1] + 15.0, L - 5.0))]})
            continue
        c = p["sides"][key]["catch"]
        if c:
            kinds = c["kinds"] + [[L, ""]]
            for (a, name), (e, _next) in zip(kinds, kinds[1:]):
                if name == "F" and e - a > 120.0 and rng.random() < 0.8:
                    for _n in range(rng.choice((1, 1, 2))):
                        d = _r(rng.uniform(a + 30.0, e - 30.0))
                        if clear(key, d - 15.0, d + 15.0) and not any(abs(o["d"] - d) < 80.0 for o in p["osds"]) \
                                and shown(d, sign * b[-1](d)):
                            p["osds"].append({"side": key, "d": d})
        g = p["sides"][key]["guard"]
        if g and g["kind"].startswith("AC DIKE") and shown(g["to"], sign * b[-1](g["to"])):
            p["drains"].append({"side": key, "inlets": [g["to"]], "type": "G1", "trunk": None})

    # -- roadside signs, one of them in the way of the work
    if kind != "urban":
        for _n in range(rng.choice((0, 1, 2, 3))):
            key, sign = rng.choice([s for s in SIDES if s[0] != special] or list(SIDES))
            d = _r(rng.uniform(40.0, L - 40.0))
            off = _bounds(p, key)[-1](d) + 8.0
            if clear(key, d - 20.0, d + 20.0) and shown(d, sign * off) and not any(abs(o["d"] - d) < 60.0 for o in p["signs"]):
                p["signs"].append({"side": key, "d": d, "off": _r(off), "move": not p["signs"]})
    return p


# ----------------------------------------------------------------- the base files


def _run(align: Alignment, sign: float, off: Callable[[float], float], lo: float, hi: float,
         breaks: Sequence[float] = (), step: float = 25.0) -> List[List[float]]:
    """Points of a line along the road at ``off(d)`` on one side, from ``lo`` to ``hi``: at
    every break of the offset and every ``step`` feet between (a curve bends it)."""
    from roaddraft.tasks.bulk import _at
    if hi <= lo:
        return []
    ds = {lo, hi} | {d for d in breaks if lo < d < hi}
    n = max(1, int(math.ceil((hi - lo) / step)))
    ds |= {lo + (hi - lo) * k / n for k in range(n + 1)}
    return [_at(align, d, sign * off(d)) for d in sorted(ds)]


def _pieces(lo: float, hi: float, gaps: Sequence[Sequence[float]]) -> List[Tuple[float, float]]:
    """What is left of ``lo`` to ``hi`` once the ``gaps`` are taken out of it."""
    out, at = [], lo
    for a, c in sorted((float(a), float(c)) for a, c in gaps):
        if a > at:
            out.append((at, min(a, hi)))
        at = max(at, c)
        if at >= hi:
            break
    if at < hi:
        out.append((at, hi))
    return [(a, c) for a, c in out if c - a > 0.5]


def _cross(pen, align: Alignment, d: float, off: float, size: float, layer: str) -> None:
    """A fence mark: a small cross on the line."""
    from roaddraft.tasks.bulk import _at
    for a, b in (((-1, -1), (1, 1)), ((-1, 1), (1, -1))):
        pen.add("fence marks", "draw_line", start=_at(align, d + a[0] * size, off + a[1] * size),
                end=_at(align, d + b[0] * size, off + b[1] * size), layer=layer)


def _island(st: dict, key: str, way: float, e: float) -> List[Tuple[float, float]]:
    """A corner island's outline, as stations and offsets: its two straight sides along the
    two roads' edges, two feet off them, and its third the inside of the turning lane, struck
    from the return's own center."""
    Ro, w, g = st["returns"][key + ("+" if way > 0 else "-")], float(st["slip"]), 2.0
    half = st["width"] / 2.0
    cs, ct = st["at"] + way * (half + Ro), e + Ro
    ds = math.sqrt((Ro + w) ** 2 - (Ro - g) ** 2)
    a0, a1 = math.atan2(-(Ro - g), -ds), math.atan2(-ds, -(Ro - g))
    arc = [(cs + way * (Ro + w) * math.cos(a0 + (a1 - a0) * k / 8.0),
            ct + (Ro + w) * math.sin(a0 + (a1 - a0) * k / 8.0)) for k in range(9)]
    return [(st["at"] + way * (half + g), e + g)] + arc


def draw_design(doc, align: Alignment, p: dict) -> dict:
    """The design's base drawing (``AA01``), beside the line and the two edges of pavement
    the generator has drawn in it: every strip's outer line, opened and turned up each side
    road; the right of way; the railing; the ramp or frontage road; and the drainage."""
    from roaddraft.tasks.bulk import _Pen, _at
    pen = _Pen(doc, DESIGN_LAYERS)
    L, lane, kind = float(p["length"]), float(p["lane"]), p["kind"]
    if p["median"]:  # a divided road's inside shoulders, in its median
        for _key, sign in SIDES:
            pen.run("median", _run(align, sign, lambda d: lane - p["median"]["shoulder"], 0.0, L), "V-ROAD-EDGE")
    for key, sign in SIDES:
        s = p["sides"][key]
        b, base, row = _bounds(p, key), _base(p, key), _row(p, key)
        edge = b[-1]
        on = _streets_on(p, key)
        brk = sorted({d for strip in s["strips"] for d in _breaks(strip["w"])})
        for i, strip in enumerate(s["strips"]):
            pts = strip["w"]
            wet = [d for d, v in pts if v > 0.0]
            if not wet:
                continue
            lo = max([d for d, v in pts if d <= min(wet) and v == 0.0], default=0.0)
            hi = min([d for d, v in pts if d >= max(wet) and v == 0.0], default=L)
            if strip["span"]:
                lo, hi = strip["span"]
            gaps = list(strip["gaps"]) + ([] if strip["through"] else [_opening(p, key, st, i + 1) for st in on])
            for a, c in _pieces(lo, hi, gaps):
                pen.run(strip["kind"], _run(align, sign, b[i + 1], a, c, brk), strip["layer"])
        # the right of way, turned out along each side road
        lo, start = 0.0, []
        for st in on:
            h, far = _street_row(p, key, st), sign * (row(st["at"]) + st["past"])
            (r0, m0), (r1, m1) = _street_span(p, key, st)
            pen.run("right of way", start + _run(align, sign, row, lo, st["at"] - r0, _breaks(s["row"]), step=50.0)
                    + ([_at(align, st["at"] - h, sign * m0)] if m0 else []) + [_at(align, st["at"] - h, far)], "V-ROW")
            lo = st["at"] + r1
            start = [_at(align, st["at"] + h, far)] + ([_at(align, st["at"] + h, sign * m1)] if m1 else [])
        pen.run("right of way", start + _run(align, sign, row, lo, L, _breaks(s["row"]), step=50.0), "V-ROW")
        opens = [_street_cut(p, key, st, 2.0) for st in on]
        f = s["fence"]
        if f:  # the new fence, marked along the right of way
            n = max(2, int((f["to"] - f["from"]) / 50.0))
            for k in range(n + 1):
                d = f["from"] + (f["to"] - f["from"]) * k / n
                if not any(a < d < c for a, c in opens):  # no fence across a side road
                    _cross(pen, align, d, sign * row(d), 1.5, "V-ROW")
        c = s["catch"]
        if c:
            out = _fn(c["out"])
            # dashed, whatever its level's own linetype; and broken where a side road comes in
            for a, e in _pieces(0.0, L, [(lo - 6.0, hi + 6.0) for lo, hi in (_opening(p, key, st) for st in on)]):
                pen.add("catch lines", "draw_polyline", layer="V-ROAD-THIN", linetype="dashed",
                        vertices=_run(align, sign, lambda d: edge(d) + out(d), a, e, brk + _breaks(c["out"])))
        g = s["guard"]
        if g:
            line = lambda d, e=edge, o=g["off"]: e(d) + o
            pen.run("railing", _run(align, sign, line, g["from"], g["to"], brk), "V-ROAD-THIN")
            for d in (g["from"], g["to"]):  # an end mark square to it
                pen.add("railing", "draw_line", start=_at(align, d, sign * (line(d) - 1.5)),
                        end=_at(align, d, sign * (line(d) + 1.5)), layer="V-ROAD-THIN")
        # each side road: every line from the edge of pavement out turns the corner on a
        # return struck from one center, and runs out along the road
        for st in on:
            at, half = st["at"], st["width"] / 2.0
            far = row(at) + st["past"]
            for way in (-1.0, 1.0):
                corner = key + ("+" if way > 0 else "-")
                for j in range(base, len(b)):
                    more = b[j](at) - b[base](at)
                    R, hj, e = st["returns"][corner] - more, half + more, b[j](at)
                    pts = [_at(align, at + way * hj, sign * e)]
                    if R >= 1.0:
                        n = 6 if R < 60.0 else 12
                        pts = [_at(align, at + way * (hj + R - R * math.sin(math.radians(90.0 * k / n))),
                                   sign * (e + R - R * math.cos(math.radians(90.0 * k / n)))) for k in range(n + 1)]
                    pen.run("side roads", pts + [_at(align, at + way * hj, sign * far)], s["strips"][j - 1]["layer"])
                if corner in st["islands"]:
                    pen.run("islands", [_at(align, d, sign * t) for d, t in _island(st, key, way, b[base](at))],
                            "V-ROAD-EDGE", closed=True)
            pen.add("side roads", "draw_line", start=_at(align, at, sign * (b[base](at) + 2.0)),
                    end=_at(align, at, sign * far), layer="V-ROAD-THIN", linetype="center")
    for o in p["driveways"]:
        key = o["side"]
        sign = -1.0 if key == "L" else 1.0
        b, base, row = _bounds(p, key), _base(p, key), _row(p, key)
        for way in (-1.0, 1.0):
            d = o["at"] + way * o["width"] / 2.0
            if kind == "urban":  # across the walk from a dropped curb
                pen.run("driveways", [_at(align, d, sign * b[base](d)), _at(align, d, sign * row(d))], "V-ROAD-THIN")
            else:  # flared off the shoulder, out to the right of way
                pen.run("driveways", [_at(align, d + way * 6.0, sign * b[-1](d + way * 6.0)),
                                      _at(align, d, sign * (b[-1](d) + 6.0)), _at(align, d, sign * row(d))], "V-ROAD-THIN")
    rp = p["ramp"]
    if rp:  # the ramp past its nose: its two edges of traveled way, its shoulders, the nose
        sign = -1.0 if rp["side"] == "L" else 1.0
        lo, hi = _ramp_span(rp, L)
        off, w, sh = _ramp_off(rp), rp["width"], rp["shoulder"]
        for more, layer in ((0.0, "V-ROAD"), (w, "V-ROAD"), (w + sh, "V-ROAD-EDGE")):
            pen.run("ramp", _run(align, sign, lambda d, m=more: off(d) + m, lo, hi, step=20.0), layer)
        tip = rp["nose"] + (rp["x_nose"] if rp["ahead"] else -rp["x_nose"])
        a, c = (tip, hi) if rp["ahead"] else (lo, tip)
        pen.run("ramp", _run(align, sign, lambda d: off(d) - rp["inside"], a, c, step=20.0), "V-ROAD-EDGE")
        pen.add("ramp", "draw_line", start=_at(align, tip, sign * (rp["base"] + sh)),
                end=_at(align, tip, sign * (off(tip) - rp["inside"])), layer="V-ROAD-EDGE")
    fr = p["frontage"]
    if fr:  # the frontage road: its two edges and its centerline, and the fence between the roads
        key = fr["side"]
        sign = -1.0 if key == "L" else 1.0
        row, edge = _row(p, key), _bounds(p, key)[-1]
        for more, layer, style in ((0.0, "V-ROAD-EDGE", None), (fr["width"], "V-ROAD-EDGE", None),
                                   (fr["width"] / 2.0, "V-ROAD-THIN", "center")):
            pts = _run(align, sign, lambda d, m=more: fr["off"] + m, 0.0, L)
            if style:
                pen.add("frontage road", "draw_polyline", vertices=pts, layer=layer, linetype=style)
            else:
                pen.run("frontage road", pts, layer)
        if fr["fence"]:
            n = max(2, int(L / 50.0))
            for k in range(n + 1):
                d = L * k / n
                _cross(pen, align, d, sign * (edge(d) + fr["off"]) / 2.0, 1.5, "V-ROW")
        for o in fr["driveways"]:
            for way in (-1.0, 1.0):
                d = o["at"] + way * o["width"] / 2.0
                pen.run("driveways", [_at(align, d + way * 5.0, sign * (fr["off"] + fr["width"])),
                                      _at(align, d, sign * (fr["off"] + fr["width"] + 5.0)),
                                      _at(align, d, sign * row(d))], "V-ROAD-THIN")
    for dr in p["drains"]:  # an inlet at the edge, its lateral, and the trunk they run to
        key = dr["side"]
        sign = -1.0 if key == "L" else 1.0
        b, base = _bounds(p, key), _base(p, key)
        for d in dr["inlets"]:
            e = b[base](d) if kind == "urban" else b[-1](d) + 3.0
            pen.run("drainage", [_at(align, d - 2.0, sign * (e - 3.0)), _at(align, d + 2.0, sign * (e - 3.0)),
                                 _at(align, d + 2.0, sign * e), _at(align, d - 2.0, sign * e)], "V-STRM", closed=True)
            if dr["trunk"]:
                pen.add("drainage", "draw_line", start=_at(align, d, sign * (e - 3.0)),
                        end=_at(align, d, sign * (e - 8.0)), layer="V-STRM", linetype="dashed")
        if dr["trunk"]:
            pen.add("drainage", "draw_polyline", layer="V-STRM", linetype="dashed",
                    vertices=_run(align, sign, lambda d: b[base](d) - 8.0, dr["trunk"][0], dr["trunk"][1]))
            for d in dr["trunk"]:
                pen.add("drainage", "draw_circle", center=_at(align, d, sign * (b[base](d) - 8.0)), radius=2.5,
                        layer="V-STRM")
    for o in p["osds"]:  # an overside drain: off the shoulder, down the fill to where it catches
        key = o["side"]
        sign = -1.0 if key == "L" else 1.0
        edge, out = _bounds(p, key)[-1], _fn(p["sides"][key]["catch"]["out"])
        d, e, t = o["d"], edge(o["d"]), edge(o["d"]) + out(o["d"])
        pen.add("drainage", "draw_line", start=_at(align, d, sign * e), end=_at(align, d, sign * t), layer="V-STRM")
        pen.run("drainage", [_at(align, d - 4.0, sign * (t + 4.0)), _at(align, d, sign * t),
                             _at(align, d + 4.0, sign * (t + 4.0))], "V-STRM")
    return dict(pen.counts)


def draw_topo(doc, align: Alignment, p: dict, seed: int) -> dict:
    """The base of existing ground (``BB01``), dropped out: the old pavement or curb, a
    ditch, the pipes under the road, the fence to be removed, and what ``detail`` put round
    the road: buildings, trees, the pole line, the buried utilities, signs."""
    from roaddraft.tasks.bulk import _Pen, _at
    rng = random.Random(f"layout:{int(seed)}:topo")
    pen = _Pen(doc, TOPO_LAYERS)
    L, lane, kind = float(p["length"]), float(p["lane"]), p["kind"]
    special = (p["ramp"] or p["frontage"] or {}).get("side")
    for key, sign in SIDES:
        s = p["sides"][key]
        b, base, row = _bounds(p, key), _base(p, key), _row(p, key)
        edge = b[-1]
        if kind == "urban":
            if s["old_curb"]:  # the curb the street had before it was widened
                for a, c in _pieces(0.0, L, [_opening(p, key, st) for st in _streets_on(p, key)]):
                    pen.run("old curb", _run(align, sign, lambda d: b[base](d) - s["old_curb"]["in"], a, c, step=40.0),
                            "E-TOPO", split=True)
            continue
        # the old pavement, narrower than the new and not quite parallel to it
        inset, drift, wave = rng.uniform(0.5, 3.0), rng.uniform(-1.5, 1.5), rng.uniform(400.0, 900.0)
        way = lane + (24.0 if kind == "divided" else 0.0)
        old = lambda d, i=inset, f=drift, w=wave: max(4.0, way - i + f * math.sin(d / w * 6.283))
        pen.run("old pavement", _run(align, sign, old, 0.0, L, step=40.0), "E-TOPO", split=True)
        if key != special and rng.random() < 0.7:  # a ditch beyond the shoulder
            out = rng.uniform(8.0, 16.0)
            lo, hi = rng.uniform(0.0, 0.3) * L, rng.uniform(0.6, 1.0) * L
            ditch = lambda d, e=edge, o=out, w=wave: e(d) + o + 1.5 * math.sin(d / w * 12.566)
            pen.run("ditch", _run(align, sign, ditch, lo, hi, step=30.0), "E-TOPO", split=True)
    for c in p["culverts"]:
        lean = math.tan(math.radians(c["skew"]))
        ends = ((c["at"] - lean * c["left"], -c["left"]), (c["at"] + lean * c["right"], c["right"]))
        pen.add("culverts", "draw_line", start=_at(align, *ends[0]), end=_at(align, *ends[1]),
                layer="E-TOPO-SYMB", linetype="dashed")
        for d, off in ends:  # a headwall at each end
            pen.add("culverts", "draw_line", start=_at(align, d - 4.0, off), end=_at(align, d + 4.0, off),
                    layer="E-TOPO-SYMB")
    o = p["old_fence"]
    if o:
        sign = -1.0 if o["side"] == "L" else 1.0
        line = _fn([[o["from"], o["o_from"]], [o["to"], o["o_to"]]])
        pen.run("old fence", _run(align, sign, line, o["from"], o["to"], step=40.0), "E-TOPO", split=True)
        n = max(2, int((o["to"] - o["from"]) / 55.0))
        for k in range(n + 1):
            d = o["from"] + (o["to"] - o["from"]) * k / n
            _cross(pen, align, d, sign * line(d), 1.3, "E-TOPO-SYMB")
    for o in p["buildings"]:
        sign = -1.0 if o["side"] == "L" else 1.0
        pen.run("buildings", _rect(align, o["d"], sign * o["off"], o["len"], o["depth"], o["notch"]),
                "E-BLDG", closed=True)
    for o in p["trees"]:
        sign = -1.0 if o["side"] == "L" else 1.0
        pen.add("trees", "draw_circle", center=_at(align, o["d"], sign * o["off"]), radius=o["r"],
                layer="E-TOPO-SYMB")
    po = p["poles"]
    if po:
        sign = -1.0 if po["side"] == "L" else 1.0
        row = _row(p, po["side"])
        pts = [_at(align, d, sign * (row(d) - po["in"])) for d in po["at"]]
        for pt in pts:
            pen.add("poles", "draw_circle", center=pt, radius=1.5, layer="E-TOPO-SYMB")
        pen.add("poles", "draw_polyline", vertices=pts, layer="E-UTIL", linetype="phantom")
    for ln in p["lines"]:
        pen.run("utilities", _run(align, 1.0, _line_off(p, ln), 0.0, L, step=40.0), "E-UTIL")
    for o in p["manholes"]:
        pen.add("utilities", "draw_circle", center=_at(align, o["d"], o["off"]), radius=2.5, layer="E-TOPO-SYMB")
    for o in p["signs"]:  # a post and its panel
        sign = -1.0 if o["side"] == "L" else 1.0
        pen.add("signs", "draw_line", start=_at(align, o["d"], sign * o["off"]),
                end=_at(align, o["d"], sign * (o["off"] + 4.0)), layer="E-TOPO-SYMB")
        pen.add("signs", "draw_line", start=_at(align, o["d"] - 2.5, sign * o["off"]),
                end=_at(align, o["d"] + 2.5, sign * o["off"]), layer="E-TOPO-SYMB")
    return dict(pen.counts)


def _line_off(p: dict, ln: dict) -> Callable[[float], float]:
    """A buried utility's offset along the road, signed (left negative): so far from the
    centerline, or so far inside one side's right of way."""
    if ln["base"] == "cl":
        return lambda d: float(ln["off"])
    sign, row = (-1.0 if ln["side"] == "L" else 1.0), _row(p, ln["side"])
    return lambda d: sign * (row(d) - ln["off"])


# ----------------------------------------------------------------- the construction notes


def _plus(align: Alignment, d: float) -> str:
    """A place along the line as a note letters it: the plus of its station (``+92.27``)."""
    raw = float(align.begin_station) + d
    return f"+{raw % 100.0:05.2f}"


def note_rows(p: dict, align: Alignment, reference: str, height: float = TEXT_IN,
              twins: bool = False) -> List[dict]:
    """The sheet's construction notes, each on the thing it calls out, as deliverable callout
    rows (``tasks.real_callouts.note_rows``) without a ``position``: ``tasks.bulk`` finds
    each a legible place.  In station order.  A note a sheet says twice (the same fence
    each side) is said once, unless ``twins``: a task could answer it at either point."""
    name = align.name
    st_ = align.stations()
    rows: List[dict] = []
    L, kind = float(p["length"]), p["kind"]

    def add(d: float, off: float, content: str, arrow: bool = True) -> None:
        raw = _r(float(align.begin_station) + min(max(d, 5.0), L - 5.0))
        rows.append({"content": content, "reference": reference, "alignment": name, "station": raw,
                     "station_text": st_.format(raw), "offset": _r(off, 1), "height": height,
                     "arrow": arrow, "layer": CALLOUT_LAYER})

    for key, sign in SIDES:
        s = p["sides"][key]
        b, base, row = _bounds(p, key), _base(p, key), _row(p, key)
        edge = b[-1]
        on = _streets_on(p, key)
        f = s["fence"]
        if f:
            # called out on the longest stretch of it that no side road opens
            lo, hi = max(_pieces(f["from"], f["to"], [_street_cut(p, key, st, 10.0) for st in on])
                         or [(f["from"], f["to"])], key=lambda r: r[1] - r[0])
            mid = (lo + hi) / 2.0
            add(mid, sign * row(mid), f["kind"], arrow=False)
            if f["from"] > 0.0:
                add(f["from"], sign * row(f["from"]),
                    f'"{name}" {_plus(align, f["from"])}\nBEGIN {f["kind"]}\nCONNECT TO Exist FENCE')
            if f["to"] < L:
                add(f["to"], sign * row(f["to"]),
                    f'"{name}" {_plus(align, f["to"])}\nEND {f["kind"]}\nCONNECT TO Exist FENCE')
        g = s["guard"]
        if g:
            at = lambda d, e=edge, o=g["off"]: sign * (e(d) + o)
            if g["kind"].startswith("AC DIKE"):
                add((g["from"] + g["to"]) / 2.0, at((g["from"] + g["to"]) / 2.0), g["kind"], arrow=False)
            else:
                add(g["from"], at(g["from"]), f'{_plus(align, g["from"])} Beg {g["kind"]}')
                add(g["to"], at(g["to"]), f'{_plus(align, g["to"])} End {g["kind"]}')
        for strip in s["strips"]:
            sh = strip["w"]
            if strip["kind"] == "shoulder" and len(sh) > 2 and sh[2][1] >= 8.0 > sh[1][1]:
                add(sh[2][0], sign * (edge(sh[2][0]) - 2.0),  # a shoulder wide enough to rumble
                    f'{_plus(align, sh[2][0])} BEGIN SHOULDER RUMBLE STRIP (GROUND IN)')
        if s["old_curb"]:
            lo, hi = max(_pieces(0.0, L, [_opening(p, key, st) for st in on]), key=lambda r: r[1] - r[0])
            add((lo + hi) / 2.0, sign * (b[base]((lo + hi) / 2.0) - s["old_curb"]["in"]), "REMOVE CURB AND GUTTER")
        for st in on:
            add(st["at"] + st["width"] / 4.0, sign * (row(st["at"]) + st["past"]), "CONFORM TO Exist PAVEMENT")
            if kind == "urban":  # a curb ramp on the corner above the side road
                R = st["returns"][key + "-"]
                add(st["at"] - st["width"] / 2.0 - 0.3 * R, sign * (b[base](st["at"]) + 0.3 * R),
                    f"CURB RAMP (CASE {'ACF'[int(st['at']) % 3]})")
            for corner in st["islands"]:
                if corner[0] == key:
                    way = 1.0 if corner[1] == "+" else -1.0
                    pts = _island(st, key, way, b[base](st["at"]))
                    add(pts[0][0] + way * 6.0, sign * (pts[0][1] + 6.0), "MINOR CONCRETE (ISLAND)")
    o = p["old_fence"]
    if o:
        sign = -1.0 if o["side"] == "L" else 1.0
        add((o["from"] + o["to"]) / 2.0, sign * (o["o_from"] + o["o_to"]) / 2.0, "REMOVE FENCE", arrow=False)
    for n, o in enumerate(p["driveways"]):
        sign = -1.0 if o["side"] == "L" else 1.0
        b, base = _bounds(p, o["side"]), _base(p, o["side"])
        if kind == "urban":
            add(o["at"], sign * (b[base](o["at"]) + 2.0), "MINOR CONCRETE (DRIVEWAY)")
        else:
            add(o["at"] + o["width"] / 2.0, sign * (b[-1](o["at"]) + 10.0),
                ("RECONSTRUCT Dwy", "CONFORM TO Exist Dwy", "PAVE Dwy TO R/W")[n % 3])
    for c in p["culverts"]:
        lean = math.tan(math.radians(c["skew"]))
        add(c["at"] + lean * c["right"], c["right"], f'{c["work"]} Exist {c["kind"]}')
    if p["median"] and p["median"]["barrier"]:
        add(0.5 * L, 0.0, p["median"]["barrier"], arrow=False)
    rp = p["ramp"]
    if rp:
        sign = -1.0 if rp["side"] == "L" else 1.0
        add(rp["nose"] + (rp["x_nose"] if rp["ahead"] else -rp["x_nose"]), sign * (rp["base"] + rp["shoulder"] + 1.0),
            f'{_plus(align, rp["nose"] + (rp["x_nose"] if rp["ahead"] else -rp["x_nose"]))} GORE AREA (PAVED)')
    fr = p["frontage"]
    if fr and fr["fence"]:
        sign = -1.0 if fr["side"] == "L" else 1.0
        edge = _bounds(p, fr["side"])[-1]
        add(0.4 * L, sign * (edge(0.4 * L) + fr["off"]) / 2.0, "ACCESS CONTROL FENCE (TYPE CL-6)", arrow=False)
    for dr in p["drains"]:
        sign = -1.0 if dr["side"] == "L" else 1.0
        b, base = _bounds(p, dr["side"]), _base(p, dr["side"])
        for d in dr["inlets"]:
            e = b[base](d) if kind == "urban" else b[-1](d) + 3.0
            add(d, sign * (e - 1.5), f'DI (TYPE {dr["type"]})')
    for o in p["osds"]:
        sign = -1.0 if o["side"] == "L" else 1.0
        add(o["d"], sign * (_bounds(p, o["side"])[-1](o["d"]) + 3.0), "OVERSIDE DRAIN")
    for o in p["trees"]:
        if o["remove"]:
            add(o["d"], (-1.0 if o["side"] == "L" else 1.0) * (o["off"] - o["r"]), "REMOVE TREE")
    po = p["poles"]
    if po:
        sign, row = (-1.0 if po["side"] == "L" else 1.0), _row(p, po["side"])
        for i in po["move"]:
            add(po["at"][i], sign * (row(po["at"][i]) - po["in"]), "RELOCATE UTILITY POLE (BY OTHERS)")
    for o in p["manholes"]:
        if o["adjust"]:
            add(o["d"], o["off"], "ADJUST MANHOLE TO GRADE")
    for o in p["signs"]:
        if o["move"]:
            add(o["d"], (-1.0 if o["side"] == "L" else 1.0) * o["off"], "RELOCATE ROADSIDE SIGN")
    rows.sort(key=lambda r: (r["station"], r["offset"]))
    seen, out = set(), []
    for r in rows:
        if twins or r["content"] not in seen:
            seen.add(r["content"])
            out.append(dict(r, ref=f"N-{len(out) + 1}"))
    return out


# ----------------------------------------------------------------- the paper's lettering


def letter(session, task, p: dict, seed: int) -> Tuple[List[str], List[list]]:
    """Put a layout sheet's own lettering on the paper of the task's sheet: the widths, the
    tapers' plus stations, the route and the line's name, the directions of travel, every
    road's name, R/W, a letter on each utility, the note block and the match lines.  Each
    piece stands where it clears the line's labels (those on the sheet and those the task
    still asks for) and everything set before it; one that finds no place is left off, as a
    drafter leaves one off.  Returns the ids, and the footprints of everything the sheet's
    notes must keep off in their turn: the lettering set here, its arrows, and the line's
    labels still to come."""
    from roaddraft.tasks.bulk import _at, _ok
    from roaddraft.tasks.spec_v1 import DRAFTING_SPEC_V1
    from roaddraft.verify.context import Context
    from roaddraft.verify.legibility import overlap_depth, reference_items, sheet_items, text_quad
    D = task.brief.deliverable
    name = D["sheets"][0]["name"]
    align = Alignment.from_dict(task.brief.design["alignments"][task.brief.alignment_name])
    sheet = session.doc.sheet_by_ref(name)
    vp = sheet.viewports[0]
    view, fpi, twist = vp.transform(), float(vp.feet_per_inch), float(vp.rotation_deg)
    frame = vp.paper_bbox()
    L, lane, kind = float(p["length"]), float(p["lane"]), p["kind"]
    for layer, color, linetype, weight, description in PAPER_LAYERS:
        if layer not in session.doc.layers:
            _ok(session.execute("create_layer", {"name": layer, "color": color, "linetype": linetype,
                                                 "lineweight_mm": weight, "description": description}),
                f"layer {layer}")
    # what the lettering keeps off: the sheet as it stands, and the line's labels still to come
    ctx = Context.build(session.doc, task.truth, DRAFTING_SPEC_V1)
    sv = ctx.sheets[0]
    taken = [it.quad for it in sheet_items(ctx, sv) + reference_items(ctx, sv)]
    view_twist = float(D.get("view_rotation") or 0.0)
    for row in task.truth.labels:
        quad = text_quad(view.to_paper(row["position"]), row["content"], row["height"] / fpi,
                         row["rotation_deg"] + view_twist, row["halign"], row["valign"])
        # (a curve's number stands in a ring: the ring is kept clear too)
        taken.append(text_quad_grow(quad, 0.16) if row["kind"] == "mc" else quad)
    sh = D["sheets"][0]
    if sh.get("curves") and sh.get("curve_table_position"):
        from roaddraft.tasks.generator import _table_size
        tw, th = _table_size(align, sh["curves"], D["curve_table_columns"],
                             D["text_heights"]["sheet_table_in"])
        x, y = sh["curve_table_position"]
        taken.append([[x, y - th], [x + tw, y - th], [x + tw, y], [x, y]])
    na = sh.get("north_arrow") or DRAFTING_SPEC_V1["sheet"]["north_arrow"]
    ax, ay = na["position"]
    taken.append([[ax - 1.7, ay - 1.7], [ax + 1.7, ay - 1.7], [ax + 1.7, ay + 1.7], [ax - 1.7, ay + 1.7]])
    made: List[str] = []

    def heading(d: float) -> float:
        _pt, direction, _i = align.station_to_xy(float(align.begin_station) + min(max(d, 0.0), L), 0.0)
        return float(direction) + twist

    def upright(deg: float) -> float:
        deg = (deg + 180.0) % 360.0 - 180.0
        return deg - 180.0 if deg > 90.0 else deg + 180.0 if deg <= -90.0 else deg

    def square(d: float) -> float:
        """The turn of a label lettered square to the line: read from the right of the
        sheet, and the same way all along a road that swings a little either side of level."""
        deg = (heading(d) + 90.0 + 180.0) % 360.0 - 180.0
        return deg - 180.0 if deg > 100.0 else deg + 180.0 if deg <= -80.0 else deg

    def paper(d: float, off: float) -> List[float]:
        return [float(v) for v in view.to_paper(_at(align, d, off))]

    def clear(quad, gap: float = GAP_IN, among: Optional[Sequence] = None) -> bool:
        xs, ys = [q[0] for q in quad], [q[1] for q in quad]
        if min(xs) < frame[0] + 0.15 or max(xs) > frame[2] - 0.15 \
                or min(ys) < frame[1] + 0.15 or max(ys) > frame[3] - 0.15:
            return False
        grown = text_quad_grow(quad, gap)
        return not any(overlap_depth(grown, other) > 0.0 for other in (taken if among is None else among))

    def put(at: Sequence[float], content: str, height: float, rotation: float, halign: str = "center",
            force: bool = False, gap: float = GAP_IN) -> bool:
        quad = text_quad(list(at), content, height, rotation, halign, "middle")
        if not force and not clear(quad, gap):
            return False
        made.extend(_ok(session.execute("place_text", {
            "space": name, "position": [_r(at[0], 3), _r(at[1], 3)], "content": content,
            "height": height, "rotation_deg": _r(rotation), "halign": halign, "valign": "middle",
            "layer": "S-ANNO-NOTE"}), f"lettering {content!r}")["created"])
        taken.append(quad)
        return True

    def stations(lo: float, hi: float, every: float = 25.0) -> List[float]:
        """Places along a stretch to try a label at, the middle first, off the whole stations
        (a tick and a number stand at each)."""
        begin = float(align.begin_station)
        out = []
        k = math.ceil((begin + lo) / every)
        while k * every <= begin + hi:
            if (k * every) % 100.0 not in (0.0,):
                out.append(k * every - begin)
            k += 1
        mid = (lo + hi) / 2.0
        return sorted(out, key=lambda d: abs(d - mid))

    #: the stretches a side road takes, each side: nothing of the road's own is lettered there
    taken_by = {key: [_street_cut(p, key, st, 8.0) for st in _streets_on(p, key)] for key, _s in SIDES}

    def off_roads(d: float, keys: Sequence[str] = ("L", "R")) -> bool:
        return not any(a < d < c for key in keys for a, c in taken_by[key])

    def width_label(sign: float, inner: Callable, outer: Callable, lo: float, hi: float) -> None:
        for d in stations(lo + 15.0, hi - 15.0):
            w = outer(d) - inner(d)
            if w < 1.9 or not off_roads(d):
                continue
            text = f"{w:g}’" if abs(w - round(w, 1)) < 1e-6 else f"{w:.1f}’"
            if put(paper(d, sign * (inner(d) + outer(d)) / 2.0), text, TEXT_IN, upright(heading(d))):
                return

    def along(a: Sequence[float], c: Sequence[float]) -> float:
        return upright(math.degrees(math.atan2(c[1] - a[1], c[0] - a[0])))

    #: the middle of the first lane each side: where the route, the line and the directions are lettered
    centre = (lane + 6.0) if kind == "divided" else 0.5 * lane
    zero = lambda d: 0.0
    for key, sign in SIDES:
        s = p["sides"][key]
        b, row = _bounds(p, key), _row(p, key)
        edge = b[-1]
        if p["median"]:  # a median is no lane: its inside shoulder is lettered
            width_label(sign, lambda d: lane - p["median"]["shoulder"], b[0], 0.0, L)
        else:
            width_label(sign, zero, b[0], 0.0, L)
        for i, strip in enumerate(s["strips"]):
            pts = strip["w"]
            if strip["label"]:  # each stretch of it at one width
                flat = [(a, c) for (a, va), (c, vc) in zip(pts, pts[1:]) if va > 0.0 and vc == va and c - a > 60.0]
                for a, c in flat[:2]:
                    width_label(sign, b[i], b[i + 1], a, c)
            # where each taper begins and ends: its plus station, square to the line, off the edge
            for d in strip["marks"]:
                if 10.0 < d < L - 10.0:
                    for out in (0.32, 0.8, 1.2):
                        if put(paper(d, sign * (edge(d) + out * fpi)), _plus(align, d), TEXT_IN, square(d), gap=0.1):
                            break
        # R/W, on the right of way, once in each half of the sheet
        for lo, hi in ((0.05 * L, 0.5 * L), (0.5 * L, 0.95 * L)):
            for d in stations(lo, hi, 50.0):
                off = row(d) + 0.15 * fpi if kind == "urban" else row(d) - 0.16 * fpi
                if off_roads(d, (key,)) and put(paper(d, sign * off), "R/W", TEXT_IN, upright(heading(d))):
                    break
        # F or C on the catch line, where the slope is fill and where it is cut
        c = s["catch"]
        if c:
            out = _fn(c["out"])
            for (a, word), (e, _next) in zip(c["kinds"], c["kinds"][1:] + [[L, ""]]):
                for d in stations(a + 20.0, e - 20.0):
                    if off_roads(d, (key,)) and put(paper(d, sign * (edge(d) + out(d) + 0.1 * fpi)), word, 0.1,
                                                    upright(heading(d))):
                        break
    # the route and the line's name along the line, and the direction of travel each side
    # (in a lane, at the height of the widths: a lane is under a quarter inch of paper)
    route = f"ROUTE {p['route']}"
    for text, lo, hi in ((route, 0.05 * L, 0.5 * L), (f'"{align.name}" LINE', 0.5 * L, 0.95 * L)):
        for d, off in ((d, off) for d in stations(lo, hi) for off in (-centre, centre)):
            if off_roads(d) and put(paper(d, off), text, TEXT_IN, upright(heading(d))):
                break
    # each side road's name, in the road itself past its returns
    for st in p["streets"]:
        for key in _street_sides(st):
            sign = -1.0 if key == "L" else 1.0
            near = _row(p, key)(st["at"])
            done = False
            for share in (0.5, 0.75, 0.3):
                for part in (0.25, -0.25):
                    if not done and put(paper(st["at"] + part * st["width"], sign * (near + share * st["past"])),
                                        st["name"], TEXT_IN, square(st["at"])):
                        done = True
            if done:
                break
    rp = p["ramp"]
    if rp:  # the ramp's name, along the ramp
        sign = -1.0 if rp["side"] == "L" else 1.0
        off = _ramp_off(rp)
        lo, hi = _ramp_span(rp, L)
        for share in (0.6, 0.45, 0.75):
            d = rp["nose"] + (hi - lo) * share * (1.0 if rp["ahead"] else -1.0)
            mid = lambda q: sign * (off(q) + rp["width"] / 2.0)
            if put(paper(d, mid(d)), rp["name"], TEXT_IN, along(paper(d - 20.0, mid(d - 20.0)), paper(d + 20.0, mid(d + 20.0)))):
                break
    fr = p["frontage"]
    if fr:
        sign = -1.0 if fr["side"] == "L" else 1.0
        for d in stations(0.3 * L, 0.8 * L):
            if put(paper(d, sign * (fr["off"] + fr["width"] * 0.75)), fr["name"], TEXT_IN, upright(heading(d))):
                break
    for d in stations(0.3 * L, 0.9 * L):
        if not off_roads(d):
            continue
        _pt, direction, _i = align.station_to_xy(float(align.begin_station) + d, 0.0)
        az = (90.0 - float(direction)) % 360.0
        ahead = "NESW"[int(((az + 45.0) % 360.0) // 90.0)]
        back = "NESW"[("NESW".index(ahead) + 2) % 4]
        rot = heading(d)
        # each word with its arrow beside it, drawn in outline, pointing the way the traffic
        # runs; the pair is set where both words and both arrows stand clear
        side = math.radians(upright(rot))
        shape = ((-0.17, -0.03), (0.03, -0.03), (0.03, -0.075), (0.17, 0.0), (0.03, 0.075),
                 (0.03, 0.03), (-0.17, 0.03))
        pair = []
        for sign, word, turn in ((1.0, f"{ahead}B", 0.0), (-1.0, f"{back}B", 180.0)):
            at = paper(d, sign * centre)
            a = math.radians(rot + turn)
            ox, oy = at[0] + 0.42 * math.cos(side), at[1] + 0.42 * math.sin(side)
            pts = [[_r(ox + x * math.cos(a) - y * math.sin(a), 3), _r(oy + x * math.sin(a) + y * math.cos(a), 3)]
                   for x, y in shape]
            box = text_quad([ox, oy], "MM", TEXT_IN, upright(rot), "center", "middle")
            pair.append((at, word, pts, box))
        if not all(clear(text_quad(list(at), word, TEXT_IN, upright(rot), "center", "middle")) and clear(box)
                   for at, word, _pts, box in pair):
            continue
        for at, word, pts, box in pair:
            put(at, word, TEXT_IN, upright(rot), force=True)
            made.extend(_ok(session.execute("draw_polyline", {"space": name, "vertices": pts, "closed": True,
                                                              "layer": "S-ANNO-SYMB"}), "arrow")["created"])
            taken.append(box)
        break
    # a letter on each buried utility, and on the pole line
    marks = [(ln["kind"], _line_off(p, ln)) for ln in p["lines"]]
    po = p["poles"]
    if po:
        marks.append(("OH", lambda d, s=(-1.0 if po["side"] == "L" else 1.0), r=_row(p, po["side"]): s * (r(d) - po["in"])))
    for word, off in marks:
        for lo, hi in ((0.08 * L, 0.45 * L), (0.55 * L, 0.92 * L)):
            for d in stations(lo, hi):
                if put(paper(d, off(d)), word, 0.1, upright(heading(d))):
                    break
    # a match line at each end of the sheet's stretch, with the sheet it matches
    for d, other, out in ((0.0, p["before"], -1.0), (L, p["after"], 1.0)):
        left, right = _row(p, "L")(d) + 0.45 * fpi, _row(p, "R")(d) + 0.45 * fpi
        a, c = paper(d, -left), paper(d, right)
        made.extend(_ok(session.execute("draw_line", {"space": name, "start": [_r(a[0], 3), _r(a[1], 3)],
                                                      "end": [_r(c[0], 3), _r(c[1], 3)],
                                                      "layer": "S-ANNO-MTCH"}), "match line")["created"])
        for off in (-0.62 * left, 0.62 * right, -0.3 * left, 0.3 * right, -0.85 * left, 0.85 * right):
            if put(paper(d + out * 0.16 * fpi, off), f"MATCH LINE ({other})", TEXT_IN, square(d)):
                break
    # the note block, in a corner of the frame clear of the road and of what stands round it
    busy = []
    for q in rects(p, align, sh["viewport"]):
        busy.append([[q[0], q[1]], [q[2], q[1]], [q[2], q[3]], [q[0], q[3]]])
    for o in p["buildings"]:
        pts = [view.to_paper(pt) for pt in _rect(align, o["d"], (-1.0 if o["side"] == "L" else 1.0) * o["off"],
                                                 o["len"], o["depth"])]
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        busy.append([[min(xs), min(ys)], [max(xs), min(ys)], [max(xs), max(ys)], [min(xs), max(ys)]])
    lines = ["NOTE:"] + list(p["note"])
    wide = max(len(t) for t in lines) * TEXT_IN * 0.62
    for x, y in ((frame[0] + 0.9, frame[3] - 0.5), (frame[0] + 0.9, frame[1] + 1.2),
                 (frame[2] - wide - 7.0, frame[3] - 0.5), ((frame[0] + frame[2] - wide) / 2.0, frame[3] - 0.5),
                 ((frame[0] + frame[2] - wide) / 2.0, frame[1] + 1.2), (frame[0] + 9.0, frame[3] - 0.5),
                 (frame[0] + 9.0, frame[1] + 1.2)):
        block = [[x - 0.1, y - 0.75], [x + wide, y - 0.75], [x + wide, y + 0.15], [x - 0.1, y + 0.15]]
        if not clear(block) or not clear(block, among=busy):
            continue
        put((x, y), lines[0], TITLE_IN, 0.0, "left", force=True)
        made.extend(_ok(session.execute("draw_line", {
            "space": name, "start": [_r(x, 3), _r(y - 0.13, 3)], "end": [_r(x + 0.66, 3), _r(y - 0.13, 3)],
            "layer": "S-ANNO-NOTE"}), "the note's underline")["created"])
        for n, text in enumerate(lines[1:]):
            put((x, y - 0.32 - 0.22 * n), text, TEXT_IN, 0.0, "left", force=True)
        break
    return made, taken


def text_quad_grow(quad, by: float):
    """A footprint grown ``by`` on every side (it is a rectangle, turned or not, its corners
    in order round it)."""
    (x0, y0), (x1, y1), _q2, (x3, y3) = quad
    along = math.hypot(x1 - x0, y1 - y0) or 1.0
    up = math.hypot(x3 - x0, y3 - y0) or 1.0
    ux, uy = (x1 - x0) / along * by, (y1 - y0) / along * by
    vx, vy = (x3 - x0) / up * by, (y3 - y0) / up * by
    return [[q[0] + a * ux + b * vx, q[1] + a * uy + b * vy]
            for q, (a, b) in zip(quad, ((-1, -1), (1, -1), (1, 1), (-1, 1)))]


__all__ = ["LAYOUT_VERSION", "KINDS", "FEATURES", "DESIGN_LAYERS", "TOPO_LAYERS", "PAPER_LAYERS",
           "CALLOUT_LAYER", "TEXT_IN", "NOTE_PLACES", "GAP_IN", "NOTE_GAP_IN", "STUB_PAST_FT", "names",
           "plan", "outline", "rects", "detail", "draw_design", "draw_topo", "note_rows", "letter"]
