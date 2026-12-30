"""Upload the folder ``scripts/export_hf_dataset.py`` built to a Hugging Face dataset.

    uv run --with huggingface_hub python scripts/upload_hf_dataset.py --repo <user>/RoadDraft-Bench
    ... --upload            # create the repo if needed, PRIVATE, and upload
    ... --upload --public   # the same, public

Without ``--upload`` it only lists what would be sent.  It needs a write token
from ``hf auth login`` (or ``HF_TOKEN``); it never takes one as an argument.

A file deleted from a dataset repo stays in the repo's history, so look the
dataset over while it is private, then make it public in its settings.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import List

REPO = Path(__file__).resolve().parents[1]
#: the only files the exporter writes for publication; anything else stops the upload
ALLOWED = re.compile(r"README\.md|(d1-dev|d1-test|d1-test-hard|agency-sheet-index)/\w+\.parquet")
IGNORED = {".roaddraft-hf-export"}


def files_to_send(folder: Path) -> List[str]:
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*")
                  if p.is_file() and p.relative_to(folder).as_posix() not in IGNORED)


def problems(folder: Path) -> List[str]:
    """Why this folder must not be uploaded, or nothing."""
    if not (folder / "README.md").exists():
        return [f"{folder} has no README.md: run scripts/export_hf_dataset.py first"]
    names = files_to_send(folder)
    out = [f"unexpected file: {n}" for n in names if not ALLOWED.fullmatch(n)]
    if not any(n.endswith(".parquet") for n in names):
        out.append("no data files")
    front = (folder / "README.md").read_text(encoding="utf-8").split("---")[1]
    if not re.search(r"^license: \S+", front, re.M):
        out.append("the card names no license: rebuild with --license <id>")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", required=True, help="<user or org>/<dataset name>")
    ap.add_argument("--folder", type=Path, default=REPO / "dist" / "huggingface")
    ap.add_argument("--upload", action="store_true", help="really upload (default: list only)")
    ap.add_argument("--public", action="store_true",
                    help="create the repo public (default: private)")
    ns = ap.parse_args(argv)

    found = problems(ns.folder)
    for name in (files_to_send(ns.folder) if ns.folder.exists() else []):
        print(f"  {name}  {(ns.folder / name).stat().st_size / 1e6:.2f} MB")
    for p in found:
        print(f"PROBLEM: {p}")
    where = f"{ns.repo} ({'PUBLIC' if ns.public else 'private'})"
    if not ns.upload:
        print(f"dry run: nothing sent. --upload would send these to {where}")
        return 1 if found else 0
    if found:
        print("not uploaded")
        return 1

    from huggingface_hub import HfApi
    api = HfApi()
    if api.repo_exists(ns.repo, repo_type="dataset"):
        # an existing repo keeps its visibility, so never send to a public one unasked
        if not api.repo_info(ns.repo, repo_type="dataset").private and not ns.public:
            print(f"not uploaded: {ns.repo} already exists and is public; pass --public to mean it")
            return 1
    else:
        api.create_repo(ns.repo, repo_type="dataset", private=not ns.public)
    api.upload_folder(repo_id=ns.repo, repo_type="dataset", folder_path=str(ns.folder),
                      allow_patterns=files_to_send(ns.folder),
                      commit_message="RoadDraft-Bench: seeded sets and the agency-sheet index")
    print(f"uploaded: https://huggingface.co/datasets/{ns.repo}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
