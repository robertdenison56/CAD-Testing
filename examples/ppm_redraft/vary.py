"""Vary a redrafted PPM plan sheet: the same sheet on a line of its own.

    .venv/bin/python examples/ppm_redraft/vary.py PPM-130 --seed 1 --out DIR

A trial (2026-12-01), for sheets whose notes and labels are entered in their configs
(``callouts``, ``lettering``) and whose line is numbered from ``stations``.  The sheet is
digitised as run_ppm.py digitises it, then, before it is built:

* the line gets another name, and the route and the sheet other numbers;
* its stationing is shifted by a whole number of feet;
* its curves are redrawn: each radius moved a step from the published one (never the
  same, never far), each curve a little shorter, the length given back to the tangents,
  and a long tangent may take a flat curve of its own;
* everything in the plan keeps its station and offset and is laid on the new line.
  Letters, symbols and other small things move whole (turned with the road, never bent);
  long linework is bent point by point.  The radius changes are kept small against the
  offsets on the sheet, so a driveway stays a driveway;
* the view is turned (other bearings, the north arrow turned with it) and the datum moved
  (other coordinates);
* every note and label that names the line, the route or a station is lettered anew.

What stands outside the plan (title block, legends, details, lists) stays where it is.
"""
import argparse
import json
import math
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))

NAMES = ("C", "D", "E", "F", "G", "H", "K", "L", "M", "N", "R", "S", "T", "W", "C1", "D2", "E1",
         "F2", "G1", "H2", "K1", "L2", "M1", "N3", "R1", "S2", "T1", "W2")
ROUTES = (12, 16, 20, 29, 36, 41, 49, 65, 88, 89, 99, 108, 116, 128, 132, 140, 152, 162, 191, 299)
STEP_IN = 0.2            # long linework is bent at points this close (sheet inches)
SMALL_IN = 0.45          # a path this small moves whole
GROUP_IN = 2.6           # ... with its neighbours, when the group is no bigger than this


