"""The paired delta between two run reports (``roaddraft.eval.delta``): the number a training stage ends on."""
from __future__ import annotations

import json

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


def test_gate_a_reads_each_line_and_says_what_it_cannot_tell():
    d = deltas.delta(RUN, BASE)
    side = {"episodes": 100, "failed_share": 0.05, "stuck_episodes": 1, "not_submitted": 0, "own_deleted": 0,
            "own_deleted_episodes": 0, "done_at_zero": 0}
    d["behaviour"] = {"run": dict(side), "base": dict(side)}
    assert all(x["passed"] for x in deltas.gate_a(d))
    d["behaviour"]["run"].update(failed_share=0.11, stuck_episodes=4, own_deleted=2, own_deleted_episodes=1)
    failed = {x["line"] for x in deltas.gate_a(d) if x["passed"] is False}
    assert failed == {"calls that fail", "episodes with one failure 3 times running", "the drawing's own entities deleted"}
    d["behaviour"] = None
    lines = deltas.gate_a(d)
    assert lines[0]["passed"] is True and {x["passed"] for x in lines[2:]} == {None}
    worse = deltas.delta(_summary("w", {"T1": 0.0, "T2": 70.0, "T3": 0.0, "T4": 80.0}, key={"model": "w"}), BASE)
    gate = {x["line"]: x for x in deltas.gate_a(worse)}
    assert gate["the paired gap"]["passed"] is False                                # -15
    assert gate["no task type loses 20 points with every task worse"]["passed"] is False   # letter: 50 to 0, 100 to 70
    assert "Gate A **fails**" in deltas.render(dict(worse, gate_a=deltas.gate_a(worse)))
