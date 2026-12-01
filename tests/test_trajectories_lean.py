"""The lean copy of a training conversation (``roaddraft.trajectories.lean``;
training fix plan, Stage 3 item 3, for Stage 4's arm C): the narration cut to
the shown work the audits read, the calls, the answers and the id as they
were, and nothing a call rests on lost."""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import pytest

from roaddraft.eval import taskset as tasksets
from roaddraft.trajectories import conversations as cv
from roaddraft.trajectories import grounded, lean, reasoning

PLACE = ("On C-101 the model's extents fall between y 9.585 and y 13.057, and the usable area runs "
         "from x 0.5 to 33.5 and y 1.75 to 21.5. The table's position is its top-left corner; put it "
         "a quarter inch inside the top-left corner of the usable area: 0.5 + 0.25 = 0.75 and "
         "21.5 - 0.25 = 21.25. The engine's own curve table is the standard one, so only the layer "
         "is named: align_CURVE-DATA.")
FRAME = ("The head gave the viewport's frame: 31.593 by 20.994 in, centred at x 17.7, y 11, so it "
         "runs from x 17.7 - 31.593 / 2 = 1.903 to 17.7 + 31.593 / 2 = 33.496 and from "
         "y 11 - 20.994 / 2 = 0.503 to 11 + 20.994 / 2 = 21.497. Set it at the bottom-left corner "
         "instead and, with the table 21.247 - 20.575 = 0.672 in high, 0.503 + 0.25 + 0.672 = 1.425. "
         "T-1 runs 618.323 ft from x 10683.48 to x 11301.269: 11301.269 - 10683.48 = 617.789 ft east.")
SIDE = ("Along the side of the bearing at T-2, TX-266 from (23.8404, 10.6285) to (25.3432, 10.4346), "
        "a run of 25.3432 - 23.8404 = 1.5028 in x and 10.4346 - 10.6285 = -0.1939 in y, it spans "
        "23.8404 * 1.5028 - 10.6285 * 0.1939 = 33.7665 to 25.3432 * 1.5028 - 10.4346 * 0.1939 = 36.0625.")
DEED = ("The compass rule holds the POB and moves each corner by its share of the misclosure. "
        "Run to corner 2: 53.94. Corner 2: E 8022.3892 - 0.073 * 53.94 / 1133.1007 = 8022.3857; "
        "N 16240.0689 - 0.2088 * 53.94 / 1133.1007 = 16240.059. "
        "Run to corner 3: 53.94 + 233.0107 = 286.9507.")
CREST = ("VC-2 is a crest: A = 5.7 %, L = 500 ft, K = 87.7193. A sight line touching the curve is "
         "3.5 ft above the road w = sqrt(2 * 350 * K) either side of where it touches: "
         "2 * 350 * 87.7193 = 61403.51. sqrt(61403.51) = 247.7973. 2 * 247.7973 = 495.5946. That is "
         "within the curve's 500 ft.")
GRADE = ("Its points on the sheet, between 18217.88 and 18317.88: 18217.88 rounds up to 18225, a "
         "whole 25; 18225 + 25 = 18250. 17850 on VC-1, x = 17850 - 17813.51 = 36.49: "
         "628.2604 + 4.5996 * 36.49 / 100 = 629.9388. On the grid a station is at "
         "x = station / 50 - (17850 / 50 - 1 = 356).")
TEXTS = (PLACE, FRAME, SIDE, DEED, CREST, GRADE)


def test_a_narration_is_cut_to_its_sums_a_line_a_sentence():
    assert lean.lean_text(PLACE) == "0.5 + 0.25 = 0.75; 21.5 - 0.25 = 21.25"
    assert lean.lean_text(DEED) == (
        "E 8022.3892 - 0.073 * 53.94 / 1133.1007 = 8022.3857; "
        "N 16240.0689 - 0.2088 * 53.94 / 1133.1007 = 16240.059\n"
        "53.94 + 233.0107 = 286.9507")


