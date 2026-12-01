"""Part-strength merges (FIX_PLAN.md Stage 2): ``training_merge_quantize --scale`` and a second ``--adapter``.

On the tiny Qwen3.5-shaped model, in float32: strength 0 is the base to the last bit, strength 0.5 moves every
weight half as far as strength 1, and two adapters add.  Needs peft and the 9B's tokenizer folder (Unsloth Studio's
python on the Mac, the pod's on the pod); skipped elsewhere.
"""
from __future__ import annotations

import os
import sys
from argparse import Namespace
from pathlib import Path

import pytest

pytest.importorskip("peft")
torch = pytest.importorskip("torch")
SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
TOKENIZER = Path(os.environ.get("ROADDRAFT_TOKENIZER", Path.home() / ".roaddraft" / "tokenizers" / "Qwen3.5-9B"))
if not (TOKENIZER / "tokenizer.json").exists():
    pytest.skip(f"no tokenizer folder at {TOKENIZER}", allow_module_level=True)

import training_lora  # noqa: E402
import training_merge_quantize as tmq  # noqa: E402

TINY = "64x2"


def _adapter(path: Path, seed: int) -> Path:
    """A LoRA on the tiny model with random B matrices (a fresh LoRA's are zero), saved as the trainer saves one."""
    from peft import LoraConfig, get_peft_model
    model = get_peft_model(training_lora.tiny_model(TINY),
                           LoraConfig(r=4, lora_alpha=4, target_modules=training_lora.TARGETS, lora_dropout=0.0))
    gen = torch.Generator().manual_seed(seed)
    with torch.no_grad():
        for name, p in model.named_parameters():
            if "lora_B" in name:
                p.copy_(torch.randn(p.shape, generator=gen) * 0.05)
    model.save_pretrained(str(path))
    return path


def _merge(tmp: Path, name: str, adapters, scales) -> tuple:
    out = tmp / name
    args = Namespace(tiny=TINY, tokenizer=str(TOKENIZER), verify_merge=16, adapter=list(adapters), scale=list(scales))
    info = tmq.merge(args, out)
    from safetensors.torch import load_file
    weights = {}
    for f in sorted(out.glob("*.safetensors")):
        weights.update(load_file(str(f)))
    return info, _bare(weights)


def _bare(weights: dict) -> dict:
    """The saved file names a layer ``model.language_model.layers...``, the model in memory ``model.layers...``."""
    return {k.replace(".language_model.", "."): v for k, v in weights.items()}


@pytest.fixture(scope="module")
def merges(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("merge")
    a, b = _adapter(tmp / "a", 1), _adapter(tmp / "b", 2)
    return {"0": _merge(tmp, "zero", [a], [0.0]), "1": _merge(tmp, "one", [a], [1.0]),
            "half": _merge(tmp, "half", [a], [0.5]), "b": _merge(tmp, "b", [b], [1.0]),
            "both": _merge(tmp, "both", [a, b], [0.5, 0.25]), "base": _bare(training_lora.tiny_model(TINY).state_dict())}


def _projections(weights: dict):
    return [k for k in weights if k.endswith("proj.weight") and "layers." in k]


def test_strength_zero_is_the_base_and_strength_one_is_today_s_merge(merges):
    info0, w0 = merges["0"]
    assert info0["moves_base_logits"] == 0.0 and info0["scales"] == [0.0]
    base = merges["base"]
    assert all(torch.equal(w0[k], base[k]) for k in _projections(w0))
    info1, w1 = merges["1"]
    assert info1["moves_base_logits"] > 0.0 and info1["verify_merge"]["argmax_agree"] == 1.0
    assert info1["adapter_load"]["tensors"] > 0 and info1["adapter_moves_logits"] > 0.0   # the records one adapter had
    assert any(not torch.equal(w1[k], base[k]) for k in _projections(w1))


def test_half_strength_moves_every_weight_half_as_far_and_two_adapters_add(merges):
    base = merges["base"]
    _, w1 = merges["1"]
    _, wh = merges["half"]
    _, wb = merges["b"]
    info, both = merges["both"]
    for k in _projections(w1):
        d1, dh = w1[k] - base[k], wh[k] - base[k]
        assert torch.allclose(dh, 0.5 * d1, atol=1e-6)
        assert torch.allclose(both[k] - base[k], 0.5 * d1 + 0.25 * (wb[k] - base[k]), atol=1e-6)
    assert [s["scale"] for s in info["adapters"]] == [0.5, 0.25] and info["verify_merge"]["argmax_agree"] == 1.0


def test_the_command_takes_one_strength_per_adapter():
    with pytest.raises(SystemExit):
        tmq.main(["--adapter", "a", "--adapter", "b", "--scale", "0.5", "--out", "/nonexistent/x",
                  "--llama-cpp", "/nonexistent"])
