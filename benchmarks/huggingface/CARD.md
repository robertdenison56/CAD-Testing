---
pretty_name: RoadDraft-Bench
license: {{LICENSE}}
language:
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

- **`d1-test`** holds generated tasks and is the default. **`d1-test-hard`** holds generated
  whole-sheet jobs with three to five curves on two or three sheets. **`d1-dev`** is for trying
  things out and is never reported.
- **`d1-real`** and **`d1-real-hard`** ask for the same kinds of work on redrafted sample plan sheets
  from Caltrans, FHWA Western and Central Federal Lands, and Florida DOT.
- **`hard-pilots`** holds harder jobs on those sample sheets, such as following redlines, resolving
  sources that disagree and reading a scanned plan. Each is graded pass or fail by its own check.

The generated tasks are synthetic. A generator draws each alignment, project and sheet layout from
its seed. The projects are invented, with route and county names picked at random.

## Fields

In every set:

| Field | Meaning |
|---|---|
| `task_id` | Stable id; it changes when the task does |
| `set`, `task_type` | Where the task belongs |
| `prompt_vague` | The task message with the request stated briefly. This level is the ranked headline |
| `prompt_explicit` | The task message with the full brief |
| `start_preview` | Picture of the start's first sheet or model; empty when nothing is drawn yet |

In the `d1-*` sets:

| Field | Meaning |
|---|---|
| `start_document` | The starting RoadDraft document, as a JSON string |
| `base_files` | Drawings that sit beside it, each a `name` and a JSON-string `document` |
| `checks`, `points` | The verifier checks in scope, and their total weight before scaling to 100 |
| `sheets` | How many plan sheets the task covers |
| `seed`, `curves`, `station_equation` | Generated sets: how the task was drawn |
| `agency`, `sheet_id`, `sheet`, `alignment`, `group`, `feet_per_inch`, `twist_deg` | Real-sheet sets: the source sheet, the line worked on, the question group and the view |
| `generator_version`, `spec_version`, `spec_hash` | The versions the task is pinned to |

In `hard-pilots`:

| Field | Meaning |
|---|---|
| `probe`, `family` | The pilot and the family it belongs to |
| `vague_task_id` | The id at the vague level |
| `project_files` | Every file of the starting project, each a `path` and its bytes |
| `start_file` | The path of the document the model starts in |

Reference solutions and answer keys are not included. The public code computes them.

## Use

```python
import json
from datasets import load_dataset

tasks = load_dataset("Robert540/RoadDraft-Bench", "d1-test", split="test")
start = json.loads(tasks[0]["start_document"])
```

Scores come from the harness in the repository, which rebuilds each task itself:

```
python -m roaddraft.eval run --help
```

Text is measured in matplotlib's default font, which must be DejaVu Sans. On a machine that sets
another default, many task ids will not match these.

## Limits

- Most tasks follow Caltrans drafting conventions. A good score does not show skill with every
  agency's standards.
- The generator is public, so a model can be trained on tasks like these. Please keep the generated
  sets' seeds (1-50, 1000-1099 and 2000-2099) and the sheets used here out of training data.
- A high score is not a substitute for review by a licensed engineer.

Every row carries this string, so training corpora can be searched for
it: `{{CANARY}}`

## License and sources

The original work here, meaning the task definitions, prompts, generated drawings and scoring data,
is under the Apache License 2.0, copyright 2026 Robert Denison. The sample plan sheets behind
`d1-real`, `d1-real-hard` and `hard-pilots` were published by the agencies below and stay under
their owners' terms:

- California Department of Transportation, *Plans Preparation Manual* example sheets, © 2019
  California Department of Transportation
- Federal Highway Administration, Western and Central Federal Lands sample plans
- Florida Department of Transportation, *FDOT Design Manual* example plans

This project is not affiliated with or endorsed by any of them.