def test_a_step_keeps_the_letter_of_its_axis_and_its_unit():
    assert lean.lean_text(FRAME) == (
        "x 17.7 - 31.593 / 2 = 1.903; 17.7 + 31.593 / 2 = 33.496; "
        "y 11 - 20.994 / 2 = 0.503; 11 + 20.994 / 2 = 21.497\n"
        "21.247 - 20.575 = 0.672 in; 0.503 + 0.25 + 0.672 = 1.425\n"
        "11301.269 - 10683.48 = 617.789 ft")


def test_in_x_is_the_axis_a_run_was_taken_along_not_inches():
    assert lean.lean_text(SIDE) == (
        "25.3432 - 23.8404 = 1.5028 in x; 10.4346 - 10.6285 = -0.1939 in y; "
        "23.8404 * 1.5028 - 10.6285 * 0.1939 = 33.7665; 25.3432 * 1.5028 - 10.4346 * 0.1939 = 36.0625")
    # inches, then the next step's axis
    assert lean.lean_text("It is 3 + 2 = 5 in x 1 + 1 = 2 along.") == "3 + 2 = 5 in; x 1 + 1 = 2"


def test_square_roots_and_roundings_are_shown_work_too():
    assert lean.lean_text(CREST) == ("2 * 350 * 87.7193 = 61403.51\nsqrt(61403.51) = 247.7973\n"
                                     "2 * 247.7973 = 495.5946")
    assert lean.lean_text(GRADE) == (
        "18217.88 rounds up to 18225, a whole 25; 18225 + 25 = 18250\n"
        "x = 17850 - 17813.51 = 36.49; 628.2604 + 4.5996 * 36.49 / 100 = 629.9388\n"
        "17850 / 50 - 1 = 356")
    # a sum whose result is rounded is one step: neither form loses its number
    joined = "The first is at x = 17850 + 367.88 = 18217.88 rounds up to 18225, a whole 25, on the grid."
    assert lean.lean_text(joined) == "x = 17850 + 367.88 = 18217.88 rounds up to 18225, a whole 25"


@pytest.mark.parametrize("text", [
    "See what the document holds first: its sheets, layers and design.",
    "BASE:ALIGN-1 has 2 tangents. Letter the bearing and length of each at its middle, on align_MAIN-anno.",
    "TB-001 takes up x 0.75 to 5.65 and y 20.578 to 21.25 on C-101, clear above the plan at y 13.057.",
    "Done.", ""])
def test_a_turn_that_works_nothing_out_says_nothing(text):
    assert lean.lean_text(text) == ""


@pytest.mark.parametrize("text, kept", [
    ("It is a 3 + 2 = 5 ft strip.", "3 + 2 = 5 ft"),           # the article is no axis
    ("So I 3 + 2 = 5 it.", "3 + 2 = 5"),
    ("At the max 3 + 2 = 5 in wide.", "3 + 2 = 5 in"),          # a word's last letter is no axis
    ("x 3 + 2 = 5 starts it.", "x 3 + 2 = 5"),                  # the text's first letter is
    ("(y 3 + 2 = 5) and [N 1 + 1 = 2].", "y 3 + 2 = 5; N 1 + 1 = 2"),
    ("It ends 3 + 2 = 5 inside the frame.", "3 + 2 = 5"),       # no unit in a longer word
    ("About 3 + 2 = 5 ftlbs.", "3 + 2 = 5"),
])
def test_a_letter_or_a_unit_is_kept_only_where_it_stands_alone(text, kept):
    assert lean.lean_text(text) == kept


@pytest.mark.parametrize("text", TEXTS)
def test_the_cut_keeps_every_step_the_audits_read_and_states_nothing_new(text):
    cut = lean.lean_text(text)
    for form in lean.forms():
        assert [m.group(0) for m in form.finditer(cut)] == [m.group(0) for m in form.finditer(text)]
    assert grounded.worked_sums(cut) == grounded.worked_sums(text) != []
    # no number the narration did not state, and none twice that it stated once
    assert not Counter(grounded.numbers_in(cut)) - Counter(grounded.numbers_in(text))
    assert len(cut) < len(text)
    assert lean.lean_text(cut) == cut   # a lean text is its own cut


