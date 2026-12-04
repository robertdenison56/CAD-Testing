"""LoRA on Qwen3.5-9B over the converted RoadDraft conversations (training
plan section 4: the T1 smoke and T1).

    python scripts/training_lora.py --data results/training --out runs/t1-smoke --smoke

Each conversation (``results/training/*.jsonl``, written by
``python -m roaddraft.trajectories.conversations convert``) is rendered
through the model's own chat template with its tool definitions
(``tools.json``) and cut into the sequences ``training_render.plan_segments``
gives (one, unless a ``[harness]`` note moved the template's last query);
the loss is on the assistant turns only, an assistant message with
``"weight": 0`` (an injected fault's broken turn) is context and never a
target, and the empty think block is context too (``--thinking off``, the
serving prompt the render check proved equal; see
``benchmarks/training/T1_SMOKE.md``).

Engines:

- ``unsloth`` (default): Unsloth's ``FastLanguageModel``: its gradient
  checkpointing offloads the saved activations to CPU memory and its loss
  never builds the full logits, which is what lets a 122k-token sequence
  with a 248k-token vocabulary fit on one 48-80 GB card.
- ``hf``: plain transformers + PEFT, with the loss computed here in chunks
  over the trained positions only (``chunked_loss``), for when Unsloth's
  Qwen3.5 path is broken.  Needs more memory (no activation offload).

``--prepare-only`` builds every training sequence on the CPU and writes its
counts (``prepared.json``: sequences, tokens, trained tokens, the longest),
the exact size of the run, with no model loaded.  ``--smoke`` takes 50
conversations (the five longest first, so a sequence that does not fit
fails in the first minutes) for one epoch, and writes ``metrics.jsonl``: per
step the loss, the tokens, tokens a second and the peak GPU memory.

``--val-fraction`` holds a share of the training tasks out of training, by
seed (every conversation of a held seed, both levels and the faulted copies),
and reports the loss on up to ``--val-max`` of their reference conversations
before the first step, every ``--eval-steps`` and at the end of each epoch.
The validation data is training-set seeds only: no eval set is read.

The draw (``benchmarks/training/FIX_PLAN.md``, Stage 3).  Three rules decide
which conversations train, and ``draw.json`` records what they gave:

- No conversation of a held-out sheet (``HELD_OUT_SHEETS``) is in any run.
  A real-sheet task's sheet comes from ``--catalog`` (the catalogue
  ``d1-train-real`` is built from); a real-sheet conversation whose sheet is
  not known stops the run, and so does one that names a held-out sheet.
- One copy of a task: its level (vague or explicit) drawn at random, and its
  faulted copy in place of its reference for a third of the tasks at most.
  ``--copies all`` takes every copy, as T1 and T1-real did.
- ``--mix SPEC.json`` holds the draw to shares::

      {"size": 800,
       "source": {"seeded": 0.35, "bulk": 0.5, "real": 0.15},
       "type": {"real-construction-callouts": 0.02},
       "faulted": 0.25}

  ``size`` is the conversations drawn (one a task).  ``source`` gives each
  kind of sheet its share; the shares add to 1, and bulk and real sheets take
  at least half.  ``type`` gives a task type its share of the whole draw;
  the types it does not list share what is left of their source evenly, as
  far as their tasks go.  ``faulted`` is the share shown by a faulted copy
  (a third at most; left out, as many as a third).  Every eval task type
  (``EVAL_TYPES``) must be in the draw: by a task of it, or for a real type
  by its counterpart on a bulked sheet (``BULK_COUNTERPART``; list the real
  type in ``type`` to demand real sheets).  The draw is printed against the
  spec, and a share the data cannot meet stops the run with nothing trained.

The draw depends only on the seed, the spec and the tasks the data holds
(each task's place is a hash of its key), so a pod draws what the Mac drew:
compare ``ids_sha256``.  ``--draw-only`` stops after the draw, with no
tokenizer and no model.

``--resume CHECKPOINT`` continues a run from one of its checkpoints: the
adapter, the optimizer, the step and the place in the epoch (the order of an
epoch depends only on ``--seed`` and the epoch's number).

Writes under ``--out``: ``draw.json``, ``prepared.json``, ``metrics.jsonl``,
``checkpoint-<step>/`` (the adapter and ``trainer_state.pt``, every
``--save-steps`` and at the end of each epoch), ``adapter/`` (the last),
``run.json`` (arguments, versions, template hash, timings).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import re
import sys
import time
from collections import Counter
from fractions import Fraction
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import training_render as tr  # noqa: E402

BASE = "Qwen/Qwen3.5-9B"
#: the Hugging Face revision the tokenizer, the template and the token counts were taken from
REVISION = "c202236235762e1c871ad0ccb60c8ee5ba337b9a"
#: sha256 of that revision's chat_template.jinja: the template the render check proved against the server
TEMPLATE_SHA256 = "a4aee8afcf2e0711942cf848899be66016f8d14a889ff9ede07bca099c28f715"
#: the language model's projections; the vision tower's blocks are not under ``layers.N``
TARGETS = (r".*layers\.\d+\.(self_attn\.(q_proj|k_proj|v_proj|o_proj)"
           r"|linear_attn\.(in_proj_qkv|in_proj_z|out_proj)|mlp\.(gate_proj|up_proj|down_proj))")
SMOKE = 50
SMOKE_LONGEST = 5

#: the real training sheets no run may show (FIX_PLAN.md, Stage 1 item 4): one whole stretch of each
#: project, so that no training sheet shows the road they show.  Route 70 SC-1 (PPM-128) and the three
#: stages of Route 121's 93+40 to 108+50 (TH-1, TH-3, TH-5: PPM-145, 147, 149).  Their tasks are
#: ``d1-real-held``'s: the dev read of a new sheet of a seen project.
HELD_OUT_SHEETS = ("PPM-128", "PPM-145", "PPM-147", "PPM-149")
#: one of them named in a conversation's text (a sheet file's title says its example number).  No
#: check of what comes before the name: in a file's raw line a line break is the letters ``\n``
HELD_OUT_NAMED = re.compile("(?:" + "|".join(re.escape(s) for s in HELD_OUT_SHEETS) + ")(?![0-9])")
#: where a real training task's sheet is recorded: the catalogue ``d1-train-real`` is built from.  A pod
#: needs it beside the conversations (it is not in ``results/training``)
CATALOG = HERE.parent / "benchmarks" / "real_tasks" / "catalog-train.json"
#: the kinds of sheet a mix gives shares to: the seeded generator's own (one centerline a task, the
#: generated probe tasks among them), the seeded sheets built at a real sheet's size, and real plan sheets
SOURCES = ("seeded", "bulk", "real")
#: the training sets on bulked sheets: those whose manifest entries carry ``"bulk": true`` (the test suite
#: holds this list to the manifests; a conversation's header names its set and not its dials)
BULK_SETS = ("d1-train-bulk", "d1-train-notes", "d1-train-bulk-jobs")
#: the sheets like the test's, and the least of a mix they may be given together
SHEET_SOURCES = ("bulk", "real")
SHEET_SHARE = Fraction(1, 2)
#: the most of a draw's tasks that may be shown by their faulted copy
FAULT_CAP = Fraction(1, 3)
#: the task types the eval sets hold, 16 seeded and 12 real (``roaddraft.tasks.types.TASK_TYPES`` and
#: ``REAL_TASK_TYPES``; this script imports nothing of ``roaddraft``, and the test suite holds the list
#: to them): a mix must show every one
EVAL_TYPES = (
    "annotate-base", "annotate-sheet", "attach-reference", "bearings", "create-alignment", "curve-callouts",
    "curve-table", "draw-alignment", "layer-setup", "pavement", "pavement-edges", "pavement-widths",
    "plan-sheet", "sheet-setup", "stationing", "title-block",
    "real-alignment-data", "real-annotate-sheet", "real-attach-reference", "real-bearings", "real-callouts",
    "real-construction-callouts", "real-curve-table", "real-draw-alignment", "real-plan-sheet",
    "real-sheet-setup", "real-stationing", "real-title-block")
#: each real eval type's counterpart on a bulked sheet (``roaddraft.tasks.bulk``): the same job, asked as a
#: real sheet's is, on a seeded sheet built at a real sheet's size.  A draw shows a real type by a task of
#: it or by a bulk-sheet task of its counterpart (FIX_PLAN.md decision 4: without the notes read off the real
#: training sheets, construction callouts train on bulk sheets only), and the report says which it was
BULK_COUNTERPART = {
    "real-alignment-data": "base-alignment-data", "real-annotate-sheet": "base-annotate-sheet",
    "real-attach-reference": "base-attach-reference", "real-bearings": "base-bearings",
    "real-callouts": "base-callouts", "real-construction-callouts": "base-notes",
    "real-curve-table": "base-curve-table", "real-draw-alignment": "base-draw-alignment",
    "real-plan-sheet": "base-plan-sheet", "real-sheet-setup": "base-sheet-setup",
    "real-stationing": "base-stationing", "real-title-block": "base-title-block"}
#: what a mix spec may hold
MIX_KEYS = ("note", "size", "source", "type", "faulted")
#: how far the shares of a spec, written as decimals, may be off their sum
SHARE_SLACK = Fraction(1, 10**6)


# ------------------------------------------------------------ data

def load_tokenizer(source: str, revision: Optional[str] = None, check_template: bool = True):
    """The model's tokenizer: a Hugging Face repo id or folder with the usual
    files, or a folder holding only ``tokenizer.json`` and
    ``chat_template.jinja`` (``~/.roaddraft/tokenizers/Qwen3.5-9B``)."""
    from transformers import AutoTokenizer, PreTrainedTokenizerFast
    path = Path(source).expanduser()
    if path.is_dir() and not (path / "tokenizer_config.json").exists():
        tok = PreTrainedTokenizerFast(tokenizer_file=str(path / "tokenizer.json"),
                                      chat_template=(path / "chat_template.jinja").read_text(encoding="utf-8"))
    else:
        tok = AutoTokenizer.from_pretrained(source, revision=revision)
    template = tok.chat_template if isinstance(tok.chat_template, str) else (tok.chat_template or {}).get("default")
    sha = hashlib.sha256((template or "").encode()).hexdigest()
    if check_template and sha != TEMPLATE_SHA256:
        raise SystemExit(f"the tokenizer's chat template is sha256 {sha[:16]}, not the checked "
                         f"{TEMPLATE_SHA256[:16]}: run scripts/training_render_check.py on it first, then "
                         "pass --no-template-check (run.json records the hash used)")
    return tok, sha


def read_conversations(folder: Path, sets: Sequence[str], faults: str, messages: bool = True) -> List[dict]:
    """The conversations of the files matching ``sets`` (globs on the file
    name), with or without the faulted copies.  Each carries the held-out
    sheets its line names (``_names``); without ``messages`` it carries its
    header only, which is all a draw reads."""
    out = []
    for path in sorted(folder.glob("*.jsonl")):
        name = path.name
        if sets and not any(Path(name).match(g) for g in sets):
            continue
        is_faults = name.endswith("-faults.jsonl")
        if (faults == "none" and is_faults) or (faults == "only" and not is_faults):
            continue
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    conv = json.loads(line)
                    conv["_file"] = name
                    conv["_names"] = sorted(set(HELD_OUT_NAMED.findall(line)))
                    if not messages:
                        conv.pop("messages", None)
                    out.append(conv)
    return out


def smoke_pick(convs: List[dict], lengths: Dict[str, list], n: int = SMOKE, longest: int = SMOKE_LONGEST,
               seed: int = 0) -> List[dict]:
    """The smoke's conversations: the ``longest`` longest by token count
    (``tokens.json``) first, then the rest drawn evenly across the files."""
    size = lambda c: (lengths.get(c["id"]) or [0])[0]  # noqa: E731
    ranked = sorted(convs, key=size, reverse=True)
    head = ranked[:longest]
    rest = [c for c in convs if c not in head]
    rng = random.Random(seed)
    by_file: Dict[str, List[dict]] = {}
    for c in rest:
        by_file.setdefault(c["_file"], []).append(c)
    for v in by_file.values():
        rng.shuffle(v)
    pick, files = [], sorted(by_file)
    while len(head) + len(pick) < n and any(by_file.values()):
        for f in files:
            if by_file[f] and len(head) + len(pick) < n:
                pick.append(by_file[f].pop())
    return head + pick


def on_real_sheet(conv: dict) -> bool:
    """Whether the conversation's task is on a real plan sheet (``tasks.real``'s generator)."""
    return str((conv.get("header") or {}).get("generator_version", "")).startswith("real")


def task_key(conv: dict) -> str:
    """What a conversation is a copy of: its task's seed (the two levels and
    the faulted copies of one task share it), else its id before the level.
    A real-sheet task has no seed of its own (every one carries 0), so it is
    keyed by its id: by seed the whole real set would be one task."""
    seed = (conv.get("header") or {}).get("seed")
    if seed is None or on_real_sheet(conv):
        return str(conv["id"]).split(".")[0]
    return f"seed:{seed}"


def in_validation(conv: dict, fraction: float) -> bool:
    """Whether the conversation's task is held out for the validation loss:
    a fixed draw on the task's key, so it does not follow the dials (which
    cycle with the seed) and does not move when conversations are added."""
    if fraction <= 0:
        return False
    draw = int(hashlib.sha256(("validation:" + task_key(conv)).encode()).hexdigest()[:8], 16)
    return draw < fraction * 2**32


def split_validation(convs: List[dict], fraction: float, n: int, seed: int = 0):
    """``(training, validation)``: every conversation of a held task leaves
    training; the validation sample is up to ``n`` of their reference
    conversations (no faulted copy), drawn evenly across the files."""
    held = [c for c in convs if in_validation(c, fraction)]
    train = [c for c in convs if not in_validation(c, fraction)]
    refs = [c for c in held if not c["_file"].endswith("-faults.jsonl")]
    val = smoke_pick(refs, {}, n=n, longest=0, seed=seed)
    if {task_key(c) for c in train} & {task_key(c) for c in val}:
        raise SystemExit("a validation task is also in training")
    return train, val


# ------------------------------------------------------------ the draw

def source_of(conv: dict) -> str:
    """The kind of sheet a conversation's task is on, one of ``SOURCES``: a real
    plan sheet, a bulked sheet (a set in ``BULK_SETS``), else the seeded
    generator's own."""
    if on_real_sheet(conv):
        return "real"
    if (conv.get("header") or {}).get("taskset") in BULK_SETS:
        return "bulk"
    return "seeded"


