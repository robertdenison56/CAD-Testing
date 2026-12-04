"""The T1 smoke's training text: what the trainer feeds the model, against
what the serving engine sends (scripts/training_render.py, the trainer's
data path in scripts/training_lora.py).

No GPU, no jinja2, no tokenizers: the renders come from a fixture recorded
with transformers' ``apply_chat_template`` on Qwen3.5-9B's own template and
the prompts LM Studio's llama.cpp engine served for the same requests
(tests/fixtures/training_render_fixture.json), and tokens are characters.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((REPO / "tests" / "fixtures" / "training_render_fixture.json").read_text(encoding="utf-8"))


def _script(name):
    if str(REPO / "scripts") not in sys.path:
        sys.path.insert(0, str(REPO / "scripts"))
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module     # a dataclass looks its module up there
    spec.loader.exec_module(module)
    return module


tr = _script("training_render")
MSGS = FIXTURE["messages"]
TURNS = tr.assistant_indices(MSGS)          # 2, 4 (weight 0), 6, 10 (after the [harness] note)
NOTE = next(i for i, m in enumerate(MSGS) if m["role"] == "user" and m["content"].startswith("[harness]"))


def render(thinking):
    table = FIXTURE["renders"][thinking]
    return lambda messages, gen: table[f"{len(messages)}|{int(gen)}"]


def chars(text):
    """A tokenizer whose tokens are characters."""
    return [ord(c) for c in text], [(i, i + 1) for i in range(len(text))]


@pytest.mark.parametrize("thinking", ["off", "on"])
def test_the_template_engines_agree_on_every_request(thinking):
    # what the trainer renders before each turn is what LM Studio's engine served for that request
    for i in TURNS:
        assert render(thinking)(MSGS[:i], True) == FIXTURE["served"][thinking][str(i)]


@pytest.mark.parametrize("thinking", ["off", "on"])
def test_every_turn_is_trained_after_exactly_the_prompt_it_was_served(thinking):
    plan = tr.plan_segments(MSGS, render(thinking))
    held = {i: s for s in plan.segments for i in s.turns + s.masked}
    assert sorted(held) == TURNS and not plan.inconsistent
    for i in TURNS:
        assert held[i].text.startswith(FIXTURE["served"][thinking][str(i)])


def test_the_harness_note_splits_off_the_turns_before_it():
    # the note is a user message: in the whole conversation's render the turns before it lose their think
    # block, which the model had in its context when it wrote them
    whole = render("off")(MSGS, False)
    before = [i for i in TURNS if i < NOTE]
    assert all(not whole.startswith(FIXTURE["served"]["off"][str(i)]) for i in before)
    plan = tr.plan_segments(MSGS, render("off"))
    assert len(plan.segments) == 2
    first, last = plan.segments
    assert sorted(first.turns + first.masked) == before and last.turns == [i for i in TURNS if i > NOTE]
    assert last.text == whole


def test_the_targets_are_the_turns_text_and_calls_through_im_end():
    plan = tr.plan_segments(MSGS, render("off"))
    for seg in plan.segments:
        for (a, b), i in zip(seg.spans, seg.turns):
            target = seg.text[a:b]
            assert target.endswith(tr.IM_END) and "<think>" not in target
            assert target.startswith((MSGS[i]["content"] or "<tool_call>")[:20])
            # the next turn's prompt picks up right after this <|im_end|>
            assert seg.text[b:b + 1] == "\n"


def test_thinking_on_trains_the_close_of_the_think_block():
    plan = tr.plan_segments(MSGS, render("on"))
    seg = plan.segments[-1]
    a, b = seg.spans[-1]
    assert seg.text[a:b].startswith("\n</think>\n\n")


def test_a_weight_0_turn_is_context_and_never_a_target():
    plan = tr.plan_segments(MSGS, render("off"))
    broken = next(i for i in TURNS if MSGS[i].get("weight") == 0)
    seg = next(s for s in plan.segments if broken in s.masked)
    assert broken not in seg.turns
    ids, labels = tr.labels_for(seg.text, seg.spans, chars)
    trained = "".join(chr(t) for t, lab in zip(ids, labels) if lab != tr.IGNORE)
    call = '<parameter=text>\nTrue\n</parameter>'      # the broken call's own argument
    assert call in seg.text and call not in trained
    assert "The design is BASE:ALIGN-1" in trained     # the recovery is trained


def test_labels_are_exactly_the_spans():
    text = "abcdefghij"
    ids, labels = tr.labels_for(text, [(2, 4), (7, 10)], chars)
    assert "".join(chr(x) for x in labels if x != tr.IGNORE) == "cdhij"
    # a token straddling a span's start is context
    ids, labels = tr.labels_for("abcdef", [(1, 4)], lambda t: ([1, 2, 3], [(0, 2), (2, 4), (4, 6)]))
    assert labels == [tr.IGNORE, 2, tr.IGNORE]


def test_a_rendered_turn_reads_back_to_the_recorded_calls():
    plan = tr.plan_segments(MSGS, render("off"))
    for seg in plan.segments:
        for (a, b), i in zip(seg.spans, seg.turns):
            back = tr.parse_completion(seg.text[a:b], FIXTURE["tools"])
            want = [(c["function"]["name"], c["function"]["arguments"]) for c in MSGS[i]["tool_calls"]]
            assert [(c["name"]) for c in back["tool_calls"]] == [w[0] for w in want]
            for got, (_, args) in zip(back["tool_calls"], want):
                assert tr.same_value(got["arguments"], args), (got, args)
            assert back["content"] == MSGS[i]["content"].strip()


def test_python_literals_come_back_as_json_and_strings_stay_strings():
    # the template writes a scalar with Python's str() (True, None, 1250.0) and a list or object with tojson
    done = ("<tool_call>\n<function=place_label>\n<parameter=text>\nTrue\n</parameter>\n"
            '<parameter=style>\n{"bold": false, "note": null}\n</parameter>\n'
            "<parameter=station>\n1250.0\n</parameter>\n</function>\n</tool_call>\n"
            "<tool_call>\n<function=list_alignments>\n<parameter=include_references>\nFalse\n</parameter>\n"
            "</function>\n</tool_call><|im_end|>")
    calls = tr.parse_completion(done, FIXTURE["tools"])["tool_calls"]
    assert calls[0]["arguments"] == {"text": "True", "style": {"bold": False, "note": None}, "station": 1250.0}
    assert calls[1]["arguments"] == {"include_references": False}


def test_requests_carry_no_weight_and_string_arguments():
    sent = tr.strip_for_request(MSGS)
    assert all("weight" not in m for m in sent)
    for m in sent:
        for c in m.get("tool_calls") or []:
            assert isinstance(c["function"]["arguments"], str)
            json.loads(c["function"]["arguments"])
    assert MSGS[4]["weight"] == 0 and isinstance(MSGS[2]["tool_calls"][0]["function"]["arguments"], dict)


def test_same_value_takes_1_and_1_0_alike_but_not_true_and_1():
    assert tr.same_value({"a": [1, 2.0]}, {"a": [1.0, 2]})
    assert not tr.same_value(True, 1) and not tr.same_value({"a": 1}, {"a": 1, "b": None})


def test_the_nothink_template_always_closes_the_think_block():
    base = "{%- if add_generation_prompt %}\n    {{- '<|im_start|>assistant\\n' }}\n" + tr.GENERATION_SWITCH + "{%- endif %}"
    patched = tr.nothink_template(base)
    assert "enable_thinking" not in patched and tr.GENERATION_CLOSED in patched
    with pytest.raises(ValueError):
        tr.nothink_template(patched)


def test_the_fixture_was_rendered_from_the_checked_template():
    lora = _script("training_lora")
    assert lora.TEMPLATE_SHA256 in FIXTURE["about"]


def test_the_smoke_takes_the_longest_first_then_spreads_over_the_files():
    lora = _script("training_lora")
    convs = [{"id": f"{f}-{k}", "_file": f} for f in ("a.jsonl", "b.jsonl", "c.jsonl") for k in range(30)]
    lengths = {c["id"]: [1000 + n] for n, c in enumerate(convs)}
    pick = lora.smoke_pick(convs, lengths, n=50, longest=5)
    assert len(pick) == 50 and len({c["id"] for c in pick}) == 50
    assert [c["id"] for c in pick[:5]] == [f"c.jsonl-{k}" for k in (29, 28, 27, 26, 25)]
    counts = {f: sum(c["_file"] == f for c in pick[5:]) for f in ("a.jsonl", "b.jsonl", "c.jsonl")}
    assert max(counts.values()) - min(counts.values()) <= 1


def test_the_lora_targets_are_the_language_models_projections():
    import re
    lora = _script("training_lora")
    pat = re.compile(lora.TARGETS)
    hit = ["model.layers.3.self_attn.q_proj", "model.language_model.layers.0.linear_attn.in_proj_qkv",
           "model.layers.7.mlp.down_proj", "model.layers.0.linear_attn.out_proj"]
    miss = ["model.visual.blocks.0.attn.qkv", "lm_head", "model.layers.0.linear_attn.in_proj_a",
            "model.visual.blocks.3.mlp.linear_fc1"]
    assert all(pat.fullmatch(n) for n in hit) and not any(pat.fullmatch(n) for n in miss)


def _copies(seeds):
    """Four conversations a seed: both levels, each with a faulted copy."""
    return [{"id": f"D1-{s}-abc.{level}" + (".faults" if faulted else ""), "header": {"seed": s},
             "_file": f"d1-train-{level}" + ("-faults" if faulted else "") + ".jsonl"}
            for s in seeds for level in ("vague", "explicit") for faulted in (False, True)]


def test_a_validation_task_leaves_training_with_every_copy_of_it():
    lora = _script("training_lora")
    convs = _copies(range(10000, 10400))
    train, val = lora.split_validation(convs, 0.1, 24, seed=3407)
    held = {lora.task_key(c) for c in convs} - {lora.task_key(c) for c in train}
    assert 20 <= len(held) <= 60                       # about a tenth of 400 seeds
    assert len(train) == 4 * (400 - len(held))         # every copy of a held seed is out
    assert len(val) == 24 and {lora.task_key(c) for c in val} <= held
    assert not any(c["_file"].endswith("-faults.jsonl") for c in val)
    # the draw is on the seed alone: more data does not move a task across the line
    more, _ = lora.split_validation(convs + _copies(range(10400, 10500)), 0.1, 24, seed=3407)
    assert {lora.task_key(c) for c in train} <= {lora.task_key(c) for c in more}
    assert lora.split_validation(convs, 0.0, 24) == (convs, [])


def test_a_conversation_without_a_seed_is_keyed_by_its_id_before_the_level():
    lora = _script("training_lora")
    assert lora.task_key({"id": "TR-t03-deed-19000-fe70009b1d.vague.faults", "header": {}}) == "TR-t03-deed-19000-fe70009b1d"
    assert lora.task_key({"id": "x.vague", "header": {"seed": 0}}) == "seed:0"


def test_real_sheet_tasks_all_carry_seed_0_and_are_keyed_by_their_ids():
    lora = _script("training_lora")
    real = lambda i, tail: {"id": f"D1-000000-{i:012x}.{tail}", "_file": "d1-train-real-vague.jsonl",  # noqa: E731
                            "header": {"seed": 0, "generator_version": "real-v1"}}
    assert lora.task_key(real(7, "vague")) == lora.task_key(real(7, "explicit.faults")) == "D1-000000-000000000007"
    convs = [real(i, tail) for i in range(400) for tail in ("vague", "vague.faults")]
    train, val = lora.split_validation(convs, 0.1, 24, seed=3407)
    held = {lora.task_key(c) for c in convs} - {lora.task_key(c) for c in train}
    assert 20 <= len(held) <= 60 and len(train) == len(convs) - 2 * len(held)


def test_an_epochs_order_depends_only_on_the_seed_and_the_epoch():
    import argparse
    lora = _script("training_lora")
    rows = [{"id": f"c{k}#0", "tokens": 100 + k} for k in range(40)]
    args = argparse.Namespace(seed=3407, smoke=False)
    first = [r["id"] for r in lora.epoch_order(rows, args, 0)]
    assert first == [r["id"] for r in lora.epoch_order(rows[::-1], args, 0)]      # a resumed run's order
    assert first != [r["id"] for r in lora.epoch_order(rows, args, 1)]
    assert sorted(first) == sorted(r["id"] for r in rows)
    smoke = lora.epoch_order(rows, argparse.Namespace(seed=3407, smoke=True), 0)
    assert [r["tokens"] for r in smoke[:5]] == [139, 138, 137, 136, 135]


def test_a_sequence_past_the_limit_or_without_a_target_does_not_train():
    lora = _script("training_lora")
    rows = [{"id": "a#0", "conversation": "a", "tokens": 10, "trained": 3, "too_long": False, "untrained": False, "masked": 0},
            {"id": "a#1", "conversation": "a", "tokens": 99, "trained": 2, "too_long": True, "untrained": False, "masked": 0},
            {"id": "b#0", "conversation": "b", "tokens": 12, "trained": 0, "too_long": False, "untrained": True, "masked": 1}]
    assert [r["id"] for r in lora.usable(rows)] == ["a#0"]
    st = lora.stats(rows, [{"id": "a"}, {"id": "b"}])
    assert (st["kept"], st["dropped_too_long"], st["dropped_untrained"], st["tokens"], st["longest"]) == (1, 1, 1, 10, 10)


# ------------------------------------------------------------ the draw (FIX_PLAN.md Stage 3, item 7)

SEEDED = ("annotate-base", "annotate-sheet", "attach-reference", "bearings", "create-alignment", "curve-callouts",
          "curve-table", "draw-alignment", "layer-setup", "pavement", "pavement-edges", "pavement-widths",
          "plan-sheet", "sheet-setup", "stationing", "title-block")
REAL = ("real-alignment-data", "real-annotate-sheet", "real-attach-reference", "real-bearings", "real-callouts",
        "real-construction-callouts", "real-curve-table", "real-draw-alignment", "real-plan-sheet",
        "real-sheet-setup", "real-stationing", "real-title-block")
#: the 21 real training sheets: four of them are held out
REAL_SHEETS = tuple(f"PPM-{n}" for n in range(128, 151) if n not in (141, 143))
HELD = ("PPM-128", "PPM-145", "PPM-147", "PPM-149")
MIX = {"size": 200, "source": {"seeded": 0.4, "bulk": 0.25, "real": 0.35}}


def _task(task, taskset, task_type, real=False, text="", faults=True):
    """The copies of one task as the converter writes them: a reference at
    each level, each with a faulted copy."""
    out = []
    for level in ("vague", "explicit"):
        for broken in ((False, True) if faults else (False,)):
            header = {"task_id": task, "taskset": taskset, "task_type": task_type, "level": level,
                      "seed": 0 if real else int(task.split("-")[1]),
                      "generator_version": "real-v1" if real else "d1-v6"}
            if broken:
                header["injected"] = [{"kind": "argument_dropped"}]
            out.append({"id": f"{task}.{level}" + (".faults" if broken else ""), "header": header,
                        "_file": f"{taskset}-{level}" + ("-faults" if broken else "") + ".jsonl",
                        "messages": [{"role": "user", "content": text}]})
    return out


def _data():
    """``(conversations, sheet by task id)``: ten seeded tasks of each of the
    16 seeded eval types and of one training-only type, 60 bulk tasks, and
    one real task of each of the 12 real types on each of the 21 sheets,
    whose text names its sheet as a real sheet's file does."""
    convs, sheets = [], {}
    for k, ty in enumerate(SEEDED + ("plan-sheet-breaks",)):
        for i in range(10):
            convs += _task(f"D1-{10000 + 10 * k + i}-aaa", "d1-train", ty)
    for i in range(60):
        base = ("base-stationing", "base-bearings", "base-callouts")[i % 3]
        convs += _task(f"D1-{26000 + i}-bbb", "d1-train-bulk", base, text="SR 260 WIDENING")
    for s, sheet in enumerate(REAL_SHEETS):
        for t, ty in enumerate(REAL):
            task = f"D1-000000-{s:04x}{t:04x}"
            sheets[task] = sheet
            convs += _task(task, "d1-train-real", ty, real=True, text=f"Caltrans PPM {sheet}: STAGE 3 TH-5")
    return convs, sheets