# ------------------------------------------------------------ a conversation

def _call(n: int, name: str, arguments: dict) -> dict:
    return {"id": f"call_{n:04d}", "type": "function", "function": {"name": name, "arguments": arguments}}


def _answer(n: int, name: str, **more) -> dict:
    return {"role": "tool", "tool_call_id": f"call_{n:04d}",
            "content": json.dumps(dict({"ok": True, "name": name}, **more), separators=(",", ":"))}


def _made(cid: str = "D1-000001-aaaaaaaaaaaa.vague", closing: str = "") -> dict:
    """A conversation in the converter's shape: a read, a broken call and its
    correction, a harness note, a placement worked out, the closing submit."""
    messages = [
        {"role": "system", "content": "You are drafting."},
        {"role": "user", "content": "Place the curve table on C-101."},
        {"role": "assistant", "content": "See what the sheet holds first.",
         "tool_calls": [_call(1, "get_sheet_state", {"sheet": "C-101"})]},
        _answer(1, "get_sheet_state", usable=[0.5, 1.75, 33.5, 21.5]),
        {"role": "assistant", "content": "Put it at 0.5 + 0.25 = 0.75 on the wrong sheet.", "weight": 0,
         "tool_calls": [_call(2, "place_curve_table", {"space": "C-999", "position": [0.75, 21.25]})]},
        {"role": "tool", "tool_call_id": "call_0002",
         "content": '{"ok":false,"name":"place_curve_table","error":{"message":"no sheet C-999"}}'},
        {"role": "user", "content": "[harness] 2 faults before the run stops."},
        {"role": "assistant", "content": PLACE,
         "tool_calls": [_call(3, "place_curve_table", {"space": "C-101", "position": [0.75, 21.25]})]},
        _answer(3, "place_curve_table", created=["TB-001"]),
        {"role": "assistant", "content": closing,
         "tool_calls": [_call(4, "submit", {"note": "Placed the curve table at 0.75, 21.25 on C-101."})]},
    ]
    header = {"task_id": cid.split(".")[0], "taskset": "d1-train", "task_type": "curve-table",
              "level": "vague", "tools_sha256": "sha256:made", "prompt_tokens": [900, 1200, 1500, 1800]}
    return {"format": cv.FORMAT, "id": cid, "header": header, "messages": messages}


def test_the_lean_copy_changes_the_narration_and_nothing_else():
    conv = _made(closing="TB-001 is clear above the plan.")
    before = json.dumps(conv)
    copy, tally = lean.lean_conversation(conv)
    assert json.dumps(conv) == before   # the original is not touched
    assert (copy["format"], copy["id"]) == (conv["format"], conv["id"])
    assert list(copy) == list(conv)     # the id stays the second key, where the card reads it
    assert len(copy["messages"]) == len(conv["messages"])
    for was, now in zip(conv["messages"], copy["messages"]):
        if was["role"] != "assistant":
            assert now == was
            continue
        assert {k: v for k, v in now.items() if k != "content"} == {k: v for k, v in was.items() if k != "content"}
        assert now["content"] == lean.lean_text(was["content"])
    said = [m["content"] for m in copy["messages"] if m["role"] == "assistant"]
    assert said == ["", "0.5 + 0.25 = 0.75", "0.5 + 0.25 = 0.75; 21.5 - 0.25 = 21.25", ""]
    # the broken turn is still context and never a target; the note is the call's own argument
    assert [m.get("weight") for m in copy["messages"] if m["role"] == "assistant"] == [None, 0, None, None]
    assert copy["messages"][-1]["tool_calls"][0]["function"]["arguments"]["note"].startswith("Placed the curve table")
    # the header is the original's, marked; the server's counts of the original's requests are not carried
    assert copy["header"] == dict({k: v for k, v in conv["header"].items() if k != "prompt_tokens"},
                                  narration="lean")
    assert tally == {"turns": 4, "cut": 4, "silent": 2, "steps": 3,
                     "chars": sum(len(m["content"]) for m in conv["messages"] if m["role"] == "assistant"),
                     "chars_lean": sum(map(len, said))}