def shows(eval_type: str) -> List[Tuple[str, str]]:
    """The ``(source, type)`` whose tasks show an eval type in a draw: the type
    itself on any sheet, and a real type's counterpart on a bulked sheet."""
    cells = [(s, eval_type) for s in SOURCES]
    return cells + ([("bulk", BULK_COUNTERPART[eval_type])] if eval_type in BULK_COUNTERPART else [])


def level_of(conv: dict) -> str:
    """The prompt level a conversation was recorded at: its header's, else
    its id's (``<task>.<level>``)."""
    level = (conv.get("header") or {}).get("level")
    parts = str(conv["id"]).split(".")
    return str(level) if level else (parts[1] if len(parts) > 1 else "")


def is_faulted(conv: dict) -> bool:
    """Whether the conversation is a faulted copy (``trajectories.faults``):
    by its file's name, or by the faults its header lists."""
    return (str(conv.get("_file", "")).endswith("-faults.jsonl")
            or bool((conv.get("header") or {}).get("injected")))


def load_sheets(path) -> Dict[str, str]:
    """Task id to sheet id (``PPM-131``) for the real training tasks, from
    their catalogue; empty when there is no such file."""
    if not path or not Path(path).is_file():
        return {}
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    return {t["task_id"]: t["sheet_id"] for t in doc.get("tasks") or []}


def sheet_of(conv: dict, sheets: Dict[str, str]) -> Optional[str]:
    """The real sheet a conversation's task is on, None for a task on a
    generated sheet.  Stops when a real-sheet task's sheet is not known: it
    could be a held-out one."""
    if not on_real_sheet(conv):
        return None
    header = conv.get("header") or {}
    sheet = header.get("sheet_id") or sheets.get(str(header.get("task_id") or task_key(conv)))
    if not sheet:
        raise SystemExit(f"{conv['id']} is on a real sheet and the catalogue does not say which, so a held-out "
                         "sheet cannot be told from a training sheet: pass --catalog (the file d1-train-real "
                         "is built from, benchmarks/real_tasks/catalog-train.json)")
    return sheet


