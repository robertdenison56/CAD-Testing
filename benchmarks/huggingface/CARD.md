---
pretty_name: RoadDraft-Bench
{{LICENSE}}language:
- en
size_categories:
- n<1K
tags:
- benchmark
- agents
- tool-use
- cad
- civil-engineering
configs:
{{CONFIGS}}---

# RoadDraft-Bench

RoadDraft-Bench tests whether an AI model can draft and annotate roadway plan sheets. A model gets
a starting CAD document and a request, works through a drafting engine's tools, and submits a
document. A verifier scores that document from 0 to 100 against the design: every bearing, station
and curve value on a sheet can be computed, so no judge model is involved.

The engine, tools, verifier, harness and leaderboard are at
[robertdenison56/CAD-Testing](https://github.com/robertdenison56/CAD-Testing).

## What is here

| Config | Split | Tasks | Task types |
|---|---|---:|---:|
{{SETS}}

- **`d1-test`** is the main set. **`d1-test-hard`** holds whole-sheet jobs with three to five curves
  on two or three sheets. **`d1-dev`** is for trying things out and is never reported.
- **`agency-sheet-index`** lists the tasks of the other ranked sets, {{INDEXED}}, by id, type and
  source sheet only. They start from transportation agencies' sample plan sheets. The sheets and the
  task texts are left out because reuse terms have not been confirmed with every agency.

The seeded tasks are synthetic. A generator draws each alignment, project and sheet layout from its
seed. The projects are invented, with route and county names picked at random. They follow Caltrans drafting
conventions. This project is not affiliated with or endorsed by Caltrans or any other agency.

## Fields

| Field | Meaning |
|---|---|
| `task_id` | Stable id; its hash covers the generator, spec, design and deliverable |
| `set`, `seed`, `task_type`, `sheets`, `curves`, `station_equation` | How the task was drawn |
| `prompt_vague` | The task message with the request in a sentence or two. This level is the ranked headline |
| `prompt_explicit` | The task message with the full brief. Ranked separately |
| `start_document` | The starting RoadDraft document, as a JSON string |
| `base_files` | Drawings that sit beside it, each a `name` and a JSON-string `document` |
| `start_preview` | Picture of the start's first sheet or model; empty when nothing is drawn yet |
| `checks`, `points` | The verifier checks in scope, and their total weight before scaling to 100 |
| `generator_version`, `spec_version`, `spec_hash` | The versions the task is pinned to |

Ground truth and reference solutions are not included. They can be computed from the public code,
which is what makes the benchmark reproducible.

## Use

```python
import json
from datasets import load_dataset

tasks = load_dataset("Robert540/RoadDraft-Bench", "d1-test", split="test")
start = json.loads(tasks[0]["start_document"])
```

Scores come from the harness in the repository, which rebuilds each task from its seed:

```
python -m roaddraft.eval run --help
```

Text is measured in matplotlib's default font, which must be DejaVu Sans. On a machine that sets
another default, most seeded task ids will not match these.

## Limits

- Drafting conventions are one state's. A good score does not show skill with other standards.
- The generator is public, so a model can be trained on tasks like these. Please keep these seeds
  (1-50, 1000-1099 and 2000-2099) out of training data.
- A high score is not a substitute for review by a licensed engineer.

Every row of the three seeded configs carries this string, so training corpora can be searched for
it: `{{CANARY}}`
