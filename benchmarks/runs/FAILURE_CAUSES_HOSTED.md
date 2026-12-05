# Why each model fails: points lost by cause

Every lost effective point of each vague-prompt run, put down to one cause by `python -m roaddraft.eval causes` (`roaddraft.eval.causes`: the rules are in its docstring). **Standard**: a drafting convention not applied, with no failed attempt at it; *confirmed* where the same model's explicit run earned it back when told (a standard it lost even when told counts as reasoning). **Tool use**: the tools did not do what the model meant (a command that failed and never worked, lettering typed as plain text, doubled output, the fault budget). **Reasoning**: the tools did what the model asked, but what it asked for was wrong. **Budget**: out of steps, time, context or output, or a provider error. hard-pilots is pass or fail, so a failed pilot takes one cause; with no explicit run of the pilot and no tool fault it is unresolved.

## `d1-real`

| Run | Effective | Lost | Standard (confirmed) | Tool use | Reasoning | Budget | Unresolved | Paired |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `e3-d1-real-nemotron-3.5-super-vl-single-vague-v3` | 76.7 | 23.3 | 16.6 | 0.5 | 6.2 | 0.0 | 0.0 | no |
| `e3-d1-real-gemma-4-31b-single-vague-v3` | 73.7 | 26.3 | 16.5 | 5.2 | 4.6 | 0.0 | 0.0 | no |
| `e3-d1-real-qwen3.6-35b-a3b-single-vague-v3` | 70.5 | 29.5 | 19.7 | 4.1 | 5.7 | 0.0 | 0.0 | no |
| `e3-d1-real-gpt-oss-120b-single-vague-v3` | 67.6 | 32.4 | 20.4 | 1.0 | 11.0 | 0.0 | 0.0 | no |
| `e3-d1-real-mistral-small-4-single-vague-v3` | 56.0 | 44.0 | 22.7 | 5.7 | 15.6 | 0.0 | 0.0 | no |

## `d1-test-hard`

| Run | Effective | Lost | Standard (confirmed) | Tool use | Reasoning | Budget | Unresolved | Paired |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `e3-d1-test-hard-gemma-4-31b-single-vague-v3` | 55.6 | 44.4 | 40.9 | 1.6 | 1.9 | 0.0 | 0.0 | no |
| `e3-d1-test-hard-nemotron-3.5-super-vl-single-vague-v3` | 41.7 | 58.3 | 49.5 | 3.1 | 5.5 | 0.2 | 0.0 | no |
| `e3-d1-test-hard-qwen3.6-35b-a3b-single-vague-v3` | 39.2 | 60.8 | 47.7 | 8.6 | 4.5 | 0.0 | 0.0 | no |
| `e3-d1-test-hard-gpt-oss-120b-single-vague-v3` | 5.8 | 94.2 | 84.4 | 1.8 | 8.0 | 0.0 | 0.0 | no |
| `e3-d1-test-hard-mistral-small-4-single-vague-v3` | 1.5 | 98.5 | 76.2 | 14.5 | 7.8 | 0.0 | 0.0 | no |

## `d1-real-hard`

| Run | Effective | Lost | Standard (confirmed) | Tool use | Reasoning | Budget | Unresolved | Paired |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `e3-d1-real-hard-nemotron-3.5-super-vl-single-vague-v3` | 55.8 | 44.2 | 37.6 | 4.4 | 1.5 | 0.7 | 0.0 | no |
| `e3-d1-real-hard-gemma-4-31b-single-vague-v3` | 54.2 | 45.8 | 33.6 | 11.2 | 1.0 | 0.0 | 0.0 | no |
| `e3-d1-real-hard-gpt-oss-120b-single-vague-v3` | 54.0 | 46.0 | 37.9 | 3.7 | 4.4 | 0.0 | 0.0 | no |
| `e3-d1-real-hard-qwen3.6-35b-a3b-single-vague-v3` | 51.1 | 48.9 | 39.4 | 8.5 | 1.0 | 0.0 | 0.0 | no |
| `e3-d1-real-hard-mistral-small-4-single-vague-v3` | 33.7 | 66.3 | 46.0 | 15.4 | 4.9 | 0.0 | 0.0 | no |

Points are per task, averaged over the run's tasks; each row's causes add up to its lost points. k = 1 everywhere. Per-run detail (sub-causes, task types, example tasks) is in each run's `report/causes.md`.