def names_held_out(conv: dict) -> List[str]:
    """The held-out sheets a conversation names anywhere in its text."""
    if "_names" in conv:           # read_conversations looked through the file's line
        return conv["_names"]
    return sorted(set(HELD_OUT_NAMED.findall(json.dumps(conv, default=str))))


def without_held_out(convs: List[dict], sheets: Dict[str, str]) -> Tuple[List[dict], dict]:
    """``(conversations, what was kept out)``: every conversation of a
    held-out sheet leaves, whatever its level or copy.  Stops on a
    conversation that stays and names a held-out sheet: the catalogue and the
    sheet's own file then disagree about where its task is."""
    kept, out = [], []
    for c in convs:
        if sheet_of(c, sheets) in HELD_OUT_SHEETS:
            out.append(c)
            continue
        if names_held_out(c):
            raise SystemExit(f"{c['id']} ({c.get('_file')}) is not recorded on a held-out sheet and names "
                             f"{', '.join(names_held_out(c))}")
        kept.append(c)
    by_sheet = {s: {"tasks": len({task_key(c) for c in out if sheet_of(c, sheets) == s}),
                    "conversations": sum(1 for c in out if sheet_of(c, sheets) == s)} for s in HELD_OUT_SHEETS}
    return kept, {"sheets": by_sheet, "tasks": len({task_key(c) for c in out}), "conversations": len(out)}


def check_no_held_out(convs: Iterable[dict], sheets: Dict[str, str]) -> None:
    """The last check before a sequence is built: stops when a conversation
    of a held-out sheet, or one that names a held-out sheet, is among them."""
    bad = [c for c in convs if sheet_of(c, sheets) in HELD_OUT_SHEETS or names_held_out(c)]
    if bad:
        raise SystemExit(f"{len(bad)} conversation(s) of a held-out sheet ({', '.join(HELD_OUT_SHEETS)}) reached "
                         f"training; first: {bad[0]['id']}")


def check_mix(spec: dict) -> dict:
    """A mix spec, read strictly.  Stops on a key or a source it does not
    know, source shares that do not add to 1, bulk and real sheets under
    half, an eval type given no share, and more than a third faulted."""
    def stop(why):
        raise SystemExit(f"the mix spec is refused: {why}")

    def share(value, what):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
            stop(f"{what} is {value!r}, not a share from 0 to 1")
        return Fraction(str(value))

    if not isinstance(spec, dict):
        stop("it is not an object")
    unknown = sorted(set(spec) - set(MIX_KEYS))
    if unknown:
        stop(f"it holds {unknown}; a spec holds {list(MIX_KEYS)}")
    size = spec.get("size")
    if isinstance(size, bool) or not isinstance(size, int) or size < 1:
        stop(f"size is {size!r}, not a count of conversations")
    source = spec.get("source")
    if not isinstance(source, dict) or not source:
        stop("it gives no source a share")
    stray = sorted(set(source) - set(SOURCES))
    if stray:
        stop(f"it gives a share to {stray}; the sources are {list(SOURCES)}")
    shares = {s: share(source.get(s, 0), f"the share of {s}") for s in SOURCES}
    if abs(sum(shares.values()) - 1) > SHARE_SLACK:
        stop(f"the source shares add to {float(sum(shares.values())):g}, not 1")
    sheets = sum(shares[s] for s in SHEET_SOURCES)
    if sheets < SHEET_SHARE - SHARE_SLACK:
        stop(f"{' and '.join(SHEET_SOURCES)} sheets take {float(sheets):g} of the draw; they take at least "
             f"{float(SHEET_SHARE):g}")
    types = spec.get("type", {})
    if not isinstance(types, dict):
        stop("type is not an object of shares by task type")
    listed = {ty: share(v, f"the share of type {ty}") for ty, v in types.items()}
    if sum(listed.values()) > 1 + SHARE_SLACK:
        stop(f"the type shares add to {float(sum(listed.values())):g}, more than the draw")
    none = sorted(ty for ty, v in listed.items() if not v and ty in EVAL_TYPES)
    if none:
        stop(f"it gives {none} no share; every eval task type is in a draw")
    if "faulted" in spec and share(spec["faulted"], "faulted") > FAULT_CAP + SHARE_SLACK:
        stop(f"faulted is {spec['faulted']:g}; a faulted copy shows a third of the tasks at most")
    return spec


def read_mix(path) -> dict:
    """The mix spec in the JSON file ``path``, checked."""
    try:
        spec = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"the mix spec {path} cannot be read: {exc}")
    return check_mix(spec)


def _whole(share, size: int) -> int:
    """A share of ``size`` as a count, a half rounded up."""
    return int(Fraction(str(share)) * size + Fraction(1, 2))


def _quotas(size: int, source: Dict[str, float]) -> Dict[str, int]:
    """``size`` places among the sources, whole places: each takes its share
    rounded down and the places left go to the largest remainders, the sheet
    sources' first, so that shares which give bulk and real sheets half of a
    draw give them half of its places."""
    exact = {s: Fraction(str(source.get(s, 0))) * size for s in SOURCES}
    out = {s: int(exact[s]) for s in SOURCES}
    odd = sorted((s for s in SOURCES if exact[s] != out[s]),
                 key=lambda s: (s not in SHEET_SOURCES, out[s] - exact[s], s))
    for s in odd[:max(0, size - sum(out.values()))]:
        out[s] += 1
    if sum(out.values()) != size:
        raise SystemExit(f"the source shares give {sum(out.values())} places, not {size}: write them to add to 1")
    return out


def _split(n: int, room: Dict[str, int]) -> Dict[str, int]:
    """``n`` places among the keys of ``room`` in proportion to their room,
    the largest remainders taking the odd places (``n`` is no more than the
    room in all)."""
    total = sum(room.values())
    if not total:
        return {k: 0 for k in room}
    exact = {k: Fraction(n * v, total) for k, v in room.items()}
    out = {k: int(e) for k, e in exact.items()}
    for k in sorted(room, key=lambda k: (out[k] - exact[k], k))[:n - sum(out.values())]:
        out[k] += 1
    return out


