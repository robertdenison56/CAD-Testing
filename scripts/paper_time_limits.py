"""Scores under a shorter time limit (the paper's §5.7 and its figure).

Every ranked run recorded how long each turn took, and each episode's journal replays to
any point.  For a limit of T minutes an episode is ended as the harness ends one on its
clock: at the first turn boundary at or after T, with no turn started after it.

- D1 sets: the document as it then stood is graded by the same verifier at the vague
  prompt (``report.score_prefix``).  When nothing was drawn after T the recorded score
  stands and nothing is replayed.
- hard-pilots: a pilot's own check is not replayed.  The recorded pass stands when nothing
  was drawn after T; a pilot still drawing at T counts as failed, so those are lower bounds.

Reads benchmarks/runs/leaderboard.json for the eleven models with a full run on every set
and results/*/RUN/episodes for the trajectories.  Writes benchmarks/runs/time_limits.json.

    PYTHONPATH=src .venv/bin/python scripts/paper_time_limits.py
"""
import glob, json, statistics, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from roaddraft.eval.report import score_prefix          # noqa: E402
from roaddraft.eval.trajectory import read_episode      # noqa: E402

RUNS = ROOT / "benchmarks" / "runs"
LIMITS = [1, 2, 3, 5, 10, 20, 30]                       # minutes
HARNESS = {"get_task_brief", "run_check", "submit", "open_document"}


def clock(rec):
    """Each turn's start in seconds and the journal length once it is over."""
    at, length, rows = 0.0, 0, []
    for turn in rec["turns"]:
        start = at
        at += float(turn.get("elapsed_ms") or 0) / 1000
        calls = (turn.get("assistant") or {}).get("tool_calls") or []
        for call, res in zip(calls, turn.get("results") or []):
            if (isinstance(res, dict) and res.get("ok") and res.get("command_id") is not None
                    and call.get("name") not in HARNESS):
                length = max(length, int(res["command_id"]))
        rows.append((start, length))
    return rows, at


def episode(path, pilot):
    rec = read_episode(path)
    rows, total = clock(rec)
    final = rows[-1][1] if rows else 0
    recorded = float(rec["end"].get("effective_score") or 0)
    level = rec["header"].get("level", "vague")
    at, cache, replayed = {}, {}, False
    for T in LIMITS:
        seen = [length for start, length in rows if start < T * 60]
        prefix = seen[-1] if seen else 0
        if prefix >= final:
            at[T] = recorded
        elif pilot:
            at[T] = 0.0
        else:
            if prefix not in cache:
                cache[prefix] = score_prefix(rec["journal"], prefix, level)
            at[T], replayed = cache[prefix], True
    off = None
    if replayed:    # how far a whole replay on today's engine is from the recorded score
        full = score_prefix(rec["journal"], len(rec["journal"].get("entries") or []), level)
        off = abs(full - recorded)
    return {"at": at, "recorded": recorded, "minutes": total / 60, "off": off}


def main():
    board = json.load(open(RUNS / "leaderboard.json"))["overall"]["vague"]
    weights, out, offs = board["weights"], [], []
    for row in board["ranked"]:
        sets = {}
        for name, cell in row["sets"].items():
            folder = glob.glob(str(ROOT / "results" / "*" / cell["run_id"]))[0]
            eps = [episode(f, name == "hard-pilots")
                   for f in sorted(glob.glob(folder + "/episodes/*.jsonl"))]
            offs += [e["off"] for e in eps if e["off"] is not None]
            minutes = sorted(e["minutes"] for e in eps)
            sets[name] = {
                "run_id": cell["run_id"], "tasks": len(eps),
                "as_run": round(statistics.mean(e["recorded"] for e in eps), 2),
                "at": {str(T): round(statistics.mean(e["at"][T] for e in eps), 2) for T in LIMITS},
                "finished": {str(T): sum(e["minutes"] <= T for e in eps) for T in LIMITS},
                "median_minutes": round(statistics.median(minutes), 2),
                "max_minutes": round(minutes[-1], 2)}
            print(f"{row['label'][:34]:34s} {name:13s}", " ".join(
                f"{sets[name]['at'][str(T)]:5.1f}" for T in LIMITS), f"{sets[name]['as_run']:5.1f}",
                flush=True)
        total = sum(weights[s] for s in sets)
        overall = {str(T): round(sum(weights[s] * sets[s]["at"][str(T)] for s in sets) / total, 2)
                   for T in LIMITS}
        overall["as_run"] = round(sum(weights[s] * sets[s]["as_run"] for s in sets) / total, 2)
        out.append({"label": row["label"], "model": row["key"]["model"], "rank": row["rank"],
                    "overall": overall, "sets": sets})
    differ = [x for x in offs if x > 0.01]
    replay = {"episodes": len(offs), "off_the_recorded_score": len(differ),
              "mean_points_off": round(statistics.mean(differ), 2) if differ else 0.0,
              "max_points_off": round(max(differ), 2) if differ else 0.0}
    json.dump({"limits_min": LIMITS, "weights": weights, "models": out, "replay": replay},
              open(RUNS / "time_limits.json", "w"), indent=1)
    print("replay check:", replay)


if __name__ == "__main__":
    main()