# ------------------------------------------------------------------ the line, on the sheet
class Road:
    """A line in sheet inches: pieces ``(start, heading, length, curvature)`` (curvature
    positive to the left), measured along from 0 and square off it (right positive), and
    run straight on past both ends."""

    def __init__(self, segs):
        self.segs = [(tuple(a), th, L, k) for a, th, L, k in segs]
        self.cum = [0.0]
        for _a, _th, L, _k in self.segs:
            self.cum.append(self.cum[-1] + L)
        self.L = self.cum[-1]

    @classmethod
    def from_elements(cls, elements):
        segs = []
        for e in elements:
            if e[0] == "tangent":
                a, b = e[1], e[2]
                segs.append((a, math.atan2(b[1] - a[1], b[0] - a[0]), math.dist(a, b), 0.0))
            else:
                a, b, c, r, mid = e[1], e[2], e[3], e[4], e[5]
                left = (mid[0] - a[0]) * (c[1] - a[1]) - (mid[1] - a[1]) * (c[0] - a[0]) > 0
                ra = math.atan2(a[1] - c[1], a[0] - c[0])
                rb = math.atan2(b[1] - c[1], b[0] - c[0])
                sweep = (rb - ra) % (2 * math.pi) if left else (ra - rb) % (2 * math.pi)
                segs.append((a, ra + (math.pi / 2 if left else -math.pi / 2), r * sweep,
                             (1.0 if left else -1.0) / r))
        return cls(segs)

    @classmethod
    def from_profile(cls, profile, start=(0.0, 0.0), heading=0.0):
        segs, a, th = [], tuple(start), heading
        for L, k in profile:
            segs.append((a, th, L, k))
            a, th = cls._point(a, th, k, L), th + k * L
        return cls(segs)

    @staticmethod
    def _point(a, th, k, t):
        if abs(k) < 1e-12:
            return (a[0] + t * math.cos(th), a[1] + t * math.sin(th))
        return (a[0] + (math.sin(th + k * t) - math.sin(th)) / k,
                a[1] - (math.cos(th + k * t) - math.cos(th)) / k)

    def profile(self):
        return [(L, k) for _a, _th, L, k in self.segs]

    def moved(self, turn, shift, about=(0.0, 0.0)):
        """This line turned by ``turn`` about ``about``, then shifted."""
        c, s = math.cos(turn), math.sin(turn)
        segs = []
        for a, th, L, k in self.segs:
            dx, dy = a[0] - about[0], a[1] - about[1]
            segs.append(((about[0] + c * dx - s * dy + shift[0], about[1] + s * dx + c * dy + shift[1]),
                         th + turn, L, k))
        return Road(segs)

    def _seg(self, s):
        s = min(max(s, 0.0), self.L)
        for i in range(len(self.segs)):
            if s <= self.cum[i + 1] + 1e-12:
                return self.segs[i], s - self.cum[i]
        return self.segs[-1], self.segs[-1][2]

    def heading(self, s):
        (a, th, L, k), t = self._seg(s)
        return th + k * t

    def place(self, s, o=0.0):
        """The point at distance ``s`` along and ``o`` to the right, and the heading there."""
        (a, th, L, k), t = self._seg(s)
        p, h = self._point(a, th, k, t), th + k * t
        over = s - min(max(s, 0.0), self.L)
        return ((p[0] + over * math.cos(h) + o * math.sin(h), p[1] + over * math.sin(h) - o * math.cos(h)), h)

    def project(self, p):
        """``(distance along, offset to the right, heading there)`` of a point."""
        best = None
        for i, (a, th, L, k) in enumerate(self.segs):
            if abs(k) < 1e-12:
                t = (p[0] - a[0]) * math.cos(th) + (p[1] - a[1]) * math.sin(th)
            else:
                c = (a[0] - math.sin(th) / k, a[1] + math.cos(th) / k)
                d = math.atan2(p[1] - c[1], p[0] - c[0]) - math.atan2(a[1] - c[1], a[0] - c[0])
                t = ((d + math.pi) % (2 * math.pi) - math.pi) / k
            tc = min(max(t, 0.0), L)
            f, h = self._point(a, th, k, tc), th + k * tc
            dist = math.dist(p, f)
            if best is None or dist < best[0]:
                o = (p[0] - f[0]) * math.sin(h) - (p[1] - f[1]) * math.cos(h)
                best = (dist, self.cum[i] + tc, o if abs(o) > 1e-12 or tc in (0.0, L) else 0.0, h)
        for end, (a, h), base, ahead in ((0, self.place(0.0)[::1], 0.0, False), (1, self.place(self.L), self.L, True)):
            t = (p[0] - a[0]) * math.cos(h) + (p[1] - a[1]) * math.sin(h)
            if (t > 0) == ahead and t != 0:
                o = (p[0] - a[0]) * math.sin(h) - (p[1] - a[1]) * math.cos(h)
                if abs(o) <= best[0] + 1e-9:
                    best = (abs(o), base + t, o, h)
        return best[1], best[2], best[3]

    def elements(self):
        """The line as alignfit gives it to the builder."""
        out = []
        for a, th, L, k in self.segs:
            b = self._point(a, th, k, L)
            if abs(k) < 1e-12:
                out.append(["tangent", list(a), list(b)])
            else:
                c = (a[0] - math.sin(th) / k, a[1] + math.cos(th) / k)
                out.append(["curve", list(a), list(b), list(c), 1.0 / abs(k), list(self._point(a, th, k, L / 2))])
        return out


def laid_over(new, old, step=0.5):
    """``new`` turned and shifted to lie on ``old`` as nearly as it can (least squares on
    points the same distance along both)."""
    n = max(4, int(old.L / step))
    P = [old.place(old.L * i / n)[0] for i in range(n + 1)]
    Q = [new.place(new.L * i / n)[0] for i in range(n + 1)]
    pc = (sum(p[0] for p in P) / len(P), sum(p[1] for p in P) / len(P))
    qc = (sum(q[0] for q in Q) / len(Q), sum(q[1] for q in Q) / len(Q))
    sxx = sum((q[0] - qc[0]) * (p[0] - pc[0]) + (q[1] - qc[1]) * (p[1] - pc[1]) for p, q in zip(P, Q))
    sxy = sum((q[0] - qc[0]) * (p[1] - pc[1]) - (q[1] - qc[1]) * (p[0] - pc[0]) for p, q in zip(P, Q))
    return new.moved(math.atan2(sxy, sxx), (pc[0] - qc[0], pc[1] - qc[1]), about=qc)