def _spread(n: int, room: Dict[str, int], first: Sequence[str] = ()) -> Dict[str, int]:
    """``n`` places among the keys of ``room`` as evenly as their room
    allows: a key with little room gives all it has and the others share the
    rest.  The odd places go to the keys in ``first`` before the others."""
    got = dict.fromkeys(room, 0)
    order = sorted(room, key=lambda k: (k not in first, k))
    while n > 0:
        still = [k for k in order if got[k] < room[k]]
        if not still:
            break
        each = max(1, n // len(still))
        for k in still:
            take = min(each, room[k] - got[k], n)
            got[k] += take
            n -= take
    return got


def _place(seed, key: str, what: str) -> int:
    """A task's place in one of a draw's orders (which tasks, which level,
    which faulted): a hash of the seed and the task's key, so it does not
    follow the order of the files and does not move when the data grows."""
    return int(hashlib.sha256(f"draw:{seed}:{what}:{key}".encode()).hexdigest()[:16], 16)


def tasks_of(convs: List[dict]) -> List[dict]:
    """One row a task, in the order of its key: its source, type and set, and
    its copies by ``(level, faulted)``.  Stops on two copies the draw cannot
    tell apart, and on a task whose copies disagree about what it is."""
    tasks: Dict[str, dict] = {}
    for c in convs:
        header = c.get("header") or {}
        key = task_key(c)
        what = (source_of(c), str(header.get("task_type") or "untyped"))
        task = tasks.setdefault(key, {"key": key, "source": what[0], "type": what[1],
                                      "set": str(header.get("taskset") or ""), "copies": {}})
        if what != (task["source"], task["type"]):
            raise SystemExit(f"{c['id']} is a copy of {key} and is {what[0]} {what[1]}, where another copy is "
                             f"{task['source']} {task['type']}: two tasks under one key")
        slot = (level_of(c), is_faulted(c))
        if slot in task["copies"]:
            raise SystemExit(f"two copies of {key} at level {slot[0] or '?'}{' (faulted)' if slot[1] else ''}: "
                             f"{task['copies'][slot]['id']} ({task['copies'][slot].get('_file')}) and {c['id']} "
                             f"({c.get('_file')}); a draw takes one copy of a task and cannot tell which")
        task["copies"][slot] = c
    return [tasks[k] for k in sorted(tasks)]


def _allot(room: Dict[Tuple[str, str], int], spec: dict):
    """The places a mix gives each source and type, from the tasks each
    holds (``room``): ``(places by (source, type), places by source, places
    wanted by listed type, the shares the data cannot meet)``.

    A source takes its share of ``size``.  A type the spec lists takes its
    share of ``size`` from the sources that hold it, in proportion to what
    they hold.  The types it does not list share what is left of their source
    evenly, a type that shows an eval type (``shows``) before another for an
    odd place.  Every eval type must come out shown: a place for the type
    itself, or for a real type's counterpart on a bulked sheet."""
    size, want, unmet = spec["size"], {}, []
    quota = _quotas(size, spec["source"])
    listed = {ty: _whole(share, size) for ty, share in (spec.get("type") or {}).items()}
    for ty, n in sorted(listed.items()):
        holds = {s: room[(s, ty)] for s in SOURCES if quota[s] and (s, ty) in room}
        if n > sum(holds.values()):
            unmet.append(f"type {ty}: wanted {n} ({spec['type'][ty]:g} of {size}), "
                         + (f"the data holds {sum(holds.values())} task(s) of it" if holds else
                            "no source with a share holds a task of it" if any(t2 == ty for _, t2 in room) else
                            "the data holds no task of it"))
        want.update({(s, ty): k for s, k in _split(min(n, sum(holds.values())), holds).items()})
    for s in SOURCES:
        fixed = sum(k for (src, _), k in want.items() if src == s)
        others = {ty: k for (src, ty), k in room.items() if src == s and ty not in listed}
        if fixed > quota[s]:
            unmet.append(f"source {s}: the types the spec lists take {fixed} of it, and its share is "
                         f"{quota[s]} ({spec['source'].get(s, 0):g} of {size})")
        rest = max(0, quota[s] - fixed)
        if rest > sum(others.values()):
            can, share = fixed + sum(others.values()), spec["source"][s]
            unmet.append(f"source {s}: wanted {quota[s]} ({share:g} of {size}), the data holds {can} task(s) "
                         "it can take" + (
                             f" ({fixed} of the types the spec lists, {can - fixed} of the others)" if fixed else
                             f": that share allows a draw of {int(can / Fraction(str(share)))} at most"))
        first = [ty for ty in others if any((s, ty) in shows(e) for e in EVAL_TYPES)]
        want.update({(s, ty): k for ty, k in _spread(rest, others, first=first).items()})
    for ty in EVAL_TYPES:
        cells = [cell for cell in shows(ty) if cell in room]
        if not sum(want.get(cell, 0) for cell in cells):
            held_by = ", ".join(s for s in SOURCES if any(src == s for src, _ in cells))
            also = f" or of {BULK_COUNTERPART[ty]}, its counterpart on a bulked sheet" if ty in BULK_COUNTERPART else ""
            unmet.append(f"eval type {ty} is not in the draw: " + (
                f"the data holds no task of it{also}" if not cells else
                f"its source ({held_by}) has no share" if not any(quota[s] for s, _ in cells) else
                f"the share the spec lists for it ({spec['type'][ty]:g} of {size}) is no task" if ty in listed else
                f"its source ({held_by}) has fewer places than types to show"))
    return want, quota, listed, unmet


def draw(convs: List[dict], spec: Optional[dict], seed, lengths: Optional[Dict[str, list]] = None):
    """``(conversations, report)``: one copy of a task, and with a ``spec``
    (``check_mix``) the tasks its shares ask for.

    A task's level is drawn at random among the levels it has a reference
    at.  With a spec the places come from ``_allot``, and within a source
    and type the tasks are taken in the order of their places; without one
    every task is taken.  Then a third of the tasks at most (``faulted`` of
    them, when the spec says) show their faulted copy at the level drawn, in
    place of the reference.

    The report says what the draw got against what was wanted; its
    ``unmet`` lists each share the data cannot meet, and when there is one
    no conversation is returned."""
    tasks = tasks_of(convs)
    pool: Dict[Tuple[str, str], List[dict]] = {}
    for t in tasks:
        levels = sorted({level for level, faulted in t["copies"] if not faulted})
        t["level"] = levels[_place(seed, t["key"], "level") % len(levels)] if levels else None
        if levels:
            pool.setdefault((t["source"], t["type"]), []).append(t)
    for cell in pool.values():
        cell.sort(key=lambda t: _place(seed, t["key"], "task"))
    room = {cell: len(v) for cell, v in pool.items()}
    have = {s: sum(k for (src, _), k in room.items() if src == s) for s in SOURCES}
    if spec is None:
        want, quota, listed, unmet = room, dict.fromkeys(SOURCES), {}, []
    else:
        want, quota, listed, unmet = _allot(room, spec)
    picked = sorted((t for cell, v in pool.items() for t in v[:want.get(cell, 0)]), key=lambda t: t["key"])
    cap = int(len(picked) * FAULT_CAP)
    could = sorted((t for t in picked if (t["level"], True) in t["copies"]),
                   key=lambda t: _place(seed, t["key"], "faulted"))
    asked = None
    if spec is not None and "faulted" in spec:
        asked = min(_whole(spec["faulted"], spec["size"]), int(spec["size"] * FAULT_CAP))
        if asked > len(could):
            unmet.append(f"faulted copies: wanted {asked} ({spec['faulted']:g} of {spec['size']}), {len(could)} of "
                         "the tasks drawn have one at their level")
    broken = {t["key"] for t in could[:min(cap if asked is None else asked, cap)]}
    out = [t["copies"][(t["level"], t["key"] in broken)] for t in picked]
    sheets = sum(1 for t in picked if t["source"] in SHEET_SOURCES)
    if spec is not None and sheets < SHEET_SHARE * len(picked):
        unmet.append(f"{' and '.join(SHEET_SOURCES)} sheets are {sheets} of the {len(picked)} drawn, under "
                     f"{float(SHEET_SHARE):g}")
    got = Counter((t["source"], t["type"]) for t in picked)
    absent = sorted(ty for ty in listed if not any(t2 == ty for _, t2 in pool))
    shown = {ty: [cell for cell in shows(ty) if got.get(cell)] for ty in EVAL_TYPES}
    stands_for = {("bulk", base): real for real, base in BULK_COUNTERPART.items()}
    sets: Dict[str, dict] = {}
    for t in tasks:
        row = sets.setdefault(t["set"], {"source": t["source"], "tasks": 0, "got": 0})
        row["tasks"] += 1
    for t in picked:
        sets[t["set"]]["got"] += 1
    sized = [lengths[c["id"]] for c in out if c["id"] in lengths] if lengths else []
    report = {
        "wanted": spec["size"] if spec else None, "tasks": len(picked), "tasks_in_the_data": len(tasks),
        "without_a_reference": sum(1 for t in tasks if t["level"] is None),
        "sources": {s: {"share": spec["source"].get(s, 0) if spec else None, "wanted": quota[s],
                        "got": sum(k for (src, _), k in got.items() if src == s), "tasks": have[s]} for s in SOURCES},
        "sheets": {"got": sheets, "least": float(SHEET_SHARE) if spec else None},
        "types": [{"source": s, "type": ty, "eval": ty in EVAL_TYPES, "stands_for": stands_for.get((s, ty)),
                   "share": (spec.get("type") or {}).get(ty) if spec else None,
                   "wanted": want.get((s, ty), 0), "got": got.get((s, ty), 0), "tasks": len(pool[(s, ty)])}
                  for s, ty in sorted(pool)]
                 + [{"source": None, "type": ty, "eval": ty in EVAL_TYPES, "stands_for": None,
                     "share": spec["type"][ty], "wanted": listed[ty], "got": 0, "tasks": 0} for ty in absent],
        "eval_types": {"of": len(EVAL_TYPES), "in_the_draw": sum(1 for cells in shown.values() if cells),
                       "missing": [ty for ty, cells in shown.items() if not cells],
                       "by_counterpart_only": [ty for ty, cells in shown.items()
                                               if cells and all(t2 != ty for _, t2 in cells)]},
        "levels": dict(sorted(Counter(t["level"] for t in picked).items())),
        "faulted": {"wanted": asked, "cap": cap, "got": len(broken), "could": len(could),
                    "by_source": dict(sorted(Counter(t["source"] for t in picked if t["key"] in broken).items()))},
        "sets": dict(sorted(sets.items())),
        "tokens": ({"total": sum(row[0] for row in sized), "trained": sum(row[2] for row in sized),
                    "unsized": len(out) - len(sized)} if lengths else None),
        "unmet": unmet}
    return ([] if unmet else out), report


def select(args, lengths: Dict[str, list]) -> Tuple[List[dict], List[dict], dict]:
    """``(training, validation, record)``: the conversations a run trains on
    and those it scores for the validation loss, with the record of how they
    were drawn (``draw.json``).  When the record's ``unmet`` is not empty the
    mix could not be met and there is nothing to train on."""
    convs = read_conversations(args.data, args.sets, args.faults, messages=not args.draw_only)
    sheets = load_sheets(args.catalog)
    read = {"conversations": len(convs), "tasks": len({task_key(c) for c in convs})}
    convs, held = without_held_out(convs, sheets)
    before = {task_key(c) for c in convs}
    convs, val_convs = split_validation(convs, args.val_fraction, args.val_max, seed=args.seed)
    record = {"data": str(args.data), "sets": list(args.sets), "faults": args.faults, "copies": args.copies,
              "seed": args.seed, "catalog": str(args.catalog), "mix_file": str(args.mix) if args.mix else None,
              "mix": args.mix_spec, "read": read, "held_out": held,
              "validation": {"fraction": args.val_fraction, "tasks": len(before - {task_key(c) for c in convs}),
                             "scored": len(val_convs)},
              "draw": None, "unmet": []}
    if args.copies == "one":
        convs, record["draw"] = draw(convs, args.mix_spec, args.seed, lengths)
        record["unmet"] = record["draw"]["unmet"]
    if args.smoke:
        unsized = sum(1 for c in convs if c["id"] not in lengths)
        if unsized:
            print(f"warning: {unsized} of {len(convs)} conversations are not in tokens.json, so the smoke "
                  "cannot rank them: run scripts/training_tokens.py on this folder first", flush=True)
        convs = smoke_pick(convs, lengths, seed=args.seed)
        record["smoke"] = len(convs)
    elif args.limit:
        random.Random(args.seed).shuffle(convs)
        convs = convs[:args.limit]
        record["limit"] = args.limit
    check_no_held_out(convs + val_convs, sheets)
    ids = sorted(c["id"] for c in convs)
    record.update(conversations=len(ids), ids_sha256=hashlib.sha256("\n".join(ids).encode()).hexdigest(), ids=ids)
    return convs, val_convs, record


def format_draw(record: dict) -> str:
    """The record of a draw as text: what it got against its spec."""
    n = lambda v: "-" if v is None else f"{v:,}"                    # noqa: E731
    sh = lambda v: "-" if v is None else f"{v:g}"                   # noqa: E731
    held, val, d = record["held_out"], record["validation"], record["draw"]
    how = (f"held to {record['mix_file']}" if record["mix_file"] else
           "one copy of every task" if d else "every copy of every task")
    by_sheet = ", ".join(f"{s} {k['tasks']}" for s, k in held["sheets"].items())
    lines = [f"the draw (seed {record['seed']}): {how}",
             f"  read: {n(record['read']['conversations'])} conversations of {n(record['read']['tasks'])} tasks",
             f"  kept out, the held-out sheets: {n(held['conversations'])} conversations of {n(held['tasks'])} tasks"
             + (f" ({by_sheet})" if held["tasks"] else ""),
             f"  kept out, for the validation loss: {n(val['tasks'])} tasks (--val-fraction {val['fraction']:g}), "
             f"{val['scored']} conversations scored"]
    if d:
        row = "  {:<34}{:>7}{:>9}{:>9}{:>9}".format
        lines += ["", row("source", "share", "wanted", "got", "tasks")]
        lines += [row(s, sh(k["share"]), n(k["wanted"]), n(k["got"]), n(k["tasks"])) for s, k in d["sources"].items()]
        both = [d["sources"][s] for s in SHEET_SOURCES]
        lines.append(row(" + ".join(SHEET_SOURCES), sh(None if both[0]["share"] is None else
                                                      round(sum(k["share"] for k in both), 6)),
                         n(None if both[0]["wanted"] is None else sum(k["wanted"] for k in both)),
                         n(d["sheets"]["got"]), n(sum(k["tasks"] for k in both)))
                     + (f"   at least {d['sheets']['least']:g} of the draw" if d["sheets"]["least"] else ""))
        lines += ["", row("type (* an eval type, ~ a real", "share", "wanted", "got", "tasks"),
                  "  type's counterpart on a bulked sheet)"]
        for s in SOURCES + (None,):
            rows = [t for t in d["types"] if t["source"] == s]
            if rows:
                lines.append(f"  {s or 'in no source'}")
                lines += [row(("  * " if t["eval"] else "  ~ " if t["stands_for"] else "    ") + t["type"],
                              sh(t["share"]), n(t["wanted"]), n(t["got"]), n(t["tasks"])) for t in rows]
        ev, f = d["eval_types"], d["faulted"]
        lines += ["", f"  eval types in the draw: {ev['in_the_draw']} of {ev['of']}"
                  + (f"; missing: {', '.join(ev['missing'])}" if ev["missing"] and record["mix"] else "")
                  + (f"; by a bulked sheet's counterpart only: {', '.join(ev['by_counterpart_only'])}"
                     if ev["by_counterpart_only"] and record["mix"] else ""),
                  f"  one copy a task: {n(d['tasks'])} tasks of {n(d['tasks_in_the_data'])}; levels: "
                  + ", ".join(f"{k or '?'} {n(v)}" for k, v in d["levels"].items()),
                  f"  faulted copies: {n(f['got'])}"
                  + (f" of {n(f['wanted'])} wanted" if f["wanted"] is not None else "")
                  + f" (a third would be {n(f['cap'])}; {n(f['could'])} of the tasks drawn have one)"
                  + ("; " + ", ".join(f"{k} {n(v)}" for k, v in f["by_source"].items()) if f["by_source"] else "")]
        if d["without_a_reference"]:
            lines.append(f"  tasks with no reference copy, left out: {n(d['without_a_reference'])}")
        lines += ["", row("set", "source", "", "got", "tasks")]
        lines += [row(name, k["source"], "", n(k["got"]), n(k["tasks"])) for name, k in d["sets"].items()]
        if d["tokens"]:
            tk = d["tokens"]
            lines += ["", f"  tokens (tokens.json): {tk['total'] / 1e6:.1f}M, {tk['trained'] / 1e6:.1f}M trained"
                      + (f"; {tk['unsized']} conversations not counted" if tk["unsized"] else "")]
    if record["unmet"]:
        lines += ["", f"CANNOT BE MET ({len(record['unmet'])}), so nothing trains:"]
        lines += [f"  - {why}" for why in record["unmet"]]
    else:
        cut = (" (the smoke's pick)" if "smoke" in record else
               f" (--limit {record['limit']})" if "limit" in record else "")
        lines += ["", f"  to train: {n(record['conversations'])} conversations{cut}, ids sha256 "
                  f"{record['ids_sha256'][:16]}"]
    return "\n".join(lines)


def build_examples(conv: dict, tools: list, tok, thinking: str, max_len: int) -> List[dict]:
    """A conversation's training sequences: ids, labels and counts; a
    sequence past ``max_len`` is left out and counted, and so is one that
    trains nothing (every turn it holds is a weight-0 turn)."""
    import numpy as np
    on = thinking == "on"
    render = lambda m, g: tok.apply_chat_template(list(m), tools=tools, tokenize=False,  # noqa: E731
                                                  add_generation_prompt=g, enable_thinking=on)
    plan = tr.plan_segments(conv["messages"], render)

    def encode(text):
        enc = tok(text, add_special_tokens=False, return_offsets_mapping=True)
        return list(enc["input_ids"]), [tuple(o) for o in enc["offset_mapping"]]

    out = []
    for k, seg in enumerate(plan.segments):
        ids, labels = tr.labels_for(seg.text, seg.spans, encode)
        # int32 arrays, not lists: a full epoch is 616M tokens, 5 GB this way and several times that as lists
        ids, labels = np.asarray(ids, dtype=np.int32), np.asarray(labels, dtype=np.int32)
        trained = int((labels[1:] != tr.IGNORE).sum())   # the first token has no context: never a target
        out.append({"id": f"{conv['id']}#{k}", "conversation": conv["id"], "input_ids": ids, "labels": labels,
                    "tokens": len(ids), "trained": trained, "too_long": len(ids) > max_len,
                    "untrained": trained == 0, "turns": len(seg.turns), "masked": len(seg.masked)})
    return out


_WORKER = {}


def _init_worker(tokenizer, revision, check):
    _WORKER["tok"], _ = load_tokenizer(tokenizer, revision, check)


def _work(job):
    conv, tools, thinking, max_len, keep_ids = job
    rows = build_examples(conv, tools, _WORKER["tok"], thinking, max_len)
    if not keep_ids:
        for r in rows:
            r.pop("input_ids"), r.pop("labels")
    return rows


def prepare(convs, tools_doc, args, keep_ids: bool) -> List[dict]:
    jobs = [(c, tools_doc[c["header"]["tools_sha256"]]["function_tools"], args.thinking, args.max_seq_len, keep_ids)
            for c in convs]
    workers = max(1, int(args.workers))
    if workers == 1:
        _init_worker(args.tokenizer, args.revision, not args.no_template_check)
        rows = [r for j in jobs for r in _work(j)]
    else:
        from multiprocessing import get_context
        with get_context("spawn").Pool(workers, _init_worker,
                                       (args.tokenizer, args.revision, not args.no_template_check)) as pool:
            rows = [r for part in pool.imap(_work, jobs, chunksize=4) for r in part]
    return rows


def usable(rows: List[dict]) -> List[dict]:
    """The sequences that train: not past the length limit, and with a target."""
    return [r for r in rows if not r["too_long"] and not r["untrained"]]


def stats(rows: List[dict], convs: List[dict]) -> dict:
    kept = usable(rows)
    lens = sorted(r["tokens"] for r in kept)
    q = lambda p: lens[min(len(lens) - 1, int(p * len(lens)))] if lens else 0  # noqa: E731
    return {"conversations": len(convs), "sequences": len(rows), "kept": len(kept),
            "dropped_too_long": sum(1 for r in rows if r["too_long"]),
            "dropped_untrained": sum(1 for r in rows if r["untrained"] and not r["too_long"]),
            "split_conversations": len({r["conversation"] for r in rows if not r["id"].endswith("#0")}),
            "tokens": sum(lens), "trained_tokens": sum(r["trained"] for r in kept),
            "masked_turns": sum(r["masked"] for r in kept),
            "longest": lens[-1] if lens else 0, "median": q(0.5), "p90": q(0.9), "p99": q(0.99),
            "longest_id": max(kept, key=lambda r: r["tokens"])["id"] if kept else None}


# ------------------------------------------------------------ model

def load_model(args):
    import torch
    if args.engine == "unsloth":
        from unsloth import FastLanguageModel
        model, _ = FastLanguageModel.from_pretrained(
            model_name=args.model, revision=args.revision, max_seq_length=args.max_seq_len,
            dtype=torch.bfloat16, load_in_4bit=args.load_4bit, full_finetuning=False)
        kw = dict(r=args.lora_r, lora_alpha=args.lora_alpha, lora_dropout=args.lora_dropout, bias="none",
                  use_gradient_checkpointing="unsloth", random_state=args.seed, max_seq_length=args.max_seq_len)
        try:
            # the same pattern as the hf engine: a name list also matches a vision tower's projections
            return FastLanguageModel.get_peft_model(model, target_modules=TARGETS, **kw)
        except Exception as exc:   # noqa: BLE001
            # an Unsloth that takes names only (before 2026.11); adapter_summary then checks where they landed
            print(f"Unsloth did not take the target pattern ({type(exc).__name__}: {exc}); using the names",
                  flush=True)
            return FastLanguageModel.get_peft_model(model, target_modules=list(args.target_names), **kw)
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM
    kw = {"dtype": torch.bfloat16, "attn_implementation": args.attn}
    if args.revision:
        kw["revision"] = args.revision
    if args.load_4bit:
        from transformers import BitsAndBytesConfig
        kw["quantization_config"] = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                       bnb_4bit_compute_dtype=torch.bfloat16)
    if args.tiny:
        model = tiny_model(args.tiny)
    else:
        model = AutoModelForCausalLM.from_pretrained(args.model, device_map={"": 0} if torch.cuda.is_available()
                                                     else None, **kw)
    torch.manual_seed(args.seed)   # the adapter's initial weights
    model.config.use_cache = False
    if args.gradient_checkpointing:
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        model.enable_input_require_grads()
    cfg = LoraConfig(r=args.lora_r, lora_alpha=args.lora_alpha, lora_dropout=args.lora_dropout,
                     target_modules=TARGETS, bias="none", task_type="CAUSAL_LM")
    return get_peft_model(model, cfg)