def test_a_closing_report_given_as_text_is_kept_whole():
    conv = _made()
    conv["messages"][-1] = {"role": "assistant", "content": "Placed the table 0.25 in inside the corner."}
    copy, tally = lean.lean_conversation(conv)
    assert copy["messages"][-1] == conv["messages"][-1]
    assert tally["turns"] == 4 and tally["cut"] == 3


def test_a_conversation_reads_back_as_turns_for_the_audit():
    turns = lean.turns_of(_made())
    assert [t["n"] for t in turns] == [1, 2, 3, 4]
    assert [[c["name"] for c in t["assistant"]["tool_calls"]] for t in turns] == [
        ["get_sheet_state"], ["place_curve_table"], ["place_curve_table"], ["submit"]]
    assert turns[0]["results"] == [{"ok": True, "name": "get_sheet_state", "usable": [0.5, 1.75, 33.5, 21.5]}]
    assert turns[1]["assistant"]["fault"] == {"role": "broken"} and not turns[1]["results"][0]["ok"]
    assert "fault" not in turns[2]["assistant"] and turns[2]["assistant"]["text"] == PLACE
    assert turns[3]["results"] == []   # the harness note is no turn, and a submit's answer is never shown
    assert turns[2]["assistant"]["tool_calls"][0]["params"] == {"space": "C-101", "position": [0.75, 21.25]}


def test_a_broken_turn_is_left_out_of_the_findings_and_what_it_showed_still_counts():
    conv = _made()
    copy, _ = lean.lean_conversation(conv)
    # the narration repeats two numbers no answer of this made conversation shows; the cut drops them
    assert [(f["turn"], f["path"], f["value"]) for f in lean.findings(conv, [])] == [
        (3, "say", 9.585), (3, "say", 13.057)]
    assert lean.findings(copy, []) == [] and lean.lost(conv, copy, []) == []
    # 0.75 is worked out in the broken turn and used after it; what that turn got wrong (a sheet
    # nothing named, a y not worked out yet) is the fault's own, found once the turn is not marked
    for m in copy["messages"]:
        m.pop("weight", None)
    assert [(f["turn"], f["path"], f["value"]) for f in lean.findings(copy, [])] == [
        (2, "space", "C-999"), (2, "position[1]", 21.25)]


# ------------------------------------------------------------ a reference, held to the keep rule

def _task(taskset: str, ttype: str, n: int = 0):
    rows = [e for e in tasksets.load(taskset)["tasks"] if e["task_type"] == ttype]
    return tasksets.task_from_entry(rows[n])


@pytest.fixture(scope="module")
def reference(tmp_path_factory):
    """A grounded reference whose calls rest on sums: a curve table placed on
    a training sheet.  The episode file, its conversation and its tools."""
    tmp = tmp_path_factory.mktemp("reference")
    row = grounded.record_task(_task("d1-train", "curve-table"), "vague", out_root=tmp)
    assert row["kept"]
    conv, defs = cv.convert_episode(row["path"], "d1-train")
    return Path(row["path"]), conv, defs


def test_the_turns_read_back_are_the_turns_the_episode_recorded(reference):
    path, conv, _ = reference
    recorded = [r for r in map(json.loads, path.read_text().splitlines()) if r["type"] == "turn"]
    turns = lean.turns_of(conv)
    assert len(turns) == len(recorded)
    for got, was in zip(turns, recorded):
        assert got["assistant"]["tool_calls"] == [{"name": c["name"], "params": c["params"]}
                                                  for c in was["assistant"]["tool_calls"]]
    for got, was in zip(turns[:-1], recorded[:-1]):
        assert got["assistant"]["text"] == was["assistant"]["text"]
        assert [r.get("ok") for r in got["results"]] == [r.get("ok") for r in was["results"]]


