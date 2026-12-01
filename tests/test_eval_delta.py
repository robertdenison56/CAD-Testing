"""The paired delta between two run reports (``roaddraft.eval.delta``): the number a training stage ends on."""
from __future__ import annotations

import json
import random

import pytest

from roaddraft.eval import delta as deltas
from roaddraft.eval.__main__ import main

KEY = {"model": "base", "provider": "openai", "effort": None, "dialect": "neutral", "mode": "single", "level": "vague"}


def _summary(run_id, means, key=None, types=None, **over):
    types = types or {t: ("letter" if t < "T3" else "sheet") for t in means}
    row = {"label": run_id, "key": dict(KEY, **(key or {})), "task_means": means, "task_types": types,
           "effective_mean": sum(means.values()) / len(means), "n_tasks": len(means), "errors": 0}
    s = {"run_id": run_id, "taskset": "d1-test", "rows": [row], "partial": False, "stale": [], "reverified": False,
         "pins": {"tools_sha256": "sha256:aaa", "instructions_sha256": "sha256:bbb"},
         "versions": {"verifier_version": ["d1-verify-v8"], "harness_version": ["e3-v3"]}}
    s.update(over)
    return s


BASE = _summary("base", {"T1": 50.0, "T2": 100.0, "T3": 0.0, "T4": 80.0})
RUN = _summary("ckpt", {"T1": 100.0, "T2": 90.0, "T3": 60.0, "T4": 80.0, "T9": 100.0}, key={"model": "ckpt"})


def test_the_delta_is_paired_on_the_tasks_both_ran():
    d = deltas.delta(RUN, BASE)
    o = d["all"]
    assert o["n_tasks"] == 4 and d["only_run"] == ["T9"] and d["only_base"] == []
    assert o["gap"] == 25.0 and (o["base_mean"], o["run_mean"]) == (57.5, 82.5)
    assert (o["better"], o["worse"], o["same"]) == (2, 1, 1)
    assert (o["base_full"], o["run_full"], o["gained_full"], o["lost_full"]) == (1, 1, 1, 1)
    assert o["ci_low"] <= o["gap"] <= o["ci_high"]
    by = {t["task_type"]: t for t in d["by_task_type"]}
    assert by["letter"]["gap"] == 20.0 and by["sheet"]["gap"] == 30.0 and by["letter"]["n_tasks"] == 2
    assert d["not_like_for_like"] == []                 # another model is what a delta is between
    assert deltas.delta(RUN, BASE) == d                 # the interval's seed is fixed


def test_what_is_not_like_for_like_is_listed():
    other = _summary("old", dict(BASE["rows"][0]["task_means"]), key={"level": "explicit", "thinking": "off"},
                     pins={"tools_sha256": "sha256:zzz", "instructions_sha256": "sha256:bbb"}, partial=True,
                     versions={"verifier_version": ["d1-verify-v7"], "harness_version": ["e3-v3"]})
    said = " | ".join(deltas.delta(RUN, other)["not_like_for_like"])
    for part in ("level: vague against explicit", "thinking: None against off", "tools_sha256", "verifier_version",
                 "the base is partial"):
        assert part in said
    assert "instructions_sha256" not in said and "harness_version" not in said
    assert "sets differ" in " ".join(deltas.delta(RUN, _summary("x", {"T1": 1.0}, taskset="d1-real"))["not_like_for_like"])


def test_runs_with_no_task_in_common_or_several_rows_are_refused():
    with pytest.raises(ValueError, match="share no task"):
        deltas.delta(RUN, _summary("far", {"Z1": 1.0}))
    two = _summary("two", {"T1": 1.0})
    two["rows"].append(dict(two["rows"][0], label="two · thinking off"))
    with pytest.raises(ValueError, match="2 rows"):
        deltas.delta(two, BASE)
    assert deltas.delta(two, BASE, row="thinking off")["run"]["label"] == "two · thinking off"