def adapter_summary(model) -> dict:
    """What the adapter sits on: the adapted modules by kind and the
    trainable parameters.  Refuses an adapter on anything but the language
    model's layers (a name list, as Unsloth takes, also matches a vision
    tower's ``q_proj`` or ``out_proj``)."""
    import re
    adapted = sorted({name.rsplit(".lora_A", 1)[0] for name, _ in model.named_modules() if ".lora_A" in name})
    stray = [n for n in adapted if not re.fullmatch(TARGETS, n) or "vis" in n.lower()]
    if stray or not adapted:
        raise SystemExit(f"the adapter is on {len(stray)} module(s) outside the language model's layers "
                         f"(of {len(adapted)}); first: {stray[:3]}")
    kinds: Dict[str, int] = {}
    for n in adapted:
        kinds[n.rsplit(".", 1)[1]] = kinds.get(n.rsplit(".", 1)[1], 0) + 1
    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    return {"modules": len(adapted), "by_kind": kinds, "trainable_parameters": trainable,
            "parameters": sum(p.numel() for p in model.parameters())}


def tiny_model(spec: str):
    """A random Qwen3.5-shaped model for checking the loop on a CPU
    (``--tiny 256x4``: width 256, 4 layers, the last full attention)."""
    from transformers.models.qwen3_5 import Qwen3_5ForCausalLM, Qwen3_5TextConfig
    width, layers = (int(x) for x in spec.split("x"))
    cfg = Qwen3_5TextConfig(hidden_size=width, intermediate_size=2 * width, num_hidden_layers=layers,
                            num_attention_heads=2, num_key_value_heads=1, head_dim=128,
                            linear_key_head_dim=64, linear_value_head_dim=64, linear_num_key_heads=2,
                            linear_num_value_heads=4,
                            layer_types=["linear_attention"] * (layers - 1) + ["full_attention"])
    import torch
    torch.manual_seed(0)
    return Qwen3_5ForCausalLM(cfg)


