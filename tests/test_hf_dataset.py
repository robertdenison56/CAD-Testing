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
    row = export.seeded_row("d1-test", entry, pictures=False)
    assert row["task_id"] == entry["task_id"]
    assert "THE TASK:" in row["prompt_vague"] and row["prompt_vague"] != row["prompt_explicit"]
    assert json.loads(row["start_document"])["schema_version"]
    assert row["canary"] == export.CANARY
    assert not {"truth", "reference", "journal", "seed_solution"} & set(row)


def test_agency_sheet_sets_are_ids_only(export):
    for name in export.INDEXED:
        rows = export.index_rows(name)
        assert len(rows) == len(export.tasksets.load(name)["tasks"])
        assert all(set(r) == {"task_id", "set", "task_type", "source", "source_sheet"}
                   for r in rows)
    assert not set(export.SEEDED) & set(export.INDEXED)


def test_the_export_clears_only_its_own_folder(export, tmp_path):
    (tmp_path / "mine.txt").write_text("keep")
    with pytest.raises(SystemExit):
        export.prepare(tmp_path)
    assert (tmp_path / "mine.txt").exists()


def _folder(tmp_path, export, license_id):
    seeded = {n: [{"task_type": "plan-sheet"}] for n in export.SEEDED}
    export.write_card(tmp_path, seeded, export.index_rows("d1-real"), license_id)
    (tmp_path / "d1-test").mkdir()
    (tmp_path / "d1-test" / "test.parquet").write_bytes(b"x")
    return tmp_path


def test_upload_needs_a_license_and_only_the_exporters_files(export, upload, tmp_path):
    folder = _folder(tmp_path, export, None)
    assert any("license" in p for p in upload.problems(folder))
    folder = _folder_relicensed(folder, export)
    assert upload.problems(folder) == []
    (folder / "sheet.pdf").write_bytes(b"x")
    assert upload.problems(folder) == ["unexpected file: sheet.pdf"]


def _folder_relicensed(folder, export):
    seeded = {n: [{"task_type": "plan-sheet"}] for n in export.SEEDED}
    export.write_card(folder, seeded, export.index_rows("d1-real"), "apache-2.0")
    return folder


def test_the_default_is_a_dry_run(export, upload, tmp_path, capsys):
    folder = _folder_relicensed(_folder(tmp_path, export, None), export)
    assert upload.main(["--repo", "x/y", "--folder", str(folder)]) == 0
    assert "nothing sent" in capsys.readouterr().out