def new_profile(old, rng, fpi, bold=False):
    """Other curves for a line of the same length: ``[(length in, curvature 1/in)]``.
    ``bold`` moves each radius further from the published one (down to 0.6 of it, up to
    1.85) and shortens the curves more: a plainer change of shape, at more strain on the
    plan's far corners."""
    near, far, keep_lo, keep_hi = ((0.58, 0.72), (1.45, 1.85), 0.66, 0.86) if bold else \
        ((0.74, 0.88), (1.14, 1.38), 0.80, 0.96)
    prof = []
    for L, k in old.profile():                      # tangents traced in pieces are one tangent
        if prof and abs(k) < 1e-12 and abs(prof[-1][1]) < 1e-12:
            prof[-1] = (prof[-1][0] + L, 0.0)
        else:
            prof.append((L, k))
    out = []
    for i, (L, k) in enumerate(prof):
        if abs(k) < 1e-12:
            out.append([L, 0.0])
            continue
        r_ft = fpi / abs(k)
        f = rng.uniform(*near) if rng.random() < 0.5 else rng.uniform(*far)
        r_new = max(300.0, round(r_ft * f / 25.0) * 25.0)
        keep = L * rng.uniform(keep_lo, keep_hi)
        spare = L - keep
        share = rng.uniform(0.25, 0.75)
        if out and out[-1][1] == 0.0:
            out[-1][0] += spare * share
        else:
            out.append([spare * share, 0.0])
        out.append([keep, math.copysign(fpi / r_new, k)])
        out.append([spare * (1 - share), 0.0])
    merged = []
    for L, k in out:                                # the tangents either side of a curve join
        if merged and k == 0.0 and merged[-1][1] == 0.0:
            merged[-1][0] += L
        else:
            merged.append([L, k])
    final = []
    for L, k in merged:                             # a long tangent may take a flat curve
        if k == 0.0 and L * fpi > 700.0 and rng.random() < 0.7:
            r_ft = round(rng.uniform(2800.0, 6000.0) / 100.0) * 100.0
            arc = r_ft * math.radians(rng.uniform(4.0, 8.0)) / fpi
            if arc < L - 6.0:
                lead = rng.uniform(2.0, L - arc - 2.0)
                final += [[lead, 0.0], [arc, rng.choice((-1.0, 1.0)) * fpi / r_ft], [L - arc - lead, 0.0]]
                continue
        final.append([L, k])
    return [(L, k) for L, k in final if L > 1e-6]


# ------------------------------------------------------------------ what moves, and how
def _bbox(pts):
    xs = [q[0] for q in pts]; ys = [q[1] for q in pts]
    return (min(xs), min(ys), max(xs), max(ys))


class Relay:
    def __init__(self, old, new):
        self.old, self.new = old, new

    def point(self, p):
        s, o, h0 = self.old.project(p)
        q, h1 = self.new.place(s, o)
        return q, h1 - h0

    def whole(self, pts, centre=None, turn=True):
        """Points moved as one body: carried with their centre, turned with the road."""
        c = centre or ((min(q[0] for q in pts) + max(q[0] for q in pts)) / 2,
                       (min(q[1] for q in pts) + max(q[1] for q in pts)) / 2)
        q, d = self.point(c)
        cs, sn = (math.cos(d), math.sin(d)) if turn else (1.0, 0.0)
        return [(q[0] + cs * (p[0] - c[0]) - sn * (p[1] - c[1]), q[1] + sn * (p[0] - c[0]) + cs * (p[1] - c[1]))
                for p in pts], d

    def bent(self, pts):
        out = []
        for a, b in zip(pts, pts[1:]):
            n = max(1, int(math.ceil(math.dist(a, b) / STEP_IN)))
            out += [self.point((a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n))[0] for i in range(n)]
        out.append(self.point(pts[-1])[0])
        return out


PLAN_DESTS = ("aa01", "aa02", "bb01")
SHEET_DESTS = ("sheet:glyph", "sheet:line", "sheet:tag", "sheet:arrow", "sheet:match", "sheet:squiggle")