def chunked_loss(hidden, lm_head, labels, chunk: int = 4096):
    """Summed cross-entropy of the next token at every position whose next
    token is trained, the logits built a chunk of positions at a time and
    recomputed in the backward pass (a 122k-token sequence's full logits over
    248k tokens would be ~60 GB).  Returns (sum, count)."""
    import torch
    import torch.nn.functional as F
    from torch.utils.checkpoint import checkpoint
    tgt = labels[1:]
    pos = (tgt != tr.IGNORE).nonzero(as_tuple=True)[0]
    if pos.numel() == 0:
        return hidden.sum() * 0.0, 0
    h, y = hidden[:-1][pos], tgt[pos]

    def piece(hh, yy):
        return F.cross_entropy(lm_head(hh).float(), yy, reduction="sum")

    total = hidden.new_zeros((), dtype=torch.float32)
    for s in range(0, pos.numel(), chunk):
        total = total + checkpoint(piece, h[s:s + chunk], y[s:s + chunk], use_reentrant=False)
    return total, int(pos.numel())


def step_loss(model, ex, args, device):
    """(summed loss, trained tokens) of one sequence."""
    import torch
    ids = torch.as_tensor(ex["input_ids"], dtype=torch.long, device=device)[None]
    labels = torch.as_tensor(ex["labels"], dtype=torch.long, device=device)
    if args.engine == "unsloth" and args.loss == "engine":
        out = model(input_ids=ids, labels=labels[None])
        n = int((labels[1:] != tr.IGNORE).sum())
        return out.loss.float() * n, n
    base = model.get_base_model()
    inner = base.model
    hidden = inner(input_ids=ids, use_cache=False).last_hidden_state[0]
    return chunked_loss(hidden, base.lm_head, labels)