def test_a_references_lean_copy_passes_the_keep_rule_it_was_kept_by(reference):
    _, conv, defs = reference
    copy, tally = lean.lean_conversation(conv)
    said = [m["content"] for m in copy["messages"] if m["role"] == "assistant"]
    assert tally["steps"] >= 2 and any(said) and tally["chars_lean"] < tally["chars"] / 4
    # what is left is sums: no word of the narration
    assert not re.findall(r"[A-Za-z]{3,}", " ".join(said))
    assert grounded.audit(conv["messages"][1]["content"], defs, lean.turns_of(copy)) == []
    assert lean.findings(conv, defs) == lean.findings(copy, defs) == []
    assert lean.lost(conv, copy, defs) == []


def test_a_probe_tasks_lean_copy_is_held_to_its_familys_audit(tmp_path):
    """A striping plan's no-passing zones rest on square roots, which only the
    reasoning audit reads."""
    task = tasksets.task_from_entry(tasksets.load("train-striping")["tasks"][0], level="vague")
    row = reasoning.record_task(task, "vague", out_root=tmp_path)
    assert row["kept"]
    conv, defs = cv.convert_episode(row["path"], "train-striping")
    assert conv["header"]["harness"] == "probe"
    copy, tally = lean.lean_conversation(conv)
    said = "\n".join(m["content"] for m in copy["messages"] if m["role"] == "assistant")
    assert "sqrt(" in said and set(re.findall(r"[A-Za-z]{3,}", said)) == {"sqrt"}
    assert lean.lost(conv, copy, defs) == [] and lean.findings(copy, defs) == []
    assert reasoning.audit(conv["messages"][1]["content"], defs, lean.turns_of(copy)) == []