def test_a_mix_is_met_share_by_share_and_the_report_says_so():
    from collections import Counter
    lora = _script("training_lora")
    convs, sheets = _data()
    kept, _ = lora.without_held_out(convs, sheets)
    spec = lora.check_mix(dict(MIX, type={"real-construction-callouts": 0.06, "plan-sheet-breaks": 0}, faulted=0.25))
    picked, report = lora.draw(kept, spec, seed=3407)
    assert report["unmet"] == [] and len(picked) == 200
    assert {s: (k["wanted"], k["got"]) for s, k in report["sources"].items()} == \
        {"seeded": (80, 80), "bulk": (50, 50), "real": (70, 70)}
    assert 2 * report["sheets"]["got"] >= 200                         # bulk and real sheets: at least half
    types = Counter(c["header"]["task_type"] for c in picked)
    assert types["real-construction-callouts"] == 12 and types["plan-sheet-breaks"] == 0   # as the spec lists them
    assert set(lora.EVAL_TYPES) <= set(types)                         # every eval type is in the draw
    assert report["eval_types"] == {"of": 28, "in_the_draw": 28, "missing": [], "by_counterpart_only": []}
    # the types the spec does not list share what is left of their source evenly
    assert {types[ty] for ty in SEEDED} == {5}
    rest = [types[ty] for ty in REAL if ty != "real-construction-callouts"]
    assert sum(rest) == 58 and max(rest) - min(rest) <= 1
    assert sorted(types[ty] for ty in ("base-stationing", "base-bearings", "base-callouts")) == [16, 17, 17]
    assert report["faulted"]["got"] == 50 == sum(1 for c in picked if lora.is_faulted(c))
    row = next(t for t in report["types"] if t["type"] == "real-construction-callouts")
    assert (row["share"], row["wanted"], row["got"], row["tasks"]) == (0.06, 12, 12, 17)