# ------------------------------------------------------------ the loop

STATE = "trainer_state.pt"


def host_peak_gib() -> float:
    """The process's peak resident memory (Unsloth's checkpointing keeps the
    saved activations here, about 32 GB at 122k tokens)."""
    import resource
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (2**30 if sys.platform == "darwin" else 2**20), 2)


def epoch_order(examples: List[dict], args, epoch: int) -> List[dict]:
    """The order of an epoch: a shuffle that depends only on the seed and the
    epoch's number, so a resumed run takes up the same order.  The smoke's
    first epoch starts with its longest sequences."""
    rng = random.Random(f"{args.seed}:{epoch}")
    order = sorted(examples, key=lambda ex: ex["id"])
    rng.shuffle(order)
    if args.smoke and epoch == 0:
        order.sort(key=lambda ex: ex["tokens"], reverse=True)
        head, tail = order[:SMOKE_LONGEST], order[SMOKE_LONGEST:]
        rng.shuffle(tail)
        order = head + tail
    return order


def evaluate(model, val: List[dict], args, device) -> dict:
    """The loss a trained token on the validation sequences, no gradient."""
    import torch
    was_training = model.training
    model.eval()
    t0, total, n = time.time(), 0.0, 0
    with torch.no_grad():
        for ex in val:
            loss_sum, k = step_loss(model, ex, args, device)
            total += float(loss_sum)
            n += k
    if was_training:
        model.train()
    return {"eval_loss": total / n if n else None, "eval_sequences": len(val), "eval_trained_tokens": n,
            "eval_tokens": sum(ex["tokens"] for ex in val), "eval_seconds": round(time.time() - t0, 1)}


def save_checkpoint(model, opt, path: Path, state: dict) -> None:
    """The adapter, then the optimizer and the place in the run; the state
    file is written last, so a checkpoint that has one is whole."""
    import torch
    model.save_pretrained(str(path))
    tmp = path / (STATE + ".tmp")
    torch.save(dict(state, optimizer=opt.state_dict()), str(tmp))
    os.replace(tmp, path / STATE)


def load_checkpoint(model, path: Path) -> dict:
    """Load a checkpoint's adapter into ``model`` and return its state."""
    import torch
    from peft.utils import load_peft_weights, set_peft_model_state_dict
    if not (path / STATE).exists():
        raise SystemExit(f"{path} has no {STATE}: not a whole checkpoint of this script")
    set_peft_model_state_dict(model, load_peft_weights(str(path), device="cpu"))
    return torch.load(str(path / STATE), map_location="cpu", weights_only=False)


def train(model, examples: List[dict], args, out: Path, log, val: Sequence[dict] = (),
          resume: Optional[dict] = None) -> dict:
    import torch
    device = next(model.parameters()).device
    params = [p for p in model.parameters() if p.requires_grad]
    if args.optim == "adamw8bit":
        import bitsandbytes as bnb
        opt = bnb.optim.AdamW8bit(params, lr=args.lr, weight_decay=args.weight_decay, betas=(0.9, 0.999))
    else:
        opt = torch.optim.AdamW(params, lr=args.lr, weight_decay=args.weight_decay)
    per_epoch = math.ceil(len(examples) / args.grad_accum)
    total = per_epoch * args.epochs if not args.max_steps else args.max_steps
    warm = max(1, int(args.warmup * total))

    def lr_at(s):
        if s < warm:
            return args.lr * (s + 1) / warm
        return args.lr * 0.5 * (1 + math.cos(math.pi * min(1.0, (s - warm) / max(1, total - warm))))

    shape = {"sequences": len(examples), "grad_accum": args.grad_accum, "seed": args.seed,
             "smoke": bool(args.smoke), "total_steps": total}
    cuda = torch.cuda.is_available()
    step, seen_tokens, first_epoch, first_window, before = 0, 0, 0, 0, 0.0
    if resume:
        if resume["shape"] != shape:
            raise SystemExit(f"the checkpoint was written by another run: {resume['shape']} != {shape}")
        opt.load_state_dict(resume["optimizer"])
        step, seen_tokens, before = resume["step"], resume["tokens"], resume["seconds"]
        first_epoch, first_window = resume["epoch"], resume["window"]
    started = time.time()

    def place(epoch, window):
        return {"shape": shape, "step": step, "tokens": seen_tokens, "epoch": epoch, "window": window,
                "seconds": round(before + time.time() - started, 1)}

    def report(row):
        log.write(json.dumps(row) + "\n")
        log.flush()
        print(json.dumps(row), flush=True)

    model.train()
    if val and not resume:
        report(dict(evaluate(model, val, args, device), step=0, epoch=0))
    for epoch in range(first_epoch, args.epochs):
        order = epoch_order(examples, args, epoch)
        windows = [order[s:s + args.grad_accum] for s in range(0, len(order), args.grad_accum)]
        next_window = len(windows)
        for w, window in enumerate(windows):
            if epoch == first_epoch and w < first_window:
                continue
            if args.max_steps and step >= args.max_steps:
                next_window = w
                break
            for g in opt.param_groups:
                g["lr"] = lr_at(step)
            if cuda:
                torch.cuda.reset_peak_memory_stats()
                torch.cuda.synchronize()
            t0 = time.time()
            n_window = sum(ex["trained"] for ex in window) or 1
            loss_total, toks = 0.0, 0
            for ex in window:
                loss_sum, _ = step_loss(model, ex, args, device)
                if not bool(torch.isfinite(loss_sum)):
                    raise SystemExit(f"the loss of {ex['id']} ({ex['tokens']} tokens) is {float(loss_sum)}")
                (loss_sum / n_window).backward()
                loss_total += float(loss_sum.detach())
                toks += ex["tokens"]
            gnorm = torch.nn.utils.clip_grad_norm_(params, args.max_grad_norm)
            opt.step()
            opt.zero_grad(set_to_none=True)
            if cuda:
                torch.cuda.synchronize()
            dt = time.time() - t0
            step += 1
            seen_tokens += toks
            report({"step": step, "epoch": epoch, "loss": loss_total / n_window, "lr": lr_at(step - 1),
                    "grad_norm": float(gnorm), "sequences": len(window), "tokens": toks,
                    "longest": max(ex["tokens"] for ex in window), "trained_tokens": n_window,
                    "seconds": round(dt, 2), "tokens_per_second": round(toks / dt, 1) if dt else None,
                    "peak_gib": round(torch.cuda.max_memory_allocated() / 2**30, 2) if cuda else None,
                    "reserved_gib": round(torch.cuda.max_memory_reserved() / 2**30, 2) if cuda else None,
                    "host_peak_gib": host_peak_gib(),
                    "elapsed": round(before + time.time() - started, 1)})
            if val and args.eval_steps and step % args.eval_steps == 0:
                report(dict(evaluate(model, val, args, device), step=step, epoch=epoch))
            if args.save_steps and step % args.save_steps == 0 and w + 1 < len(windows):
                save_checkpoint(model, opt, out / f"checkpoint-{step}", place(epoch, w + 1))
        if val and not (args.eval_steps and step % args.eval_steps == 0):
            report(dict(evaluate(model, val, args, device), step=step, epoch=epoch))
        whole = next_window == len(windows)
        save_checkpoint(model, opt, out / f"checkpoint-{step}",
                        place(epoch + 1, 0) if whole else place(epoch, next_window))
        if args.max_steps and step >= args.max_steps:
            break
    model.save_pretrained(str(out / "adapter"))
    secs = before + time.time() - started
    return {"steps": step, "tokens": seen_tokens, "seconds": round(secs, 1),
            "tokens_per_second": round(seen_tokens / secs, 1) if secs else None}


