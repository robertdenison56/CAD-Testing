"""Build the RoadDraft-Bench dataset folder for Hugging Face.  Uploads nothing:
``scripts/upload_hf_dataset.py`` does that, once the folder has been reviewed.

    uv run --with datasets --with-editable . python scripts/export_hf_dataset.py \\
        [--out dist/huggingface] [--license apache-2.0] [--no-previews] [--jobs 4]

What goes in:

- ``d1-dev``, ``d1-test`` and ``d1-test-hard``, the seeded sets, whole: each task's
  text at both prompt levels, its starting document and base drawings, a picture
  of the start, and the checks it is graded on.  They are drawn by the generator
  and hold no agency's sheet.
- ``agency-sheet-index``: for ``d1-real``, ``d1-real-hard`` and ``hard-pilots``
  the task id, type and source sheet's id only.  Those tasks start from agencies'
  sample plan sheets, whose reuse terms are not settled, so neither the sheets nor
  the task texts (which quote their design) are written.

What never goes in: ground truth, reference solutions, and anything under
``benchmarks/knowledge`` (marked there as not for redistribution).

Every task is rebuilt from its manifest and must come out under the manifest's
task id.  Text is measured in matplotlib's default font, so the font is pinned to
the one the manifests were made with; on another font most ids differ.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import List, Optional

import matplotlib

matplotlib.use("Agg")
matplotlib.rcParams["font.family"] = ["DejaVu Sans"]  # before any text is measured

from roaddraft.eval import taskset as tasksets  # noqa: E402
from roaddraft.tasks.prompts import task_text  # noqa: E402
from roaddraft.tasks.reference import session_for_task  # noqa: E402
from roaddraft.tasks.spec_v1 import DRAFTING_SPEC_V1  # noqa: E402
from roaddraft.tasks.types import checks_in_scope, task_type  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
CARD = REPO / "benchmarks" / "huggingface" / "CARD.md"
#: set -> the split it is published as
SEEDED = {"d1-dev": "validation", "d1-test": "test", "d1-test-hard": "test"}
INDEXED = ("d1-real", "d1-real-hard", "hard-pilots")
WEIGHTS = {c["id"]: c["weight"] for c in DRAFTING_SPEC_V1["checks"]}
#: in every row, so a training corpus that swallowed the set can be searched for it
CANARY = ("RoadDraft-Bench evaluation data. Do not train on it. "
          "canary 7c0f6b1e-52f4-4b0c-9c39-1f1d8a6f2f57")
PREVIEW_DPI = 60
#: the exporter clears only a folder that holds this file
MARKER = ".roaddraft-hf-export"


def preview(task) -> Optional[bytes]:
    """A PNG of the starting document's first sheet, else its model; None when
    nothing is drawn yet."""
    with tempfile.TemporaryDirectory() as tmp:
        session = session_for_task(task, out_dir=tmp)
        path = Path(tmp) / "start.png"
        sheets = list(session.doc.sheets.values())
        if sheets:
            result = session.query("render_sheet", {"sheet": sheets[0].name,
                                                    "dpi": PREVIEW_DPI, "path": str(path)})
        elif session.doc.model_entities or session.doc.references:
            result = session.query("render_model", {"dpi": PREVIEW_DPI, "path": str(path)})
        else:
            return None
        if not result["ok"]:
            raise RuntimeError(f"preview of {task.task_id}: {result['error']['message']}")
        return path.read_bytes()


def seeded_row(name: str, entry: dict, pictures: bool = True) -> dict:
    """One published task.  Raises when the rebuilt task's id is not the manifest's."""
    task = tasksets.task_from_entry(entry)
    checks = checks_in_scope(task_type(entry["task_type"]).asks, list(WEIGHTS))
    png = preview(task) if pictures else None
    return {
        "task_id": entry["task_id"], "set": name, "seed": entry["seed"],
        "task_type": entry["task_type"], "sheets": entry["sheets"], "curves": entry["curves"],
        "station_equation": bool(task.truth.counts["equations"]),
        "prompt_vague": task_text(task.brief, "vague"),
        "prompt_explicit": task_text(task.brief, "explicit"),
        "start_document": json.dumps(task.baseline, ensure_ascii=False),
        "base_files": [{"name": k, "document": json.dumps(v, ensure_ascii=False)}
                       for k, v in task.files.items()],
        "start_preview": {"bytes": png, "path": None} if png else None,
        "checks": checks, "points": sum(WEIGHTS[c] for c in checks),
        "generator_version": task.brief.generator_version,
        "spec_version": task.brief.spec_version, "spec_hash": task.brief.spec_hash,
        "canary": CANARY,
    }


def index_rows(name: str) -> List[dict]:
    """The bare index of a set built on agency sheets."""
    return [{"task_id": e["task_id"], "set": name, "task_type": e["task_type"],
             "source": e.get("agency") or "agency sample sheet (see the repository)",
             "source_sheet": e.get("sheet_id") or e["start"]}
            for e in tasksets.load(name)["tasks"]]


def features():
    from datasets import Features, Image, List as ListOf, Value
    s, i = Value("string"), Value("int32")
    return Features({
        "task_id": s, "set": s, "seed": i, "task_type": s, "sheets": i, "curves": i,
        "station_equation": Value("bool"), "prompt_vague": s, "prompt_explicit": s,
        "start_document": s, "base_files": ListOf({"name": s, "document": s}),
        "start_preview": Image(), "checks": ListOf(s), "points": i,
        "generator_version": s, "spec_version": s, "spec_hash": s, "canary": s})


def write_card(out: Path, seeded: dict, index: List[dict], license_id: Optional[str]) -> None:
    configs = "".join(
        f"- config_name: {n}\n  data_files:\n  - split: {SEEDED[n]}\n    path: {n}/*.parquet\n"
        + ("  default: true\n" if n == "d1-test" else "") for n in seeded)
    configs += ("- config_name: agency-sheet-index\n  data_files:\n  - split: test\n"
                "    path: agency-sheet-index/*.parquet\n")
    rows = "\n".join(f"| `{n}` | `{SEEDED[n]}` | {len(r)} | "
                     f"{len({x['task_type'] for x in r})} |" for n, r in seeded.items())
    counts = Counter(r["set"] for r in index)
    text = CARD.read_text(encoding="utf-8")
    for key, value in {
            "{{LICENSE}}": f"license: {license_id}\n" if license_id else "",
            "{{CONFIGS}}": configs, "{{SETS}}": rows,
            "{{INDEXED}}": ", ".join(f"`{n}` ({c})" for n, c in counts.items()),
            "{{CANARY}}": CANARY}.items():
        text = text.replace(key, value)
    if "{{" in text:
        raise ValueError(f"{CARD} has a placeholder the exporter does not fill")
    (out / "README.md").write_text(text, encoding="utf-8")


def _job(args):
    return seeded_row(*args)


def prepare(out: Path) -> None:
    """An empty ``out``; refuses to clear a folder this script did not write."""
    if out.exists() and any(out.iterdir()):
        if not (out / MARKER).exists():
            raise SystemExit(f"{out} is not empty and was not written by this script")
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / MARKER).write_text("written by scripts/export_hf_dataset.py; not uploaded\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=REPO / "dist" / "huggingface")
    ap.add_argument("--license", help="Hugging Face license id for the card, e.g. apache-2.0; "
                                      "without one the folder can be reviewed but not uploaded")
    ap.add_argument("--no-previews", action="store_true", help="skip the start pictures")
    ap.add_argument("--jobs", type=int, default=4)
    ns = ap.parse_args(argv)
    from datasets import Dataset

    prepare(ns.out)
    seeded = {}
    with ProcessPoolExecutor(ns.jobs) as pool:
        for name in SEEDED:
            jobs = [(name, e, not ns.no_previews) for e in tasksets.load(name)["tasks"]]
            seeded[name] = list(pool.map(_job, jobs, chunksize=4))
            (ns.out / name).mkdir()
            Dataset.from_list(seeded[name], features=features()).to_parquet(
                str(ns.out / name / f"{SEEDED[name]}.parquet"))
            print(f"{name}: {len(seeded[name])} tasks, every id as in its manifest")
    index = [r for name in INDEXED for r in index_rows(name)]
    (ns.out / "agency-sheet-index").mkdir()
    Dataset.from_list(index).to_parquet(str(ns.out / "agency-sheet-index" / "test.parquet"))
    print(f"agency-sheet-index: {len(index)} tasks, ids only")
    write_card(ns.out, seeded, index, ns.license)
    size = sum(p.stat().st_size for p in ns.out.rglob("*") if p.is_file())
    print(f"wrote {ns.out} ({size / 1e6:.1f} MB); nothing was uploaded")
    if not ns.license:
        print("no --license given: the card names none, and the upload script will refuse it")
    return 0


if __name__ == "__main__":
    sys.exit(main())