def test_a_draw_takes_one_copy_of_a_task_at_a_level_drawn_at_random():
    from collections import Counter
    lora = _script("training_lora")
    convs, sheets = _data()
    kept, _ = lora.without_held_out(convs, sheets)
    for spec in (None, lora.check_mix(MIX)):
        picked, report = lora.draw(kept, spec, seed=3407)
        keys = [lora.task_key(c) for c in picked]
        assert len(keys) == len(set(keys)) == (200 if spec else len({lora.task_key(c) for c in kept}))
        levels = Counter(c["header"]["level"] for c in picked)
        assert set(levels) == {"vague", "explicit"} and min(levels.values()) > 0.4 * len(picked)
        # a faulted copy for a third at most: here every task has one, so a third exactly
        assert sum(1 for c in picked if lora.is_faulted(c)) == len(picked) // 3 == report["faulted"]["got"]
        # the same seed draws the same copies whatever the order of the files, another seed others
        assert [c["id"] for c in lora.draw(kept[::-1], spec, seed=3407)[0]] == [c["id"] for c in picked]
        assert [c["id"] for c in lora.draw(kept, spec, seed=1)[0]] != [c["id"] for c in picked]
    # no faulted copy read, and one level only: every task at that level, none faulted
    vague = [c for c in kept if not lora.is_faulted(c) and c["header"]["level"] == "vague"]
    picked, report = lora.draw(vague, None, seed=3407)
    assert report["faulted"]["got"] == 0 and report["levels"] == {"vague": len(vague)} and len(picked) == len(vague)


