"""Build the RoadDraft-Bench dataset folder for Hugging Face.  Uploads nothing:
``scripts/upload_hf_dataset.py`` does that, once the folder has been reviewed.

    uv run --with datasets --with-editable . python scripts/export_hf_dataset.py \\
        [--out dist/huggingface] [--license apache-2.0] [--no-previews] [--jobs 4]
        [--sets d1-test ...]

What goes in, whole: each task's text at both prompt levels, its starting files, a
picture of the start, and how it is graded, for

- ``d1-dev``, ``d1-test`` and ``d1-test-hard``, the seeded sets;
- ``d1-real`` and ``d1-real-hard``, on the agencies' redrafted sample sheets;
- ``hard-pilots``, whose starting project can hold scans and marked-up PDFs too.

What never goes in: ground truth, reference solutions, and anything under
``benchmarks/knowledge``.

Every task is rebuilt from its manifest and must come out under the manifest's
task id.  Text is measured in matplotlib's default font, so the font is pinned to
the one the manifests were made with; on another font most ids differ.  The
marked-up PDFs of the ``p18`` pilots are lettered in the first handwriting face
found, a Mac's; build the folder to be published on a Mac so they read as they
did in the ranked runs.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Optional

import matplotlib

matplotlib.use("Agg")
matplotlib.rcParams["font.family"] = ["DejaVu Sans"]  # before any text is measured

from roaddraft.api.session import Session  # noqa: E402
from roaddraft.eval import probe_tasks, taskset as tasksets  # noqa: E402
from roaddraft.tasks.prompts import task_text  # noqa: E402
from roaddraft.tasks.reference import session_for_task  # noqa: E402
from roaddraft.tasks.spec_v1 import DRAFTING_SPEC_V1  # noqa: E402
from roaddraft.tasks.types import checks_in_scope, task_type  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
CARD = REPO / "benchmarks" / "huggingface" / "CARD.md"
#: set -> the split it is published as
SEEDED = {"d1-dev": "validation", "d1-test": "test", "d1-test-hard": "test"}
REAL = {"d1-real": "test", "d1-real-hard": "test"}
PILOTS = {"hard-pilots": "test"}
SPLITS = {**SEEDED, **REAL, **PILOTS}
AGENCIES = {"Caltrans-PPM": "Caltrans", "CFL": "FHWA Central Federal Lands",
            "WFL": "FHWA Western Federal Lands", "FDOT-NexGen": "Florida DOT"}
WEIGHTS = {c["id"]: c["weight"] for c in DRAFTING_SPEC_V1["checks"]}
#: in every row, so a training corpus that swallowed the set can be searched for it
CANARY = ("RoadDraft-Bench evaluation data. Do not train on it. "
          "canary 7c0f6b1e-52f4-4b0c-9c39-1f1d8a6f2f57")
PREVIEW_DPI = 60
#: the exporter clears only a folder that holds this file
MARKER = ".roaddraft-hf-export"


def picture(session, folder: Path) -> Optional[bytes]:
    """A PNG of the document's first sheet, else its model; None when nothing is
    drawn yet."""
    path = folder / "start-preview.png"
    sheets = list(session.doc.sheets.values())
    if sheets:
        result = session.query("render_sheet", {"sheet": sheets[0].name, "dpi": PREVIEW_DPI,
                                                "path": str(path)})
    elif session.doc.model_entities or session.doc.references:
        result = session.query("render_model", {"dpi": PREVIEW_DPI, "path": str(path)})
    else:
        return None
    if not result["ok"]:
        raise RuntimeError(f"preview: {result['error']['message']}")
    return path.read_bytes()


def _image(png: Optional[bytes]) -> Optional[dict]:
    return {"bytes": png, "path": None} if png else None


def task_row(name: str, entry: dict, pictures: bool = True) -> dict:
    """One seeded or real-sheet task.  Raises when the rebuilt task's id is not the
    manifest's."""
    task = tasksets.task_from_entry(entry)
    checks = checks_in_scope(task_type(entry["task_type"]).asks, list(WEIGHTS))
    png = None
    if pictures:
        with tempfile.TemporaryDirectory() as tmp:
            png = picture(session_for_task(task, out_dir=tmp), Path(tmp))
    row = {
        "task_id": entry["task_id"], "set": name, "task_type": entry["task_type"],
        "sheets": entry["sheets"],
        "prompt_vague": task_text(task.brief, "vague"),
        "prompt_explicit": task_text(task.brief, "explicit"),
        "start_document": json.dumps(task.baseline, ensure_ascii=False),
        "base_files": [{"name": k, "document": json.dumps(v, ensure_ascii=False)}
                       for k, v in task.files.items()],
        "start_preview": _image(png),
        "checks": checks, "points": sum(WEIGHTS[c] for c in checks),
        "generator_version": task.brief.generator_version,
        "spec_version": task.brief.spec_version, "spec_hash": task.brief.spec_hash,
        "canary": CANARY,
    }
    if name in SEEDED:
        row.update(seed=entry["seed"], curves=entry["curves"],
                   station_equation=bool(task.truth.counts["equations"]))
    else:
        row.update(agency=AGENCIES[entry["agency"]], sheet_id=entry["sheet_id"],
                   sheet=entry["sheet"], alignment=entry["alignment"], group=entry["group"],
                   feet_per_inch=entry["feet_per_inch"], twist_deg=entry["twist_deg"])
    return row


