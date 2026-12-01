"""Whether a checkpoint's GGUF may go home: what the merge and the render check
recorded, read and held to (training plan section 7, "training text differs
from what the server sends"; ``benchmarks/training/T1.md`` section 7, the
file that was the base).

    python scripts/training_finish_check.py runs/t1/gguf/check.json \\
        --render runs/t1-render-check/render-check.json

Prints what ``scripts/training_merge_quantize.py`` wrote (``check.json``) and
what ``scripts/training_render_check.py`` found (``render-check.json``), and
exits 1, naming each reason, when

- the adapter was not loaded whole, or left the base's logits where they
  were, or the merge was never held to the adapter (the file may be the base);
- the merged model does not answer as the adapter on the base did (argmax
  agreement under ``AGREE``);
- the served prompt of the named conversation's first request is not the
  trainer's render, or no conversation was held to it;
- the GGUF has no sha256;
- the render check on the real file found an issue with thinking off, the
  prompt a checkpoint is served with, or checked no turn.

A pod's finish script stops there: a file that fails any of these is not the
model that was trained, or is not served the text it was trained on.

Standard library only, so it runs on the pod and in the repo's tests.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

#: the share of probe positions where the merged model's top token must be the adapter model's
#: (both real merges of 2026-11 gave 1.0; the bf16 tail moves the logits, not the choice)
AGREE = 0.9
#: the thinking mode a checkpoint is served with, and so the one its training text has to match
SERVED = "off"


def problems(check: dict, render: Optional[dict] = None, conversation: bool = True) -> List[str]:
    """Why the file may not go home, a sentence each; empty when it may.
    ``render``: the render check's document, or None when it has not run yet;
    ``conversation``: whether a conversation's served prompt had to be held
    to the trainer's render."""
    out: List[str] = []
    loaded = check.get("adapter_load") or {}
    if not loaded.get("tensors"):
        out.append("the adapter's tensors were not loaded (adapter_load is missing or 0)")
    moved = check.get("adapter_moves_logits")
    if moved is None:
        out.append("the merge was not held to the adapter (no adapter_moves_logits: --verify-merge 0?), "
                   "so the file may be the base")
    elif float(moved) == 0.0:
        out.append("the adapter leaves the base's logits unchanged: the file is the base")
    agree = (check.get("verify_merge") or {}).get("argmax_agree")
    if agree is None:
        out.append("the merged model was not compared with the adapter on the base (no verify_merge)")
    elif float(agree) < AGREE:
        out.append(f"the merged model picks the adapter model's token at {float(agree):.3f} of the probe's "
                   f"positions, under {AGREE}")
    equal = (check.get("check") or {}).get("conversation_prompt_equal")
    if conversation and equal is None:
        out.append("no conversation's served prompt was held to the trainer's render (--conversation)")
    elif equal is False:
        out.append("the served prompt of the conversation's first request is not the trainer's render")
    if not check.get("gguf_sha256"):
        out.append("the GGUF has no sha256 in check.json")
    if render is not None:
        served = (render.get("summary") or {}).get(SERVED)
        if not served or not served.get("turns"):
            out.append(f"the render check held no turn to the served prompt with thinking {SERVED}")
        elif served.get("issues"):
            said = ", ".join(f"{kind} {n}" for kind, n in sorted(served["issues"].items()))
            out.append(f"the render check found the served text differs from the training text: {said}")
    return out


def summary(check: dict, render: Optional[dict] = None) -> dict:
    """The fields a finish script shows, from where each one is."""
    out = {"adapter": check.get("adapter"), "adapter_load": check.get("adapter_load"),
           "adapter_moves_logits": check.get("adapter_moves_logits"),
           "verify_merge": check.get("verify_merge"),
           "conversation_prompt_equal": (check.get("check") or {}).get("conversation_prompt_equal"),
           "template": check.get("template"), "quant": check.get("quant"),
           "gguf_sha256": check.get("gguf_sha256"), "gguf_bytes": check.get("gguf_bytes")}
    if render is not None:
        served = (render.get("summary") or {}).get(SERVED) or {}
        out["render_check"] = {"thinking": SERVED, "conversations": served.get("conversations"),
                               "turns": served.get("turns"), "issues": served.get("issues")}
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("check", type=Path, help="check.json, written by training_merge_quantize.py")
    p.add_argument("--render", type=Path, help="render-check.json, written by training_render_check.py on the real file")
    p.add_argument("--no-conversation", dest="conversation", action="store_false",
                   help="the merge was run without --conversation: do not ask for its prompt check")
    a = p.parse_args(argv)
    check = json.loads(a.check.read_text())
    render = json.loads(a.render.read_text()) if a.render else None
    print(json.dumps(summary(check, render), indent=1))
    found = problems(check, render, conversation=a.conversation)
    for why in found:
        print(f"STOP: {why}", file=sys.stderr)
    if found:
        return 1
    print("FINISH CHECK OK" + ("" if render is not None else " (the merge; the render check has not been read)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