def test_two_copies_a_draw_cannot_tell_apart_stop_it():
    lora = _script("training_lora")
    convs = _task("D1-10000-aaa", "d1-train", "bearings")
    with pytest.raises(SystemExit, match="two copies of seed:10000"):
        lora.draw(convs + [dict(convs[0], _file="d1-train-b-vague.jsonl")], None, seed=0)
    with pytest.raises(SystemExit, match="two tasks under one key"):
        lora.draw(convs + _task("D1-10000-ccc", "d1-train-b", "stationing"), None, seed=0)


def test_a_share_the_data_cannot_meet_stops_the_draw_with_nothing_to_train_on():
    lora = _script("training_lora")
    convs, sheets = _data()
    kept, _ = lora.without_held_out(convs, sheets)

    def unmet(spec, data=kept):
        picked, report = lora.draw(data, lora.check_mix(spec), seed=3407)
        assert (picked == []) == bool(report["unmet"])                # nothing is handed on from a draw that fell short
        return report["unmet"]

    assert unmet(MIX) == []
    # a source with fewer tasks than its share (60 bulk tasks)
    short = unmet(dict(MIX, source={"seeded": 0.25, "bulk": 0.5, "real": 0.25}))
    assert short == ["source bulk: wanted 100 (0.5 of 200), the data holds 60 task(s) it can take: that share "
                     "allows a draw of 120 at most"]
    # a type with fewer tasks than the share the spec lists (17 construction-callout tasks)
    assert unmet(dict(MIX, type={"real-construction-callouts": 0.1})) == \
        ["type real-construction-callouts: wanted 20 (0.1 of 200), the data holds 17 task(s) of it"]
    # an eval type the data does not hold
    no_notes = [c for c in kept if c["header"]["task_type"] != "real-construction-callouts"]
    assert unmet(MIX, no_notes) == ["eval type real-construction-callouts is not in the draw: the data holds no "
                                    "task of it or of base-notes, its counterpart on a bulked sheet"]
    # more faulted copies than the tasks drawn have
    assert unmet(dict(MIX, faulted=0.25), [c for c in kept if not lora.is_faulted(c)]) == \
        ["faulted copies: wanted 50 (0.25 of 200), 0 of the tasks drawn have one at their level"]
    # a source without a share takes its eval types out of the draw, and so does a draw too small to show them
    # (the bulked sheets of this data show three real types by their counterparts, whatever real sheets get)
    assert sum("has no share" in why for why in unmet(dict(MIX, size=40, source={"bulk": 1.0}))) == 16 + (12 - 3)
    small = unmet(dict(MIX, size=20))                                 # 8 seeded places, 7 real ones
    assert sum("fewer places than types" in why for why in small) == (16 - 8) + 4
    assert any(why.startswith("eval type real-title-block ") for why in small)
    assert not any(why.startswith("eval type real-stationing ") for why in small)