def pilot_row(name: str, entry: dict, pictures: bool = True) -> dict:
    """One pilot: its texts and every file of its starting project."""
    task = tasksets.task_from_entry(entry)
    probe = task.probe
    vague = None
    if entry["vague_task_id"]:  # strict: the vague text's id is held to the manifest too
        vague = tasksets.task_from_entry(entry, level="vague").brief
    with tempfile.TemporaryDirectory() as tmp:
        project, document = probe_tasks.start_project(probe, Path(tmp))
        files = [{"path": p.relative_to(project).as_posix(), "content": p.read_bytes()}
                 for p in sorted(project.rglob("*")) if p.is_file()]
        png = (picture(Session.load(document, out_dir=project), Path(tmp)) if pictures else None)
        start = document.relative_to(project).as_posix()
        # a path of this machine must not go out, in a document or in an attachment
        for f in files:
            if str(Path(tmp)).encode() in f["content"]:
                raise RuntimeError(f"{entry['probe']}: {f['path']} holds a local path")
    return {"task_id": entry["task_id"], "vague_task_id": entry["vague_task_id"], "set": name,
            "probe": entry["probe"], "family": entry["family"], "task_type": entry["task_type"],
            "prompt_vague": vague, "prompt_explicit": task.brief,
            "start_file": start, "project_files": files, "start_preview": _image(png),
            "canary": CANARY}


def features(name: str):
    from datasets import Features, Image, List as ListOf, Value
    s, i, f = Value("string"), Value("int32"), Value("float64")
    if name in PILOTS:
        return Features({
            "task_id": s, "vague_task_id": s, "set": s, "probe": s, "family": s, "task_type": s,
            "prompt_vague": s, "prompt_explicit": s, "start_file": s,
            "project_files": ListOf({"path": s, "content": Value("binary")}),
            "start_preview": Image(), "canary": s})
    own = ({"seed": i, "curves": i, "station_equation": Value("bool")} if name in SEEDED else
           {"agency": s, "sheet_id": s, "sheet": s, "alignment": s, "group": s,
            "feet_per_inch": f, "twist_deg": f})
    return Features({
        "task_id": s, "set": s, "task_type": s, "sheets": i, **own,
        "prompt_vague": s, "prompt_explicit": s, "start_document": s,
        "base_files": ListOf({"name": s, "document": s}), "start_preview": Image(),
        "checks": ListOf(s), "points": i, "generator_version": s, "spec_version": s,
        "spec_hash": s, "canary": s})


def write_card(out: Path, sets: dict, license_id: str) -> None:
    configs = "".join(
        f"- config_name: {n}\n  data_files:\n  - split: {SPLITS[n]}\n    path: {n}/*.parquet\n"
        + ("  default: true\n" if n == "d1-test" else "") for n in sets)
    rows = "\n".join(f"| `{n}` | `{SPLITS[n]}` | {len(types)} | {len(set(types))} |"
                     for n, types in sets.items())
    text = CARD.read_text(encoding="utf-8")
    for key, value in {"{{LICENSE}}": license_id, "{{CONFIGS}}": configs, "{{SETS}}": rows,
                       "{{CANARY}}": CANARY}.items():
        text = text.replace(key, value)
    if "{{" in text:
        raise ValueError(f"{CARD} has a placeholder the exporter does not fill")
    (out / "README.md").write_text(text, encoding="utf-8")


def _job(args):
    name = args[0]
    return (pilot_row if name in PILOTS else task_row)(*args)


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
    ap.add_argument("--license", default="apache-2.0", help="Hugging Face license id for the card")
    ap.add_argument("--sets", nargs="+", choices=list(SPLITS), default=list(SPLITS),
                    help="only these sets, for a quick look (default: all)")
    ap.add_argument("--no-previews", action="store_true", help="skip the start pictures")
    ap.add_argument("--jobs", type=int, default=4)
    ns = ap.parse_args(argv)
    from datasets import Dataset

    prepare(ns.out)
    done = {}
    with ProcessPoolExecutor(ns.jobs) as pool:
        for name in ns.sets:
            jobs = [(name, e, not ns.no_previews) for e in tasksets.load(name)["tasks"]]
            rows = list(pool.map(_job, jobs, chunksize=2))
            (ns.out / name).mkdir()
            path = ns.out / name / f"{SPLITS[name]}.parquet"
            Dataset.from_list(rows, features=features(name)).to_parquet(str(path))
            done[name] = [r["task_type"] for r in rows]
            print(f"{name}: {len(rows)} tasks, every id as in its manifest, "
                  f"{path.stat().st_size / 1e6:.1f} MB", flush=True)
    write_card(ns.out, done, ns.license)
    size = sum(p.stat().st_size for p in ns.out.rglob("*") if p.is_file())
    print(f"wrote {ns.out} ({size / 1e6:.1f} MB); nothing was uploaded")
    return 0


if __name__ == "__main__":
    sys.exit(main())
