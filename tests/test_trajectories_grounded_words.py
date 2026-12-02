"""More than one way to say a step (2026-12-01, FIX_PLAN.md Stage 3 item 3): the grounded
drafter's stock sentences each have other wordings, and a recording takes one by the
task's own dice.  What a turn works out (its numbers, its sums) is said one way."""
import json
import random
import re

from roaddraft.eval import taskset as ts
from roaddraft.trajectories import grounded as g

SAID = ("C-101 shows the model at 50 ft to the inch. Set the annotation scale to match, so the "
        "engine sizes the lettering for that sheet. ALIGN-1 has 3 tangents. Letter the bearing "
        "and length of each at its middle, on align_MAIN-anno. TB-004 takes up x 1.25 to 9.5 and "
        "y 14.2 to 16.05 on C-101. The table's position is its top-left corner; put it a quarter "
        "inch inside the top-left corner of the usable area: 1 + 0.25 = 1.25 and 16.3 - 0.25 = "
        "16.05.")
_SUM = re.compile(r"(?<![\w.+*/-])(\d+(?:\.\d+)?(?: [-+*/] \d+(?:\.\d+)?)+) = (-?\d+(?:\.\d+)?)")


def _numbers(text):
    return sorted(re.findall(r"\d+(?:\.\d+)?", text))


def test_no_wording_brings_a_number_of_its_own():
    for said, others in g.WORDINGS:
        assert others, said
        for other in others:
            # (a wording of a sentence with a name or a number in it hands those back: \1, \2)
            assert not re.search(r"\d", re.sub(r"\\\d", "", other)), other
        if isinstance(said, str):
            assert said not in others and not re.search(r"\d", said), said


def test_a_sentence_is_said_several_ways_and_what_it_works_out_one_way():
    seen = {g.reworded(SAID, random.Random(k)) for k in range(40)}
    assert len(seen) >= 12
    for text in seen:
        assert _numbers(text) == _numbers(SAID)
        assert _SUM.findall(text) == _SUM.findall(SAID)
        assert g.worked_sums(text) == g.worked_sums(SAID)
    # the same dice say it the same way
    assert g.reworded(SAID, random.Random(5)) == g.reworded(SAID, random.Random(5))
    # a turn with no stock sentence in it is left as it stands
    assert g.reworded("21.5 - 0.25 = 21.25.", random.Random(1)) == "21.5 - 0.25 = 21.25."


def test_a_task_is_recorded_the_same_way_every_time_and_two_tasks_not_alike(tmp_path):
    def says(seed, run):
        task = ts.make_task(seed, 2, False, "annotate-sheet", 1)
        row = g.record_task(task, "vague", out_root=tmp_path / run)
        assert row["kept"], (row["termination"], row["effective"], row["ungrounded"][:3])
        turns = [json.loads(line) for line in open(row["path"])][1:]
        return [(t.get("assistant") or {}).get("text") or "" for t in turns]

    first, again = says(10007, "a"), says(10007, "b")
    assert first == again
    mask = lambda t: re.sub(r"[A-Z]{1,5}\d*-\d+|\d+\+\d+(?:\.\d+)?|-?\d+(?:\.\d+)?", "#", t)
    others = [[mask(t) for t in says(seed, f"c{seed}")] for seed in (10023, 10039, 10055)]
    mine = [mask(t) for t in first]
    # the same work on four roads: no two of them are said alike from end to end
    assert len({tuple(mine)} | {tuple(o) for o in others}) == 4


def test_two_sheets_asked_for_in_the_same_words_are_not_opened_alike(tmp_path):
    """A vague request is the same words for every sheet of its type, so the dice are the
    task's, not the request's: over twenty stationing tasks the first turn is said many ways."""
    firsts, texts = [], set()
    for seed in range(10001, 10321, 16):  # the stationing tasks of d1-train's first rounds
        task = ts.make_task(seed, 1 + seed % 3, False, "stationing", 1)
        texts.add(task.brief.prompts["vague"])
        row = g.record_task(task, "vague", out_root=tmp_path / str(seed))
        assert row["kept"]
        turns = [json.loads(line) for line in open(row["path"])][1:]
        firsts.append(turns[0]["assistant"]["text"])
    assert len(texts) == 1  # one request, word for word
    assert set(firsts) <= set(g.OPENINGS) and len(set(firsts)) >= 8
    assert max(firsts.count(f) for f in set(firsts)) <= 5