# ------------------------------------------------------------ main

def parse(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--data", type=Path, required=True, help="results/training: the conversations, tools.json, tokens.json")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--sets", nargs="*", default=[], help="file-name globs, e.g. 'd1-train-hard-*' (default: all)")
    p.add_argument("--faults", choices=("with", "none", "only"), default="with",
                   help="the faulted copies beside the references, or not")
    p.add_argument("--copies", choices=("one", "all"), default="one",
                   help="one: one copy of a task, its level drawn at random and a faulted copy for a third of "
                        "the tasks at most; all: every copy the files hold, as T1 and T1-real were drawn")
    p.add_argument("--mix", type=Path,
                   help="a JSON spec the draw is held to: its size, shares by source (seeded, bulk, real) and "
                        "by task type, and the share faulted; a share the data cannot meet stops the run")
    p.add_argument("--catalog", type=Path, default=CATALOG,
                   help="the catalogue the real training tasks are built from: it says which sheet each is on, "
                        "and so which conversations a held-out sheet keeps out")
    p.add_argument("--draw-only", action="store_true",
                   help="make the draw, print it against the spec and write draw.json; no tokenizer, no model")
    p.add_argument("--limit", type=int, help="the first N conversations after shuffling (seeded)")
    p.add_argument("--smoke", action="store_true", help=f"{SMOKE} conversations, the {SMOKE_LONGEST} longest first, one epoch")
    p.add_argument("--prepare-only", action="store_true", help="build the sequences and count them; load no model")
    p.add_argument("--model", default=BASE)
    p.add_argument("--revision", default=REVISION)
    p.add_argument("--tokenizer", help="repo id or folder (default: --model)")
    p.add_argument("--no-template-check", action="store_true", help="skip the chat-template hash check")
    p.add_argument("--thinking", choices=tr.THINKING, default="off",
                   help="the generation prompt the checkpoint will be served with (render check: off matches)")
    p.add_argument("--engine", choices=("unsloth", "hf"), default="unsloth")
    p.add_argument("--attn", default="sdpa", help="hf engine: attn_implementation")
    p.add_argument("--load-4bit", action="store_true", help="QLoRA: the base in 4-bit NF4")
    p.add_argument("--no-gradient-checkpointing", dest="gradient_checkpointing", action="store_false")
    p.add_argument("--tiny", help="a random Qwen3.5-shaped model, WIDTHxLAYERS (hf engine, CPU check)")
    p.add_argument("--max-seq-len", type=int, default=131072)
    p.add_argument("--grad-accum", type=int, default=8, help="sequences an optimizer step (one sequence a micro-step)")
    p.add_argument("--epochs", type=int, default=1)
    p.add_argument("--max-steps", type=int)
    p.add_argument("--lr", type=float, default=1e-4)
    p.add_argument("--warmup", type=float, default=0.03, help="fraction of the steps")
    p.add_argument("--weight-decay", type=float, default=0.0)
    p.add_argument("--max-grad-norm", type=float, default=1.0)
    p.add_argument("--optim", choices=("adamw", "adamw8bit"), default="adamw8bit")
    p.add_argument("--lora-r", type=int, default=32)
    p.add_argument("--lora-alpha", type=int, default=32)
    p.add_argument("--lora-dropout", type=float, default=0.0)
    p.add_argument("--save-steps", type=int, default=0,
                   help="a checkpoint every N steps (0: at the end of each epoch only; set it for a long run)")
    p.add_argument("--resume", type=Path, help="a checkpoint-<step> folder of this run to continue from")
    p.add_argument("--val-fraction", type=float, default=0.0,
                   help="share of the training tasks held out of training for the validation loss, by seed")
    p.add_argument("--val-max", type=int, default=24, help="validation conversations scored at each evaluation")
    p.add_argument("--eval-steps", type=int, default=0,
                   help="the validation loss every N steps (always before the first step and after each epoch)")
    p.add_argument("--loss", choices=("engine", "own"), default="engine",
                   help="unsloth engine: its own loss, or this script's chunked loss over the trained "
                        "positions (the hf engine always uses the latter)")
    p.add_argument("--seed", type=int, default=3407)
    p.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    a = p.parse_args(argv)
    a.tokenizer = a.tokenizer or a.model
    a.target_names = ("q_proj", "k_proj", "v_proj", "o_proj", "in_proj_qkv", "in_proj_z", "out_proj",
                      "gate_proj", "up_proj", "down_proj")
    if a.smoke:
        a.epochs = 1
    if a.tiny:
        a.engine = "hf"
    if a.copies == "one" and a.faults == "only":
        p.error("--faults only needs --copies all: one copy of a task is its faulted copy for a third at most")
    if a.mix and a.copies == "all":
        p.error("--mix draws one copy of a task: not with --copies all")
    if a.mix and a.limit:
        p.error("--mix sets the size of the draw: not with --limit")
    a.mix_spec = read_mix(a.mix) if a.mix else None
    return a


def main(argv=None) -> int:
    args = parse(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    started = time.time()
    if args.engine == "unsloth" and not args.prepare_only and not args.draw_only:
        import unsloth  # noqa: F401  before transformers: it sets its patches up at import
    if not args.draw_only:
        tok, sha = load_tokenizer(args.tokenizer, args.revision, not args.no_template_check)
    lengths_path = args.data / "tokens.json"
    lengths = json.loads(lengths_path.read_text()).get("conversations", {}) if lengths_path.exists() else {}
    convs, val_convs, drawn = select(args, lengths)
    (args.out / "draw.json").write_text(json.dumps(drawn, indent=1) + "\n")
    print(format_draw(drawn), flush=True)
    if drawn["unmet"]:
        raise SystemExit(f"the mix {args.mix} cannot be met on {args.data}: {len(drawn['unmet'])} share(s), above")
    if args.draw_only:
        return 0
    tools_doc = json.loads((args.data / "tools.json").read_text())
    print(f"{len(convs)} conversations, {len(val_convs)} for validation", flush=True)
    rows = prepare(convs, tools_doc, args, keep_ids=not args.prepare_only)
    st = stats(rows, convs)
    val_rows = prepare(val_convs, tools_doc, args, keep_ids=not args.prepare_only) if val_convs else []
    if val_convs:
        st["validation"] = stats(val_rows, val_convs)
    (args.out / "prepared.json").write_text(json.dumps(dict(st, prepared_seconds=round(time.time() - started, 1),
                                                            thinking=args.thinking, template_sha256=sha,
                                                            max_seq_len=args.max_seq_len), indent=1) + "\n")
    print(json.dumps(st), flush=True)
    run = {"args": {k: (str(v) if isinstance(v, Path) else v) for k, v in vars(args).items()},
           "template_sha256": sha, "prepared": st,
           "draw": {k: v for k, v in drawn.items() if k != "ids"}}   # the ids are in draw.json
    if args.prepare_only:
        (args.out / "run.json").write_text(json.dumps(run, indent=1) + "\n")
        return 0
    examples, val = usable(rows), usable(val_rows)
    import torch
    import transformers
    run["versions"] = {"torch": torch.__version__, "transformers": transformers.__version__,
                       "cuda": torch.version.cuda, "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None}
    try:
        import peft
        run["versions"]["peft"] = peft.__version__
        if args.engine == "unsloth":
            import unsloth
            run["versions"]["unsloth"] = unsloth.__version__
    except Exception:   # noqa: BLE001
        pass
    t0 = time.time()
    model = load_model(args)
    run["load_seconds"] = round(time.time() - t0, 1)
    run["adapter"] = adapter_summary(model)
    print(json.dumps(run["adapter"]), flush=True)
    resume = load_checkpoint(model, args.resume) if args.resume else None
    with (args.out / "metrics.jsonl").open("a") as log:
        run["train"] = train(model, examples, args, args.out, log, val=val, resume=resume)
    run["seconds"] = round(time.time() - started, 1)
    (args.out / "run.json").write_text(json.dumps(run, indent=1) + "\n")
    print(json.dumps(run["train"]), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
