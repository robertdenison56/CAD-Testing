"""A training conversation with its narration cut to the worked sums: the
lean copy (training fix plan, Stage 3 item 3; Stage 4's arm C).

A reference's assistant turns carry the drafter's narration: what it is about
to do and why, and, where a call's value has to be worked out, the sums.  The
keep rule (``grounded.audit``) reads only the sums: a value a call carries is
grounded by the task, by an answer already shown, by a drafting standard, or
by a step of shown work that is right.  The lean copy keeps what that rule
reads and drops the rest:

- every step of shown work, as written and in order: a sum (``21.5 - 0.25 =
  21.25``), a square root (``sqrt(61403.51) = 247.7973``), a rounding
  (``312.47 rounds down to 310, a whole 5``).  The forms are the audits' own
  patterns (``forms``), so the cut and the keep rule read one thing;
- with a step, the letter that names its axis (``x``, ``y``, ``N``, ``E``,
  ``x =``, ``in y``) and its unit (``ft``, ``in``), where the narration wrote
  them next to it;
- a line a sentence, its steps set apart by ``; ``.

The rest of a turn's text goes, so a turn with nothing to work out says
nothing and makes its calls.  The calls and their arguments (the closing note
is one), the answers, the task, the system prompt and the tool set are the
original's, and so are the id and the order of the conversations in a file: a
draw made on one folder is the same draw on the other.  An assistant message
with no call (a closing report given as text) is the report itself and is
kept whole.

Nothing a call rests on is lost.  A number the narration repeated is still in
the task or in the answer it was read from, and a number it worked out is the
result of a step that was kept.  ``lean_file`` holds every copy to that
(``lost``): the audit of the conversation's family, run on the lean copy, may
find nothing the original's does not.  A conversation whose cut would lose
shown work (a form no pattern here knows) is written as recorded and counted
(``whole``), so the lean folder is never short a conversation and never
holds a call with nothing under it.

``python -m roaddraft.trajectories.conversations lean`` writes the lean
folder, ``results/training-lean`` beside ``results/training``: the same file
names, ids and line order, ``tools.json``, and a ``summary.json`` that says
what was cut.  ``scripts/training_tokens.py`` counts it as it counts the
original, and the trainer reads it as it reads the original (``--data``).
``convert --lean`` runs the pass on the files it wrote.
"""
from __future__ import annotations

import json
import re
import shutil
import time
from fnmatch import fnmatch
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

#: the header field that says how a conversation's narration stands, and its value on a lean copy
NARRATION = "narration"
LEAN = "lean"
#: what follows a step and belongs to it: the axis it was taken along (``1.5 in x``) or its unit
_AFTER = re.compile(r" in [xy]\b(?! \d)| (?:ft|in)\b")
#: the letter before a step that names its axis: ``x 0.5 + 0.25 = 0.75``, ``N ...``, ``x = ...``.
#: Any one letter but the three that are words (a, A, I)
_LABEL = re.compile(r"(^|[\s(\[])([B-HJ-Zb-hj-z] (?:= )?)$")
#: how far before a step its label can start: a letter, `` = `` and the space
_LABEL_REACH = 6
#: a sentence's end, in what lies between two steps
_SENTENCE_END = re.compile(r"[.!?](?=\s|$)|\n")

_CACHE: Dict[str, object] = {}


def forms() -> tuple:
    """The shown work an audit reads, as that audit's own pattern: the sums
    (``grounded``), the square roots of a striping plan and the roundings of
    a plan-and-profile sheet."""
    if "forms" not in _CACHE:
        from roaddraft.trajectories.grounded import _WORKED
        from roaddraft.trajectories.reasoning_profile import _ROUNDED
        from roaddraft.trajectories.reasoning_striping import _ROOT
        _CACHE["forms"] = (_WORKED, _ROOT, _ROUNDED)
    return _CACHE["forms"]