def test_a_draw_that_meets_its_mix_meets_every_share_exactly():
    # random specs: each either stops with nothing handed on, or gives every share its whole places
    import random
    from collections import Counter
    lora = _script("training_lora")
    convs, sheets = _data()
    kept, _ = lora.without_held_out(convs, sheets)
    room = Counter((t["source"], t["type"]) for t in lora.tasks_of(kept))
    rng, met = random.Random(7), 0
    for _ in range(400):
        seeded = rng.randint(1, 10)                                   # in twentieths: a half at most
        bulk = rng.randint(1, 19 - seeded)
        listed = rng.sample(sorted(SEEDED + REAL), rng.randint(0, 2))
        spec = {"size": rng.choice([40, 57, 100, 123, 200]),
                "source": {"seeded": seeded / 20, "bulk": bulk / 20, "real": (20 - seeded - bulk) / 20},
                "type": {ty: rng.choice([0.01, 0.02, 0.05]) for ty in listed}}
        if rng.random() < 0.5:
            spec["faulted"] = rng.choice([0, 0.1, 0.25, 0.3333])
        size, seed = spec["size"], rng.randint(0, 9)
        picked, report = lora.draw(kept, lora.check_mix(spec), seed)
        if report["unmet"]:
            assert picked == []
            continue
        met += 1
        assert len(picked) == size == len({lora.task_key(c) for c in picked})
        sources = Counter(lora.source_of(c) for c in picked)
        assert {s: sources[s] for s in lora.SOURCES} == lora._quotas(size, spec["source"])
        assert 2 * (sources["bulk"] + sources["real"]) >= size
        types = Counter(c["header"]["task_type"] for c in picked)
        cells = Counter((lora.source_of(c), c["header"]["task_type"]) for c in picked)
        assert all(any(cells[cell] for cell in lora.shows(ty)) for ty in lora.EVAL_TYPES)
        assert all(types[ty] == lora._whole(share, size) for ty, share in spec["type"].items())
        faulted = sum(1 for c in picked if lora.is_faulted(c))
        assert faulted == min(lora._whole(spec.get("faulted", 1), size), size // 3)
        for s in lora.SOURCES:                                         # the types not listed: evenly, as far as they go
            free = {ty: types[ty] for (src, ty) in room if src == s and ty not in spec["type"]}
            short = [n for ty, n in free.items() if n < room[(s, ty)]]
            assert not short or max(free.values()) - min(short) <= 1
        assert [c["id"] for c in lora.draw(kept[::-1], spec, seed)[0]] == [c["id"] for c in picked]
    assert 100 < met < 300                                             # both outcomes are exercised


@pytest.mark.parametrize("change, why", [
    ({"source": {"seeded": 0.6, "bulk": 0.2, "real": 0.2}}, "they take at least 0.5"),
    ({"source": {"seeded": 0.3, "bulk": 0.3, "real": 0.3}}, "add to 0.9, not 1"),
    ({"source": {"seeded": 0.3, "bulk": 0.4, "real": 0.3, "probe": 0.0}}, "probe"),
    ({"faulted": 0.4}, "a third of the tasks at most"),
    ({"type": {"bearings": 0}}, "every eval task type is in a draw"),
    ({"type": {"bearings": 0.7, "stationing": 0.7}}, "more than the draw"),
    ({"size": 0}, "size is 0"),
    ({"sizes": 800}, "sizes"),
])
def test_a_mix_spec_that_breaks_a_rule_is_refused(change, why):
    lora = _script("training_lora")
    with pytest.raises(SystemExit, match=why):
        lora.check_mix(dict(MIX, **change))


def test_a_real_type_is_shown_by_its_counterpart_on_a_bulked_sheet():
    lora = _script("training_lora")
    convs, sheets = _data()
    kept, _ = lora.without_held_out(convs, sheets)
    # no construction callouts on the real sheets, and the notes of 12 bulked sheets
    notes = [c for i in range(12) for c in _task(f"D1-{27000 + i}-ccc", "d1-train-notes", "base-notes")]
    data = [c for c in kept if c["header"]["task_type"] != "real-construction-callouts"] + notes
    picked, report = lora.draw(data, lora.check_mix(MIX), seed=3407)
    assert report["unmet"] == [] and len(picked) == 200
    assert report["eval_types"] == {"of": 28, "in_the_draw": 28, "missing": [],
                                    "by_counterpart_only": ["real-construction-callouts"]}
    row = next(t for t in report["types"] if t["type"] == "base-notes")
    assert (row["source"], row["stands_for"], row["got"]) == ("bulk", "real-construction-callouts", 12)
    assert "by a bulked sheet's counterpart only: real-construction-callouts" in lora.format_draw(
        {"seed": 3407, "mix_file": "mix.json", "mix": MIX, "read": {"conversations": 0, "tasks": 0},
         "held_out": {"sheets": {}, "tasks": 0, "conversations": 0},
         "validation": {"fraction": 0, "tasks": 0, "scored": 0}, "draw": report, "unmet": [],
         "conversations": 200, "ids_sha256": "0" * 64})
    # a spec that lists the real type holds the draw to real sheets
    _, report = lora.draw(data, lora.check_mix(dict(MIX, type={"real-construction-callouts": 0.01})), seed=3407)
    assert report["unmet"] == ["type real-construction-callouts: wanted 2 (0.01 of 200), the data holds no task of it"]
    # the counterpart counts on a bulked sheet only: the hard seeded type of the same name does not
    hard = [c for i in range(12) for c in _task(f"D1-{12000 + i}-ddd", "d1-train-hard", "base-plan-sheet")]
    no_plan = [c for c in kept if c["header"]["task_type"] != "real-plan-sheet"] + hard
    assert {lora.source_of(c) for c in hard} == {"seeded"}
    assert lora.draw(no_plan, lora.check_mix(MIX), seed=3407)[1]["unmet"] == [
        "eval type real-plan-sheet is not in the draw: the data holds no task of it or of base-plan-sheet, its "
        "counterpart on a bulked sheet"]


def test_a_bulked_sheet_is_told_by_its_set_and_every_real_type_has_a_counterpart():
    from roaddraft.eval import taskset
    from roaddraft.tasks.types import BASE_LETTER_TYPES, REAL_TASK_TYPES
    lora = _script("training_lora")
    source = lambda name: lora.source_of({"id": "x.vague", "header": {"taskset": name, "seed": 1}})  # noqa: E731
    assert {source(name) for name in ("d1-train-bulk", "d1-train-notes", "d1-train-bulk-jobs")} == {"bulk"}
    assert {source(name) for name in ("d1-train", "d1-train-hard", "train-qa")} == {"seeded"}
    # the trainer's list is the sets whose manifests mark their sheets bulked, entry by entry
    for name in taskset.TRAIN_NAMES:
        path = taskset.TASKSETS_DIR / f"{name}.json"
        if path.exists():
            bulked = {bool(entry.get("bulk")) for entry in json.loads(path.read_text(encoding="utf-8"))["tasks"]}
            assert bulked == {name in lora.BULK_SETS}, name
    assert "d1-train-bulk" in taskset.TRAIN_NAMES
    assert sorted(lora.BULK_COUNTERPART) == sorted(REAL_TASK_TYPES)
    assert set(BASE_LETTER_TYPES) <= set(lora.BULK_COUNTERPART.values())
    assert len(set(lora.BULK_COUNTERPART.values())) == 12


def test_the_sample_mix_spec_reads():
    lora = _script("training_lora")
    spec = lora.read_mix(REPO / "benchmarks" / "training" / "mix" / "sample.json")
    assert spec["size"] == 800 and sum(spec["source"][s] for s in lora.SHEET_SOURCES) >= 0.5


def test_no_conversation_of_a_held_out_sheet_reaches_training():
    lora = _script("training_lora")
    convs, sheets = _data()
    held = {task for task, sheet in sheets.items() if sheet in HELD}
    assert lora.HELD_OUT_SHEETS == HELD and len(held) == 4 * 12
    kept, out = lora.without_held_out(convs, sheets)
    assert out["tasks"] == 48 and out["conversations"] == 4 * 48 == len(convs) - len(kept)
    assert {s: k["tasks"] for s, k in out["sheets"].items()} == dict.fromkeys(HELD, 12)
    assert not {c["header"]["task_id"] for c in kept} & held
    lora.check_no_held_out(kept, sheets)
    # through a draw, held to a mix or not
    for spec in (None, lora.check_mix(MIX)):
        picked, _ = lora.draw(kept, spec, seed=3407)
        assert picked and not {c["header"]["task_id"] for c in picked} & held
    # the last check before a sequence is built stops any copy of one that is slipped in
    for one in [c for c in convs if c["header"]["task_id"] in held][:8]:
        with pytest.raises(SystemExit, match="of a held-out sheet"):
            lora.check_no_held_out(kept[:10] + [one], sheets)


def test_a_conversation_whose_sheet_is_unknown_or_misrecorded_stops_the_draw():
    lora = _script("training_lora")
    convs, sheets = _data()
    # no catalogue: a real-sheet task cannot be told from a held-out one
    with pytest.raises(SystemExit, match="the catalogue does not say which"):
        lora.without_held_out(convs, {})
    # the catalogue puts a held-out sheet's tasks on a training sheet: their own text names the sheet
    wrong = dict(sheets, **{task: "PPM-130" for task, sheet in sheets.items() if sheet == "PPM-145"})
    with pytest.raises(SystemExit, match="names PPM-145"):
        lora.without_held_out(convs, wrong)
    # a conversation on a generated sheet that names one
    stray = _task("D1-10000-aaa", "d1-train", "bearings", text="as on PPM-128")
    with pytest.raises(SystemExit, match="names PPM-128"):
        lora.without_held_out(stray, {})
    with pytest.raises(SystemExit, match="of a held-out sheet"):
        lora.check_no_held_out(stray, {})
    # PPM-1280 is not PPM-128
    other = _task("D1-10000-aaa", "d1-train", "bearings", text="as on PPM-1280")
    assert lora.without_held_out(other, {}) == (other, {"sheets": dict.fromkeys(HELD, {"tasks": 0, "conversations": 0}),
                                                        "tasks": 0, "conversations": 0})


def test_the_held_out_sheets_and_the_eval_types_are_the_repos_own():
    from roaddraft.tasks.real import TRAIN_SHEET_IDS
    from roaddraft.tasks.types import REAL_TASK_TYPES, TASK_TYPES
    lora = _script("training_lora")
    assert set(lora.HELD_OUT_SHEETS) < set(TRAIN_SHEET_IDS)           # training sheets, and not all of them
    assert sorted(lora.EVAL_TYPES) == sorted(set(TASK_TYPES) | set(REAL_TASK_TYPES)) == sorted(SEEDED + REAL)
    assert all(lora.HELD_OUT_NAMED.fullmatch(sheet) for sheet in lora.HELD_OUT_SHEETS)
    # the catalogue d1-train-real is built from says which tasks they hold, in the names the trainer keeps out
    sheets = lora.load_sheets(lora.CATALOG)
    assert set(lora.HELD_OUT_SHEETS) <= set(sheets.values())


def _write(folder, convs):
    by_file = {}
    for c in convs:
        by_file.setdefault(c["_file"], []).append({k: v for k, v in c.items() if not k.startswith("_")})
    for name, rows in by_file.items():
        (folder / name).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_the_trainer_draws_from_its_files_and_stops_on_a_mix_they_cannot_meet(tmp_path, capsys):
    lora = _script("training_lora")
    convs, sheets = _data()
    held = {task for task, sheet in sheets.items() if sheet in HELD}
    data, out, mix, catalog = tmp_path / "data", tmp_path / "out", tmp_path / "mix.json", tmp_path / "catalog.json"
    data.mkdir()
    _write(data, convs)
    catalog.write_text(json.dumps({"tasks": [{"task_id": t, "sheet_id": s} for t, s in sheets.items()]}))
    mix.write_text(json.dumps(MIX))
    argv = ["--data", str(data), "--out", str(out), "--catalog", str(catalog)]
    # --draw-only: the report and draw.json, with no tokenizer and no model
    assert lora.main(argv + ["--mix", str(mix), "--draw-only"]) == 0
    drawn = json.loads((out / "draw.json").read_text())
    assert drawn["conversations"] == 200 == len(drawn["ids"]) and drawn["unmet"] == []
    assert drawn["held_out"]["tasks"] == 48 and not {i.split(".")[0] for i in drawn["ids"]} & held
    shown = capsys.readouterr().out
    assert f"held to {mix}" in shown and "to train: 200 conversations" in shown
    # what a run trains on is that draw, with its messages
    train, val, record = lora.select(lora.parse(argv + ["--mix", str(mix)]), {})
    assert sorted(c["id"] for c in train) == drawn["ids"] and all(c["messages"] for c in train) and val == []
    assert record["ids_sha256"] == drawn["ids_sha256"]
    # every copy, as the earlier runs took them: still none of a held-out sheet
    train, _, record = lora.select(lora.parse(argv + ["--copies", "all"]), {})
    assert len(train) == len(convs) - 4 * 48 and record["draw"] is None
    assert not {c["header"]["task_id"] for c in train} & held
    # a mix the files cannot meet: the report, then a stop, and nothing to train on
    mix.write_text(json.dumps(dict(MIX, source={"seeded": 0.2, "bulk": 0.6, "real": 0.2})))
    with pytest.raises(SystemExit, match="cannot be met"):
        lora.main(argv + ["--mix", str(mix), "--draw-only"])
    stopped = json.loads((out / "draw.json").read_text())
    assert len(stopped["unmet"]) == 1 and stopped["ids"] == [] and "CANNOT BE MET (1)" in capsys.readouterr().out
    assert lora.select(lora.parse(argv + ["--mix", str(mix)]), {})[0] == []
    # the files' own lines are searched for a held-out sheet's name, and a missing catalogue stops the read
    catalog.write_text(json.dumps({"tasks": [{"task_id": t, "sheet_id": "PPM-130" if s == "PPM-147" else s}
                                             for t, s in sheets.items()]}))
    with pytest.raises(SystemExit, match="names PPM-147"):
        lora.main(argv + ["--draw-only"])
    with pytest.raises(SystemExit, match="the catalogue does not say which"):
        lora.main(argv[:4] + ["--catalog", str(tmp_path / "none.json"), "--draw-only"])


def test_the_draws_options_that_cannot_go_together_are_refused(tmp_path):
    lora = _script("training_lora")
    mix = tmp_path / "mix.json"
    mix.write_text(json.dumps(MIX))
    base = ["--data", "x", "--out", "y"]
    for argv in (["--faults", "only"], ["--mix", str(mix), "--copies", "all"], ["--mix", str(mix), "--limit", "5"]):
        with pytest.raises(SystemExit):
            lora.parse(base + argv)
    args = lora.parse(base + ["--faults", "only", "--copies", "all"])
    assert (args.copies, args.mix_spec) == ("all", None) and lora.parse(base + ["--mix", str(mix)]).mix_spec == MIX
