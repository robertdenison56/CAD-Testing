"""The Hugging Face package: what goes in it, and what must stop an upload."""
import importlib.util
import json
from pathlib import Path

import matplotlib
import pytest

REPO = Path(__file__).resolve().parents[1]


def _script(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def export():
    from roaddraft.core import textmetrics
    before = matplotlib.rcParams["font.family"]
    textmetrics.metrics.cache_clear()
    yield _script("export_hf_dataset")
    matplotlib.rcParams["font.family"] = before
    textmetrics.metrics.cache_clear()


@pytest.fixture(scope="module")
def upload():
    return _script("upload_hf_dataset")


def test_a_seeded_row_is_the_manifests_task_without_its_answer(export):
    entry = export.tasksets.load("d1-test")["tasks"][0]
    row = export.task_row("d1-test", entry, pictures=False)
    assert row["task_id"] == entry["task_id"]
    assert "THE TASK:" in row["prompt_vague"] and row["prompt_vague"] != row["prompt_explicit"]
    assert json.loads(row["start_document"])["schema_version"]
    assert row["canary"] == export.CANARY
    assert not {"truth", "reference", "journal", "seed_solution"} & set(row)


def test_a_real_row_names_its_sheet_and_agency(export):
    entry = export.tasksets.load("d1-real")["tasks"][0]
    row = export.task_row("d1-real", entry, pictures=False)
    assert row["task_id"] == entry["task_id"] and row["sheet_id"] == entry["sheet_id"]
    assert row["agency"] in export.AGENCIES.values()


def test_a_pilot_row_carries_its_whole_project(export):
    entry = next(e for e in export.tasksets.load("hard-pilots")["tasks"] if e["attachments"])
    row = export.pilot_row("hard-pilots", entry, pictures=False)
    paths = {f["path"] for f in row["project_files"]}
    assert row["start_file"] in paths and len(paths) > 1
    assert all(f["content"] for f in row["project_files"])


def test_the_export_clears_only_its_own_folder(export, tmp_path):
    (tmp_path / "mine.txt").write_text("keep")
    with pytest.raises(SystemExit):
        export.prepare(tmp_path)
    assert (tmp_path / "mine.txt").exists()


def _folder(tmp_path, export):
    export.write_card(tmp_path, {n: ["plan-sheet"] for n in export.SPLITS}, "apache-2.0")
    for n, split in export.SPLITS.items():
        (tmp_path / n).mkdir()
        (tmp_path / n / f"{split}.parquet").write_bytes(b"x")
    return tmp_path


def test_upload_needs_a_license_and_only_the_exporters_files(export, upload, tmp_path):
    folder = _folder(tmp_path, export)
    assert upload.problems(folder) == []
    (folder / "sheet.pdf").write_bytes(b"x")
    assert upload.problems(folder) == ["unexpected file: sheet.pdf"]
    card = folder / "README.md"
    card.write_text(card.read_text().replace("license: apache-2.0\n", ""))
    assert any("license" in p for p in upload.problems(folder))


def test_the_default_is_a_dry_run(export, upload, tmp_path, capsys):
    folder = _folder(tmp_path, export)
    assert upload.main(["--repo", "x/y", "--folder", str(folder)]) == 0
    assert "nothing sent" in capsys.readouterr().out