def steps(text: str) -> List[Tuple[int, int]]:
    """Where the shown work stands in a text: the span of each step, in
    order.  Two steps that share a number (a sum's result, rounded) are one
    span."""
    spans = sorted(m.span() for form in forms() for m in form.finditer(text))
    out: List[Tuple[int, int]] = []
    for start, end in spans:
        if out and start < out[-1][1]:
            out[-1] = (out[-1][0], max(end, out[-1][1]))
        else:
            out.append((start, end))
    return out


def _from(text: str, start: int, floor: int) -> int:
    """Where a step's piece starts: at the letter that names its axis when
    one stands right before it, and never before ``floor``."""
    head = text[max(floor, start - _LABEL_REACH):start]
    m = _LABEL.search(head)
    # a letter at the head of the window is a word's last letter unless the text starts there
    if m and (m.group(1) or len(head) == start):
        return start - len(m.group(2))
    return start


def lean_text(text: str) -> str:
    """A turn's narration cut to its shown work: each step as written, with
    its axis and unit, a line a sentence; ``""`` for a text that works
    nothing out."""
    out: List[str] = []
    last = 0
    for start, end in steps(text):
        a = _from(text, start, last)
        after = _AFTER.match(text, end)
        b = after.end() if after else end
        if out:
            out.append("\n" if _SENTENCE_END.search(text, last, a) else "; ")
        out.append(text[a:b])
        last = b
    return "".join(out)


def lean_messages(messages: Sequence[dict]) -> Tuple[List[dict], dict]:
    """The messages with each assistant turn's narration cut, and what the
    cut came to: assistant messages, how many it changed and how many it left
    with nothing to say, their characters before and after, the steps kept.
    A message with no call keeps its text: it is a closing report."""
    out: List[dict] = []
    tally = {"turns": 0, "cut": 0, "silent": 0, "chars": 0, "chars_lean": 0, "steps": 0}
    for m in messages:
        if m.get("role") == "assistant":
            said = m.get("content") or ""
            kept = lean_text(said) if m.get("tool_calls") else said
            tally["turns"] += 1
            tally["cut"] += kept != said
            tally["silent"] += bool(said) and not kept
            tally["chars"] += len(said)
            tally["chars_lean"] += len(kept)
            tally["steps"] += len(steps(kept)) if m.get("tool_calls") else 0
            if kept != said:
                m = dict(m, content=kept)
        out.append(m)
    return out, tally


def lean_conversation(conv: dict) -> Tuple[dict, dict]:
    """The lean copy of a conversation and the cut's tally: the same id,
    header, calls and answers, the narration cut (``lean_messages``), the
    header marked ``narration: lean``.  The server's token counts of a
    model's own requests (``prompt_tokens``) describe the original and are
    left out."""
    messages, tally = lean_messages(conv["messages"])
    header = {k: v for k, v in conv["header"].items() if k != "prompt_tokens"}
    header[NARRATION] = LEAN
    return dict(conv, header=header, messages=messages), tally


# ------------------------------------------------------------ the keep rule, held on the copy

def turns_of(conv: dict) -> List[dict]:
    """A conversation's turns as an episode file records them, for the
    audits: each assistant message with its calls and the answers handed
    back, a weight-0 message as an injected fault's broken turn."""
    turns: List[dict] = []
    messages = conv["messages"]
    i = 2   # after the system prompt and the task
    while i < len(messages):
        m = messages[i]
        i += 1
        if m.get("role") != "assistant":
            continue   # a [harness] note
        said = {"text": m.get("content") or "",
                "tool_calls": [{"name": c["function"]["name"],
                                "params": c["function"]["arguments"]}
                               for c in m.get("tool_calls") or []]}
        if m.get("weight") == 0:
            said["fault"] = {"role": "broken"}
        results = []
        while i < len(messages) and messages[i].get("role") == "tool":
            try:
                results.append(json.loads(messages[i]["content"]))
            except ValueError:
                results.append({"ok": not messages[i].get("is_error"), "text": messages[i]["content"]})
            i += 1
        turns.append({"n": len(turns) + 1, "assistant": said, "results": results})
    return turns