def relay_paths(dig, cfg, relay):
    """Lay the plan's linework on the new line; returns counts."""
    import ppmsheet
    regs = [tuple(b) for b in cfg.get("sheet_regions", [])]

    def in_region(pts):
        return any(all(b[0] <= x <= b[2] and b[1] <= y <= b[3] for x, y in pts) for b in regs)
    model = [p for p in dig["paths"] if p["dest"] in PLAN_DESTS]
    # the sheet's own items ride with the plan when they stand on it; a list or a legend
    # outside every region box, off the plan, stays where it is
    cell, reach = 0.25, 3
    occ = set()
    for p in model:
        for a, b in zip(p["pts"], p["pts"][1:]):
            n = max(1, int(math.dist(a, b) / cell) + 1)
            for i in range(n + 1):
                occ.add((int((a[0] + (b[0] - a[0]) * i / n) // cell), int((a[1] + (b[1] - a[1]) * i / n) // cell)))
    near = {(i + di, j + dj) for i, j in occ for di in range(-reach, reach + 1) for dj in range(-reach, reach + 1)}
    on_plan = lambda pts: any((int(q[0] // cell), int(q[1] // cell)) in near for q in pts)
    sheet = [p for p in dig["paths"] if p["dest"] in SHEET_DESTS and not in_region(p["pts"])]
    moving = model + sheet
    small = [p for p in moving if max(p["bbox"][2] - p["bbox"][0], p["bbox"][3] - p["bbox"][1]) < SMALL_IN]
    big = [p for p in moving if p not in small]
    counts = {"bent": 0, "whole": 0, "groups": 0, "still": 0}
    for g in ppmsheet.clusters(small, 0.075):
        pts = [q for p in g for q in p["pts"]]
        bb = _bbox(pts)
        groups = [g] if max(bb[2] - bb[0], bb[3] - bb[1]) <= GROUP_IN else [[p] for p in g]
        for grp in groups:
            gp = [q for p in grp for q in p["pts"]]
            if all(p["dest"] in SHEET_DESTS for p in grp) and not on_plan(gp):
                counts["still"] += len(grp)
                continue
            gb = _bbox(gp)
            centre = ((gb[0] + gb[2]) / 2, (gb[1] + gb[3]) / 2)
            # a tag (a number in a bubble) is carried but stays upright
            turn = not any(p["dest"] == "sheet:tag" for p in grp)
            for p in grp:
                p["pts"], _d = relay.whole(p["pts"], centre, turn)
                p["bbox"] = _bbox(p["pts"])
            counts["whole"] += len(grp); counts["groups"] += 1
    for p in big:
        if p["dest"] in SHEET_DESTS and not on_plan(p["pts"]):
            counts["still"] += 1
            continue
        p["pts"] = relay.bent(p["pts"])
        p["bbox"] = _bbox(p["pts"])
        counts["bent"] += 1
    return counts


def reword(text, old_name, new_name, shift, old_route=None, new_route=None):
    """A note or label with the line's new name, its stations moved, the route's new number."""
    text = text.replace(f'"{old_name}"', f'"{new_name}"')

    def station(m):
        st = int(m.group(1)) * 100 + int(m.group(2)) + shift
        return f"{st // 100}+{st % 100:02d}"
    text = re.sub(r"(?<![\d.+])(\d{1,3})\+(\d{2})(?!\d)", station, text)
    if old_route and new_route:
        text = re.sub(rf"\bROUTE {old_route}\b", f"ROUTE {new_route}", text)
    return text


def vary(pid, seed, out, sheet_no=None, bold=False):
    import ppmbuild
    import ppmsheet
    import run_ppm
    rng = random.Random(f"vary:{pid}:{seed}")
    pdf = run_ppm.sheets()[pid]
    cfg = json.loads((HERE / "configs" / f"{pid}.json").read_text())
    dig = ppmsheet.digitise(pid, f"{pdf.parent.name}/{pdf.name}", run_ppm.extract(pid, pdf), cfg)
    if len(dig["aligns"]) != 1 or not dig["aligns"][0].get("hinted"):
        raise SystemExit(f"{pid}: a sheet with one line numbered from its config is wanted")
    al, fpi = dig["aligns"][0], dig["fpi"]
    old = Road.from_elements(al["elements"])
    new = laid_over(Road.from_profile(new_profile(old, rng, fpi, bold)), old)
    relay = Relay(old, new)

    # ---- the line's own facts
    old_name, twist0 = al["name"], dig["twist"]
    name = rng.choice([n for n in NAMES if n != old_name])
    # whole hundreds: the ticks and numbers stay where the sheet left room for them
    shift = rng.choice((-1, 1)) * 100 * rng.randrange(9, 90)
    while al["begin_station"] + shift < 1000:
        shift = 100 * rng.randrange(9, 90)
    model0 = (round(rng.uniform(2000.0, 98000.0), -1), round(rng.uniform(2000.0, 98000.0), -1))
    labels = dig.get("lettering") or []
    old_route = next((m.group(1) for lab in labels for m in [re.search(r"\bROUTE (\d+)\b", lab["text"])] if m), None)
    new_route = rng.choice([r for r in ROUTES if str(r) != old_route]) if old_route else None
    sid = dig["fields"].get("sheet_id", "")
    m = re.match(r"^([A-Z]+)-(\d+)$", sid)
    if m:
        dig["fields"]["sheet_id"] = f"{m.group(1)}-{sheet_no or rng.choice([n for n in range(2, 40) if n != int(m.group(2))])}"

    # ---- the plan, laid on the new line
    counts = relay_paths(dig, cfg, relay)
    regs = [tuple(b) for b in cfg.get("sheet_regions", [])]
    in_reg = lambda q: any(b[0] <= q[0] <= b[2] and b[1] <= q[1] <= b[3] for b in regs)
    word = lambda t: reword(t, old_name, name, shift, old_route, new_route)
    for n, c in enumerate(dig["callouts"]):
        tips = [relay.point(t)[0] for t in c["tips"]]
        dx, dy = tips[0][0] - c["tips"][0][0], tips[0][1] - c["tips"][0][1]
        mv = lambda p: [p[0] + dx, p[1] + dy]
        end = mv(c["text_end"])
        leg = [mv(c["landing"][0]), mv(c["landing"][1])]
        elbow = leg[0] if math.dist(leg[1], end) < 1e-6 else leg[1]
        c.update(tips=[list(t) for t in tips], text_end=end, landing=leg, box=[*mv(c["box"][:2]), *mv(c["box"][2:])],
                 top=dict(c["top"], x=c["top"]["x"] + dx, y=c["top"]["y"] + dy), text=word(c["text"]))
        ids = []
        for k, t in enumerate([None] + tips):       # the leader as the builder's branch walk reads it
            pts = [tuple(end), tuple(elbow)] if t is None else [tuple(elbow), tuple(t)]
            if math.dist(pts[0], pts[1]) < 1e-9:
                continue
            ids.append(f"v{n}.{k}")
            dig["paths"].append({"id": ids[-1], "pts": pts, "lw": 0.24, "dash": None, "fill": False,
                                 "dest": "drop:leader", "bbox": _bbox(pts), "stroke": True})
        c["paths"], c["deco"] = ids, []
    for lab in labels:
        a = math.radians(lab["rot"])
        centre = (lab["x"] + lab["len"] / 2 * math.cos(a) - lab["ht"] / 2 * math.sin(a),
                  lab["y"] + lab["len"] / 2 * math.sin(a) + lab["ht"] / 2 * math.cos(a))
        lab["text"] = word(lab["text"])
        if in_reg(centre):
            continue                                # a detail's label: its words change, not its place
        (pt,), d = relay.whole([(lab["x"], lab["y"])], centre)
        lab.update(x=pt[0], y=pt[1], rot=lab["rot"] + math.degrees(d))

    # ---- the line itself
    al.update(name=name, elements=new.elements(), length=new.L, begin_station=al["begin_station"] + shift,
              stations=[s + shift for s in al["stations"]])
    # ---- bearings and coordinates: the view turned, the north arrow with it, the datum moved.
    # North points up or across the sheet, at least 15 degrees from where it pointed, and the
    # turned arrow stands clear of every note and label
    arrow = [p for p in dig["paths"] if p["dest"] == "sheet:north"]
    boxes = [c["box"] for c in dig["callouts"]]
    for lab in labels:
        a = math.radians(lab["rot"])
        corners = [(lab["x"] + u * math.cos(a) - v * math.sin(a), lab["y"] + u * math.sin(a) + v * math.cos(a))
                   for u in (0.0, lab["len"]) for v in (0.0, lab["ht"])]
        boxes.append(_bbox(corners))

    def turned(deg):
        bb = _bbox([q for p in arrow for q in p["pts"]])
        cx, cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
        t = math.radians(deg)
        return [[(cx + math.cos(t) * (x - cx) - math.sin(t) * (y - cy),
                  cy + math.sin(t) * (x - cx) + math.cos(t) * (y - cy)) for x, y in p["pts"]] for p in arrow]
    twist = None
    for _try in range(200):
        north = rng.uniform(20.0, 160.0)
        cand = round(north - 90.0, 2)
        if abs((cand - twist0 + 180.0) % 360.0 - 180.0) < 15.0:
            continue
        if arrow:
            ab = _bbox([q for pts in turned(cand - twist0) for q in pts])
            if any(ab[0] - 0.2 < b[2] and b[0] < ab[2] + 0.2 and ab[1] - 0.2 < b[3] and b[1] < ab[3] + 0.2 for b in boxes):
                continue
        twist = cand
        break
    if twist is None:
        raise SystemExit(f"{pid} seed {seed}: no direction for north leaves its arrow clear of the notes")
    if arrow:
        for p, pts in zip(arrow, turned(twist - twist0)):
            p["pts"] = pts
            p["bbox"] = _bbox(pts)
    dig["twist"], dig["model0"] = twist, model0
    dig["id"] = f"{pid}-v{seed}"

    out = Path(out)
    rep = ppmbuild.build(dig, out)
    from roaddraft.api.session import Session
    s = Session.load(out / rep["sheet_file"], out_dir=out)
    stem = Path(rep["sheet_file"]).stem
    s.query("render_sheet", {"sheet": rep["sheet"], "dpi": run_ppm.DPI, "path": str(out / f"{stem}.png")})
    s.query("print_pdf", {"space": rep["sheet"], "path": str(out / f"{stem}.pdf"), "paper": "sheet", "scale": 1})
    s.query("export_dxf", {"path": str(out / f"{stem}.dxf")})

    def facts(road, tw, begin):
        rows, st = [], begin
        for a, th, L, k in road.segs:
            az = (90.0 - math.degrees(th) + tw) % 360.0
            if abs(k) < 1e-12:
                rows.append({"kind": "tangent", "from": round(st, 2), "length_ft": round(L * fpi, 2), "azimuth": round(az, 3)})
            else:
                r = fpi / abs(k); delta = abs(k) * L
                rows.append({"kind": "curve", "from": round(st, 2), "radius_ft": round(r, 2), "hand": "L" if k > 0 else "R",
                             "delta_deg": round(math.degrees(delta), 3), "length_ft": round(L * fpi, 2),
                             "tangent_ft": round(r * math.tan(delta / 2), 2), "azimuth_in": round(az, 3)})
            st += L * fpi
        return rows
    record = {"source": pid, "seed": seed, "bold": bool(bold), "sheet": rep["sheet"], "files": rep,
              "line": {"was": old_name, "is": name}, "route": {"was": old_route, "is": new_route},
              "sheet_id": {"was": sid, "is": dig["fields"].get("sheet_id")},
              "station_shift_ft": shift, "begin_station": {"was": round(al["begin_station"] - shift, 2), "is": round(al["begin_station"], 2)},
              "view_twist_deg": {"was": twist0, "is": twist}, "datum": {"was": list(ppmbuild.MODEL0), "is": list(model0)},
              "elements": {"was": facts(old, twist0, al["begin_station"] - shift), "is": facts(new, twist, al["begin_station"])},
              "moved": counts, "notes": len(dig["callouts"]), "labels": len(labels)}
    (out / "variation.json").write_text(json.dumps(record, indent=1) + "\n")
    return record


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("sheet")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", required=True)
    ap.add_argument("--bold", action="store_true", help="move the radii further from the published ones")
    a = ap.parse_args(argv)
    rec = vary(a.sheet, a.seed, a.out, bold=a.bold)
    print(json.dumps({k: rec[k] for k in ("source", "seed", "sheet", "line", "route", "sheet_id", "station_shift_ft",
                                           "view_twist_deg", "datum", "moved", "notes", "labels")}))
    for side in ("was", "is"):
        for e in rec["elements"][side]:
            print(" ", side, e)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