def test_the_command_reads_published_and_reported_folders_and_writes_both_files(tmp_path, capsys):
    (tmp_path / "run" / "report").mkdir(parents=True)
    (tmp_path / "run" / "report" / "summary.json").write_text(json.dumps(RUN))
    # a run folder also holds the runner's own summary, which has no rows
    (tmp_path / "run" / "summary.json").write_text(json.dumps({"run_id": "run", "groups": {}, "episodes": 4}))
    (tmp_path / "base").mkdir()
    (tmp_path / "base" / "summary.json").write_text(json.dumps(BASE))
    out = tmp_path / "delta.md"
    assert main(["delta", str(tmp_path / "run"), str(tmp_path / "base"), "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "# ckpt minus base" in text and "**Effective +25.0" in text and "1 task(s) only the run ran" in text
    assert "One run a side: the interval resamples the tasks" in text            # the runs' noise is not measured
    assert "| **all** | 4 | 57.5 | 82.5 | +25.0 |" in text and "Like for like" in text
    assert json.loads(out.with_suffix(".json").read_text())["all"]["gap"] == 25.0
    assert main(["delta", str(tmp_path / "none"), str(tmp_path / "base")]) == 1
    assert "no summary.json" in capsys.readouterr().err


def test_several_runs_a_side_pool_by_task_and_name_what_they_do_not_share():
    r1 = _summary("ckpt-r1", {"T1": 100.0, "T2": 80.0}, key={"model": "ckpt"})
    r2 = _summary("ckpt-r2", {"T1": 50.0, "T2": 80.0, "T3": 30.0}, key={"model": "ckpt"}, taskset="d1-dev-b")
    m = deltas.merge([r1, r2])
    row = m["rows"][0]
    assert row["task_means"] == {"T1": 75.0, "T2": 80.0, "T3": 30.0} and row["n_tasks"] == 3
    assert row["task_scores"] == {"T1": [100.0, 50.0], "T2": [80.0, 80.0], "T3": [30.0]}   # every run's, for the spread
    assert m["runs"] == 2 and m["taskset"] == "d1-test+d1-dev-b" and m["within"] == []
    assert deltas.merge([r1]) is r1
    odd = _summary("ckpt-r3", {"T1": 0.0}, key={"model": "other", "thinking": "off"})
    said = " | ".join(deltas.merge([r1, odd])["within"])
    assert "model: other against ckpt" in said and "thinking: off against None" in said
    assert deltas._mix_of("d1-real-dev+d1-real-dev-b") == "d1-real" and deltas._mix_of("d1-dev+d1-real-dev") is None
    d = deltas.delta(deltas.merge([r1, odd]), BASE)
    assert any(x.startswith("within the run's runs") for x in d["not_like_for_like"]) and d["run"]["runs"] == 2


def _turn(*calls):
    return {"assistant": {"tool_calls": [{"name": n, "params": p} for n, p, _ in calls]},
            "results": [r for _, _, r in calls]}


def test_the_episode_counts_find_a_repeated_call_the_drawing_s_own_deletions_and_the_claim():
    ok, bad = {"ok": True}, {"ok": False, "error": {"type": "x", "message": "no entity 'LN-9'"}}
    turns = [_turn(("find_entities", {"layer": "C"}, {"ok": True, "entities": [{"id": "LN-1"}, {"id": "BASE:LN-2"}]})),
             _turn(("draw_line", {"start": [0, 0]}, ok), ("find_entities", {}, {"ok": True, "entities": [{"id": "LN-7"}]})),
             _turn(("delete_entities", {"ids": ["LN-1", "LN-7"]}, ok)),
             _turn(("place_callout", {"target": "LN-9"}, bad), ("place_callout", {"target": "LN-9"}, bad),
                   ("place_callout", {"target": "LN-9"}, bad), ("submit", {"note": "Done: added 3 notes"}, ok))]
    c = deltas._episode_counts(turns)
    assert c == {"identical": 3, "deleted": 2, "own": 1, "note": "Done: added 3 notes"}   # LN-7 was read after a change
    assert deltas.CLAIMS_DONE.match("**Completed** the sheet") and not deltas.CLAIMS_DONE.match("Not done: no anchor")


def _three(run_id, per_task, **over):
    """Three runs of one file as one side: ``per_task`` gives each task's three scores."""
    return deltas.merge([_summary(f"{run_id}-r{k + 1}", {t: xs[k] for t, xs in per_task.items()}, **over)
                         for k in range(3)])


STEADY = {"T1": [50.0, 60.0, 70.0], "T2": [80.0, 80.0, 80.0], "T3": [0.0, 100.0, 50.0], "T4": [100.0, 100.0, 100.0]}


def test_the_interval_holds_the_runs_own_noise_task_by_task():
    base = _three("base", STEADY)
    d = deltas.delta(_summary("ckpt", {"T1": 60.0, "T2": 80.0, "T3": 50.0, "T4": 100.0}, key={"model": "ckpt"}), base)
    o = d["all"]
    # T1 varies by 100 and T3 by 2500 over the base's three runs; the run has one, as noisy: each a 16th of 4/3 of it
    assert o["gap"] == 0.0 and o["noise_sd"] == pytest.approx((100 / 12 + 2500 / 12) ** 0.5, abs=1e-3)
    assert o["noise_df"] == pytest.approx(2.2, abs=0.05) and o["noise_low"] < -40 and o["noise_high"] > 40
    assert o["noise_separated"] is False and d["noise"] == {"measured": True, "task_sd": 25.5, "own": 4, "lent": 4,
                                                           "typical": 0, "lent_by": None}
    assert d["own_gaps"] == {"run": {"all": None, "mix": None}, "base": {"all": [-22.5, 18.75, 3.75], "mix": None}}
    letter = {t["task_type"]: t for t in d["by_task_type"]}["letter"]
    assert letter["noise_sd"] == pytest.approx((100 / 3) ** 0.5, abs=1e-3)       # T1 alone: a quarter of 4/3 of 100
    text = deltas.render(d)
    assert "run-to-run spread, over the base's 3 runs, the run (one run) taken to be as noisy" in text
    assert "Each of the base's 3 runs read against its other runs: -22.5, +18.8, +3.8." in text
    # where the base never varied and the run scores otherwise, the run's spread is the typical task's (650)
    odd = deltas.delta(_summary("ckpt", {"T1": 60.0, "T2": 40.0, "T3": 50.0, "T4": 100.0}, key={"model": "ckpt"}), base)
    assert odd["noise"]["typical"] == 1 and odd["noise"]["lent"] == 3
    assert odd["all"]["noise_sd"] == pytest.approx((100 / 12 + 2500 / 12 + 650 / 16) ** 0.5, abs=1e-3)
    # each side's own runs, where both have them; one run a side measures nothing
    both = deltas.delta(deltas.merge([_summary("a1", {"T1": 0.0}), _summary("a2", {"T1": 100.0})]),
                        deltas.merge([_summary("b1", {"T1": 50.0}), _summary("b2", {"T1": 50.0})]))
    assert both["all"]["noise_sd"] == 50.0 and both["noise"]["own"] == 2 and both["all"]["gap"] == 0.0
    alone = deltas.delta(RUN, BASE)
    assert alone["all"]["noise_low"] is None and alone["noise"]["measured"] is False and alone["all"]["ci_low"] is not None


def test_a_file_read_against_itself_is_seldom_called_different():
    """The first interval called one base different from itself in three readings of six.  Here: 24 tasks that
    each score 0 or 100 by their own chance, one run against three, weighed alike and as ``d1-real`` weighs
    ``d1-real-dev`` (two types a quarter each on two tasks)."""
    tasks = [f"T{i:02d}" for i in range(24)]
    for weights in ([1 / 24] * 24, [0.125] * 4 + [0.025] * 20):
        rng, apart, trials = random.Random(7), 0, 600
        for _ in range(trials):
            chance = {t: rng.random() for t in tasks}
            draw = lambda t: 100.0 if rng.random() < chance[t] else 0.0        # noqa: E731
            run, base = {t: [draw(t)] for t in tasks}, {t: [draw(t) for _ in range(3)] for t in tasks}
            spread, _ = deltas.task_spread(run, base)
            gap = sum(w * (run[t][0] - sum(base[t]) / 3) for w, t in zip(weights, tasks))
            noise = deltas._noise(weights, spread, gap)
            apart += noise["low"] > 0 or noise["high"] < 0
        assert apart <= 0.07 * trials, (weights[0], apart)


def test_the_quantile_and_the_chance_are_the_tables():
    for p, df, want in ((0.975, 3, 3.182), (0.975, 10, 2.228), (0.975, 30, 2.042), (0.9975, 4, 5.598), (0.995, 6, 3.707)):
        assert deltas._t_quantile(p, df) == pytest.approx(want, rel=0.01)
    assert deltas._t_quantile(0.975, None) == pytest.approx(1.96, abs=0.001)
    assert deltas._t_quantile(0.975, 1) == deltas._t_quantile(0.975, 2)          # held to two degrees of freedom
    assert deltas.more_often(2, 50, 0, 100) == pytest.approx(1225 / 11175)       # both cases on the run's side
    assert deltas.more_often(4, 50, 1, 150) == pytest.approx(0.01446, abs=1e-5)
    assert deltas.more_often(0, 50, 3, 150) == 1.0 and deltas._chance(0.75) == "as often as not"
    assert deltas._chance(0.0142) == "1 in 70" and deltas._chance(1e-9) == "under 1 in 1,000,000"


def test_gate_a_has_three_answers_a_line():
    side = {"episodes": 100, "failed_share": 0.05, "stuck_episodes": 1, "not_submitted": 0, "own_deleted": 0,
            "own_deleted_episodes": 0, "done_at_zero": 0}
    tight = _three("base", {"T1": [50.0, 52.0, 48.0], "T2": [100.0, 98.0, 99.0], "T3": [0.0, 2.0, 1.0],
                            "T4": [80.0, 81.0, 79.0]})

    def gate(d, **run):
        d["behaviour"] = {"run": dict(side, **run), "base": dict(side, failed_share_by_run=[0.04, 0.05, 0.07])}
        return {x["line"]: x for x in deltas.gate_a(d)}

    # well above the base, beyond the runs' noise, and the episodes alike: every line passes
    up = deltas.delta(_summary("up", {"T1": 100.0, "T2": 100.0, "T3": 60.0, "T4": 90.0}, key={"model": "up"}), tight)
    lines = gate(up)
    assert {x["state"] for x in lines.values()} == {"pass"} and all(x["passed"] is True for x in lines.values())
    assert "Gate A **passes**." in deltas.render(dict(up, gate_a=list(lines.values()), behaviour=None))
    # past a line's number and inside the noise, or no rarer than chance: not settled
    lines = gate(up, failed_share=0.11, stuck_episodes=4, done_at_zero=1)
    assert [lines[k]["state"] for k in ("calls that fail", "episodes with one failure 3 times running",
                                        "submits at 0 that claim the work done")] == ["open"] * 3
    assert lines["calls that fail"]["passed"] is None and "its runs 4.0% to 7.0%" in lines["calls that fail"]["said"]
    assert "by chance 1 in 5" in lines["episodes with one failure 3 times running"]["said"]
    assert "Gate A is **not settled**: calls that fail" in deltas.render(dict(up, gate_a=list(lines.values()),
                                                                               behaviour=None))
    # past the worst of the base's own runs, or rarer than 1 in 20, and the drawing's own entities: a fail
    lines = gate(up, failed_share=0.13, stuck_episodes=9, done_at_zero=6, own_deleted=2, own_deleted_episodes=1,
                 not_submitted=2)
    assert {k for k, x in lines.items() if x["state"] == "fail"} == {
        "calls that fail", "episodes with one failure 3 times running", "the drawing's own entities deleted",
        "submits at 0 that claim the work done"}
    assert lines["episodes without a submit"]["state"] == "pass"                 # 2 in 100 more is allowed
    # the gap and a task type, beyond the noise
    down = deltas.delta(_summary("down", {"T1": 0.0, "T2": 60.0, "T3": 0.0, "T4": 80.0}, key={"model": "down"}), tight)
    lines = gate(down)
    assert lines["the paired gap"]["state"] == "fail" and "-22.5" in lines["the paired gap"]["said"]
    assert lines[deltas.TYPE_LINE]["state"] == "fail" and lines[deltas.TYPE_LINE]["said"] == "letter -44.5"
    assert "Gate A **fails**: the paired gap; no task type" in deltas.render(dict(down, gate_a=list(lines.values()),
                                                                                   behaviour=None))
    # the same scores against a base whose runs swing: the type is 20 down and inside the noise
    loose = _three("base", {"T1": [0.0, 100.0, 50.0], "T2": [100.0, 98.0, 99.0], "T3": [0.0, 2.0, 1.0],
                            "T4": [80.0, 81.0, 79.0]})
    lines = gate(deltas.delta(_summary("down", {"T1": 0.0, "T2": 60.0, "T3": 0.0, "T4": 80.0}, key={"model": "down"}), loose))
    assert lines[deltas.TYPE_LINE]["state"] == "open" and "inside the noise" in lines[deltas.TYPE_LINE]["said"]
    assert lines["the paired gap"]["state"] == "open"


def test_gate_a_does_not_settle_the_gap_from_one_run_a_side_and_says_what_it_cannot_tell():
    worse = deltas.delta(_summary("w", {"T1": 0.0, "T2": 70.0, "T3": 0.0, "T4": 80.0}, key={"model": "w"}), BASE)
    lines = deltas.gate_a(worse)                                                 # no episode files either
    assert lines[0]["state"] == "open" and "not measured" in lines[0]["said"]   # -15, and no run to measure by
    assert lines[1]["state"] == "open" and lines[1]["said"].startswith("letter -40.0")
    assert {x["state"] for x in lines[2:]} == {None} and {x["passed"] for x in lines} == {None}
    text = deltas.render(dict(worse, gate_a=lines))
    assert "Gate A is **not settled**: the paired gap" in text and "Cannot be told: calls that fail" in text


def test_the_command_lends_two_one_run_files_the_spread_of_other_runs(tmp_path, capsys):
    def folder(name, summary):
        (tmp_path / name).mkdir()
        (tmp_path / name / "summary.json").write_text(json.dumps(summary))
        return str(tmp_path / name)

    run, base = folder("run", RUN), folder("base", BASE)
    lent = [folder(f"n{k}", _summary(f"n{k}", {"T1": 50.0 + 10 * k, "T2": 100.0, "T3": 20.0 * k, "T4": 80.0}))
            for k in range(3)]
    assert main(["delta", run, base, "--noise-from", lent[0]]) == 1
    assert "--noise-from needs two runs or more" in capsys.readouterr().err
    out = tmp_path / "delta.md"
    assert main(["delta", run, base, "--out", str(out)] + [x for d in lent for x in ("--noise-from", d)]) == 0
    assert "over the runs `--noise-from` names, both sides taken to be as noisy" in capsys.readouterr().out
    d = json.loads(out.with_suffix(".json").read_text())
    assert d["all"]["noise_low"] is not None and d["noise"]["lent_by"] == "n0 + n1 + n2" and d["noise"]["own"] == 0