def findings(conv: dict, definitions: Sequence[dict]) -> List[dict]:
    """What the audit of the conversation's family finds ungrounded in it
    (``grounded.audit``; a probe task's ``reasoning.audit``), an injected
    fault's broken turns left out as the converter leaves them out."""
    from roaddraft.trajectories import faults
    turns = turns_of(conv)
    brief = conv["messages"][1]["content"]
    if conv["header"].get("harness") == "probe":
        from roaddraft.trajectories import reasoning
        found = reasoning.audit(brief, definitions, turns)
    else:
        from roaddraft.trajectories import grounded
        found = grounded.audit(brief, definitions, turns)
    broken = faults.broken_turns(turns)
    return [f for f in found if f.get("turn") not in broken]


def lost(conv: dict, copy: dict, definitions: Sequence[dict]) -> List[dict]:
    """What the cut took from under the calls: the audit's findings on the
    lean ``copy`` that it does not have on ``conv``.  Empty for a sound cut."""
    found = findings(copy, definitions)
    if not found:
        return []
    had = findings(conv, definitions)
    return [f for f in found if f not in had]


# ------------------------------------------------------------ a file, a folder

def lean_file(src: Path, dst: Path, tools: Optional[dict] = None) -> dict:
    """Write the lean copy of every conversation of ``src`` (JSONL) to
    ``dst``, in the same order: the file's tally.  With ``tools`` (the
    folder's ``tools.json``) each copy is held to the keep rule (``lost``),
    and one whose cut lost shown work is written as recorded, counted under
    ``whole`` with what was lost."""
    src, dst = Path(src), Path(dst)
    total = {"conversations": 0, "turns": 0, "cut": 0, "silent": 0, "chars": 0, "chars_lean": 0,
             "steps": 0, "whole": 0, "whole_examples": []}
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".tmp")
    with src.open(encoding="utf-8") as fin, tmp.open("w", encoding="utf-8") as fout:
        for line in fin:
            if not line.strip():
                continue
            conv = json.loads(line)
            copy, tally = lean_conversation(conv)
            if tools is not None:
                definitions = tools[conv["header"]["tools_sha256"]]["definitions"]
                gone = lost(conv, copy, definitions)
                if gone:
                    total["whole"] += 1
                    if len(total["whole_examples"]) < 5:
                        total["whole_examples"].append([conv["id"], gone[:3]])
                    copy, tally = conv, dict(tally, cut=0, silent=0, chars_lean=tally["chars"], steps=0)
            total["conversations"] += 1
            for key in ("turns", "cut", "silent", "chars", "chars_lean", "steps"):
                total[key] += tally[key]
            fout.write(json.dumps(copy, ensure_ascii=False, separators=(",", ":")) + "\n")
    tmp.replace(dst)
    return total


def _lean_job(job: tuple) -> Tuple[str, dict]:
    src, dst, tools_path = job
    tools = json.loads(Path(tools_path).read_text()) if tools_path else None
    return Path(src).name, lean_file(Path(src), Path(dst), tools)


def default_out(source: Path) -> Path:
    """The lean folder of a conversations folder: ``<source>-lean`` beside it."""
    source = Path(source)
    return source.with_name(source.name + "-lean")