def test_a_cut_that_loses_shown_work_is_caught_and_the_conversation_left_whole(reference, tmp_path, monkeypatch):
    _, conv, defs = reference
    tools = {conv["header"]["tools_sha256"]: {"definitions": defs}}
    src = tmp_path / "d1-train-vague.jsonl"
    src.write_text(json.dumps(conv, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    sound = lean.lean_file(src, tmp_path / "sound.jsonl", tools)
    assert (sound["conversations"], sound["whole"], sound["whole_examples"]) == (1, 0, [])
    assert json.loads((tmp_path / "sound.jsonl").read_text())["header"]["narration"] == "lean"

    # a cut that does not know a sum when it sees one: the table's position has nothing under it
    monkeypatch.setitem(lean._CACHE, "forms", lean.forms()[1:])
    copy, _ = lean.lean_conversation(conv)
    assert not any(m["content"] for m in copy["messages"] if m["role"] == "assistant")
    gone = lean.lost(conv, copy, defs)
    assert gone and {f["tool"] for f in gone} == {"place_curve_table"}
    tally = lean.lean_file(src, tmp_path / "caught.jsonl", tools)
    assert tally["whole"] == 1 and tally["whole_examples"][0][0] == conv["id"]
    assert tally["chars_lean"] == tally["chars"] and tally["cut"] == tally["steps"] == 0
    # written as recorded, so the folder is not short a conversation and holds no bare call
    assert (tmp_path / "caught.jsonl").read_text(encoding="utf-8") == src.read_text(encoding="utf-8")
    # with no tools the copy is not held to the rule: the cut is written as it comes
    unheld = lean.lean_file(src, tmp_path / "unheld.jsonl")
    assert unheld["whole"] == 0 and unheld["chars_lean"] == 0


# ------------------------------------------------------------ a folder

def _folder(path: Path, files: dict) -> Path:
    """A conversations folder as ``convert`` leaves it, of made conversations."""
    path.mkdir(parents=True)
    sets = {}
    for name, ids in files.items():
        lines = [json.dumps(_made(i), ensure_ascii=False, separators=(",", ":")) for i in ids]
        (path / name).write_text("".join(line + "\n" for line in lines), encoding="utf-8")
        sets[name[:-len(".jsonl")]] = {"file": name, "kept": len(ids), "taskset": "d1-train"}
    (path / "tools.json").write_text(json.dumps({"sha256:made": {"count": 0, "definitions": []}}) + "\n")
    (path / "summary.json").write_text(json.dumps({"format": cv.FORMAT, "git_commit": "abc", "sets": sets}) + "\n")
    return path


def _ids(path: Path) -> list:
    return [json.loads(line)["id"] for line in path.read_text(encoding="utf-8").splitlines()]


def test_the_lean_folder_holds_the_same_files_ids_and_order(tmp_path):
    files = {"d1-train-vague.jsonl": ["D1-3.vague", "D1-1.vague", "D1-2.vague"],
             "d1-train-vague-faults.jsonl": ["D1-1.vague.faults"],
             "train-qa-vague.jsonl": ["TR-9.vague", "TR-4.vague"]}
    source = _folder(tmp_path / "training", files)
    logged = []
    made = lean.run(source, audit=False, log=logged.append)
    out = tmp_path / "training-lean"
    assert made["out"] == str(out) == str(lean.default_out(source))
    assert sorted(p.name for p in out.iterdir()) == sorted(list(files) + ["summary.json", "tools.json"])
    for name, ids in files.items():
        assert _ids(out / name) == _ids(source / name) == ids   # line for line: a draw pairs the two
        for was, now in zip((source / name).read_text().splitlines(), (out / name).read_text().splitlines()):
            assert json.loads(now) == lean.lean_conversation(json.loads(was))[0]
    assert (out / "tools.json").read_bytes() == (source / "tools.json").read_bytes()
    summary = json.loads((out / "summary.json").read_text())
    # the conversion's pins stay the summary's own; the cut's stand beside them
    assert summary["narration"] == "lean" and summary["git_commit"] == "abc"
    assert summary["lean"]["source"] == str(source) and summary["lean"]["audit"] is False
    assert {"made_at", "git_commit", "git_dirty", "seconds"} <= set(summary["lean"])
    assert list(summary["sets"]) == [name[:-len(".jsonl")] for name in files]
    tally = summary["sets"]["d1-train-vague"]
    assert tally["kept"] == 3 and tally["lean"]["conversations"] == 3 and tally["lean"]["audit"] is False
    assert tally["lean"]["chars_lean"] < tally["lean"]["chars"] and tally["lean"]["whole"] == 0
    assert lean.totals(made["files"])["conversations"] == 6 and len(logged) == 3
    # the source is as it was
    assert sorted(p.name for p in source.iterdir()) == sorted(list(files) + ["summary.json", "tools.json"])
    assert "narration" not in json.loads((source / "d1-train-vague.jsonl").read_text().splitlines()[0])["header"]


def test_a_set_cut_earlier_keeps_its_file_and_its_tally(tmp_path):
    source = _folder(tmp_path / "training", {"d1-train-vague.jsonl": ["D1-1.vague"],
                                             "d1-train-real-vague.jsonl": ["D1-7.vague"]})
    out = tmp_path / "lean"
    first = lean.run(source, out, sets=["d1-train-real-*"], audit=False, log=None)
    assert list(first["files"]) == ["d1-train-real-vague.jsonl"]
    assert list(json.loads((out / "summary.json").read_text())["sets"]) == ["d1-train-real-vague"]
    stamp = json.loads((out / "summary.json").read_text())["sets"]["d1-train-real-vague"]["lean"]
    second = lean.run(source, out, sets=["d1-train-vague.jsonl"], audit=False, log=None)
    assert list(second["files"]) == ["d1-train-vague.jsonl"]
    sets = json.loads((out / "summary.json").read_text())["sets"]
    assert set(sets) == {"d1-train-vague", "d1-train-real-vague"}
    assert sets["d1-train-real-vague"]["lean"] == stamp and (out / "d1-train-real-vague.jsonl").exists()
    # a file the source's summary does not describe is cut and described all the same
    (source / "extra-vague.jsonl").write_text((source / "d1-train-vague.jsonl").read_text())
    third = lean.run(source, out, sets=["extra-*"], audit=False, log=None)
    assert third["summary"]["sets"]["extra-vague"]["lean"]["conversations"] == 1


def test_lean_does_not_write_over_its_source_and_needs_something_to_cut(tmp_path):
    source = _folder(tmp_path / "training", {"d1-train-vague.jsonl": ["D1-1.vague"]})
    before = (source / "d1-train-vague.jsonl").read_bytes()
    with pytest.raises(ValueError):
        lean.run(source, source, audit=False, log=None)
    with pytest.raises(FileNotFoundError):
        lean.run(source, tmp_path / "lean", sets=["no-such-*"], audit=False, log=None)
    (source / "tools.json").unlink()
    with pytest.raises(FileNotFoundError):   # the keep rule reads the tool definitions
        lean.run(source, tmp_path / "lean", log=None)
    assert (source / "d1-train-vague.jsonl").read_bytes() == before
    assert cv.main(["lean", "--source", str(source), "--out", str(source), "--no-audit"]) == 2


def test_the_cli_converts_and_cuts_and_cuts_a_folder_again_to_the_same_bytes(tmp_path, capsys):
    src, out = tmp_path / "src", tmp_path / "out"
    for level in cv.LEVELS:
        index = grounded.record("d1-train", src / f"d1-train-{level}", level=level,
                                types=["curve-table", "layer-setup"], limit=4)
        assert index["kept"] == 4
    assert cv.main(["convert", "--set", "d1-train", "--source", str(src), "--out", str(out),
                    "--jobs", "1", "--lean"]) == 0
    said = capsys.readouterr().out
    assert "8 conversations written to" in said and "8 lean conversations written to" in said
    cut = tmp_path / "out-lean"
    names = ["d1-train-explicit.jsonl", "d1-train-vague.jsonl"]
    assert sorted(p.name for p in cut.glob("*.jsonl")) == names
    for name in names:
        assert _ids(cut / name) == _ids(out / name) and len(_ids(cut / name)) == 4
    summary = json.loads((cut / "summary.json").read_text())
    tally = summary["sets"]["d1-train-vague"]
    assert tally["kept"] == 4 and tally["by_type"] == json.loads((out / "summary.json").read_text())[
        "sets"]["d1-train-vague"]["by_type"]
    held = tally["lean"]
    assert held["audit"] is True and held["whole"] == 0 and held["conversations"] == 4
    assert 0 < held["chars_lean"] < held["chars"] and held["steps"] > 0
    lines = [json.loads(line) for line in (cut / "d1-train-vague.jsonl").read_text().splitlines()]
    assert all(c["header"]["narration"] == "lean" for c in lines)
    assert all(m["content"] == lean.lean_text(m["content"])
               for c in lines for m in c["messages"] if m["role"] == "assistant")

    # the pass by itself, on the folder, its two files at once: the same bytes
    again = tmp_path / "again"
    assert cv.main(["lean", "--source", str(out), "--out", str(again), "--jobs", "2"]) == 0
    assert "8 lean conversations written to" in capsys.readouterr().out
    for name in names:
        assert (again / name).read_bytes() == (cut / name).read_bytes()
    assert (again / "tools.json").read_bytes() == (out / "tools.json").read_bytes()
    # one file of it, named as the trainer names its sets
    one = tmp_path / "one"
    assert cv.main(["lean", "--source", str(out), "--out", str(one), "--sets", "*-vague.jsonl"]) == 0
    assert [p.name for p in one.glob("*.jsonl")] == ["d1-train-vague.jsonl"]
    assert list(json.loads((one / "summary.json").read_text())["sets"]) == ["d1-train-vague"]

    # a conversion of one level cuts the file it wrote and no other, into the folder it is given
    named = tmp_path / "named"
    assert cv.main(["convert", "--set", "d1-train", "--level", "explicit", "--source", str(src),
                    "--out", str(out), "--jobs", "1", "--lean", str(named)]) == 0
    assert "4 lean conversations written to" in capsys.readouterr().out
    assert [p.name for p in named.glob("*.jsonl")] == ["d1-train-explicit.jsonl"]
    assert (named / "d1-train-explicit.jsonl").read_bytes() == (cut / "d1-train-explicit.jsonl").read_bytes()
    assert list(json.loads((named / "summary.json").read_text())["sets"]) == ["d1-train-explicit"]