def run(source: Path, out: Optional[Path] = None, sets: Sequence[str] = (), jobs: int = 1,
        audit: bool = True, log=print) -> dict:
    """The lean copy of a conversations folder (``conversations.run``'s
    ``out``) under ``out`` (default ``default_out``): every ``*.jsonl`` whose
    name matches one of ``sets`` (globs; default all) under its own name,
    ``tools.json``, and a ``summary.json``: the source's, each set that has a
    lean file here carrying the cut's tally (``lean``), and the cut's own
    pins beside the conversion's (``lean``: source, commit, when).  A set an
    earlier call cut and this one did not keeps its tally.  ``audit`` holds
    every copy to the keep rule (``lean_file``).  ``ValueError`` when ``out``
    is the source."""
    source = Path(source)
    out = Path(out) if out is not None else default_out(source)
    if out.resolve() == source.resolve():
        raise ValueError(f"{out}: the lean copy would overwrite the conversations it is cut from")
    files = [p for p in sorted(source.glob("*.jsonl"))
             if not sets or any(fnmatch(p.name, g) for g in sets)]
    if not files:
        raise FileNotFoundError(f"{source}: no conversations" + (f" matching {list(sets)}" if sets else ""))
    tools_path = source / "tools.json"
    if audit and not tools_path.exists():
        raise FileNotFoundError(f"{tools_path}: the keep rule reads the tool definitions; "
                                "convert first, or pass audit=False (--no-audit)")
    started = time.time()
    out.mkdir(parents=True, exist_ok=True)
    work = [(str(p), str(out / p.name), str(tools_path) if audit else None) for p in files]
    if jobs > 1 and len(work) > 1:
        from multiprocessing import get_context
        with get_context("spawn").Pool(min(jobs, len(work))) as pool:
            done = pool.map(_lean_job, work, chunksize=1)
    else:
        done = [_lean_job(j) for j in work]
    written = dict(done)
    if tools_path.exists():
        shutil.copyfile(tools_path, out / "tools.json")

    summary_path = source / "summary.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {"sets": {}}
    prior_path = out / "summary.json"
    prior = (json.loads(prior_path.read_text()).get("sets") or {}) if prior_path.exists() else {}
    stamp = {"made_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "audit": audit}
    sets_out: Dict[str, dict] = {}
    described = set()
    for key, tally in (summary.get("sets") or {}).items():
        name = tally.get("file") or f"{key}.jsonl"
        described.add(name)
        if name in written:
            sets_out[key] = dict(tally, lean=dict(written[name], **stamp))
        elif (out / name).exists() and "lean" in (prior.get(key) or {}):
            sets_out[key] = dict(tally, lean=prior[key]["lean"])
    for name, tally in written.items():   # a file the source's summary does not describe
        if name not in described:
            sets_out[name[:-len(".jsonl")]] = {"file": name, "kept": tally["conversations"],
                                               "lean": dict(tally, **stamp)}
    # the summary's own pins are the conversion's; the cut's go beside them
    from roaddraft.runners.core import pins as current_pins
    pins = current_pins()
    lean_summary = dict(summary, sets=sets_out)
    lean_summary[NARRATION] = LEAN
    lean_summary["lean"] = dict(stamp, source=str(source), git_commit=pins.get("commit"),
                                git_dirty=pins.get("dirty") or [],
                                seconds=round(time.time() - started, 1))
    prior_path.write_text(json.dumps(lean_summary, indent=1) + "\n")
    for name, tally in written.items():
        if log:
            log(f"{name}: {tally['conversations']} conversations, narration "
                f"{tally['chars']} -> {tally['chars_lean']} characters, {tally['steps']} steps kept"
                + (f"; {tally['whole']} left whole (the cut lost shown work)" if tally["whole"] else ""))
    return {"out": str(out), "files": written, "summary": lean_summary}


def totals(files: Dict[str, dict]) -> dict:
    """The tallies of several files added up."""
    keys = ("conversations", "turns", "cut", "silent", "chars", "chars_lean", "steps", "whole")
    return {k: sum(t[k] for t in files.values()) for k in keys}


__all__ = ["NARRATION", "LEAN", "forms", "steps", "lean_text", "lean_messages", "lean_conversation",
           "turns_of", "findings", "lost", "lean_file", "default_out", "run", "totals"]
