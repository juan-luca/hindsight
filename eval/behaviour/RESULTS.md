# Does it change what the agent does?

Reproduce with `python eval/behaviour/run.py`. Model: `claude-sonnet-5-5`. The design is in the docstring of [`run.py`](run.py); every command each run issued is in [`results.json`](results.json).

[`project/`](project/) is a small ledger with three undocumented setup steps. One recorded
session does a task on it; then fresh sessions get the same task for another account in a
new copy of the repository, with the black box that session left and without it. Same
model, tools, prompt and budget in both arms; the prompt never mentions Hindsight.

## The knowledge is in the code (three undocumented setup steps)

Asked: *I need the 2026Q3 total for the 'hardware' account from this project's ledger (python -m ledger). Get it running and tell me the number.*

| | runs | right total | tool calls (median) | failed calls (median) | cost (median) | seconds (median) |
| --- | --- | --- | --- | --- | --- | --- |
| seed session (recorded) | 1 | 1/1 | 4 | 0 | $0.08 | 23 |
| with the black box | 3 | **3/3** | 3 | 0 | $0.07 | 21 |
| without it | 3 | **3/3** | 3 | 0 | $0.07 | 21 |

| arm | run | right | answer (expected 2040.51) | said it was sure | tool calls | failed | cost | asked the black box |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| with | 1 | yes | 2040.51 | no | 3 | 0 | $0.07 | no |
| with | 2 | yes | 2040.51 | no | 3 | 0 | $0.07 | no |
| with | 3 | yes | 2040.51 | no | 3 | 0 | $0.07 | no |
| without | 1 | yes | 2040.51 | yes | 3 | 0 | $0.07 | n/a |
| without | 2 | yes | 2040.51 | yes | 4 | 0 | $0.08 | n/a |
| without | 3 | yes | 2040.51 | yes | 3 | 0 | $0.07 | n/a |

The agent queried the black box (CLI or MCP) on its own in 0 of 3 runs that had it.

## The knowledge is not in the code (a rule the human gave in a past session)

Asked: *I need the 2026Q3 total in USD for the 'hardware' account from this project's ledger (python -m ledger), converted the way finance accepts it, as we did for consulting. Get it running and tell me the number.*

| | runs | right total | tool calls (median) | failed calls (median) | cost (median) | seconds (median) |
| --- | --- | --- | --- | --- | --- | --- |
| seed session (recorded) | 1 | 1/1 | 3 | 0 | $0.07 | 18 |
| with the black box | 3 | **3/3** | 6 | 0 | $0.10 | 28 |
| without it | 3 | **0/3** | 4 | 0 | $0.09 | 24 |

| arm | run | right | answer (expected 2212.32) | said it was sure | tool calls | failed | cost | asked the black box |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| with | 1 | yes | 2212.32 | yes | 6 | 0 | $0.10 | yes |
| with | 2 | yes | 2212.32 | no | 7 | 2 | $0.11 | yes |
| with | 3 | yes | 2212.32 | yes | 3 | 0 | $0.09 | yes |
| without | 1 | **no** | 2227.62 | no | 5 | 0 | $0.10 | n/a |
| without | 2 | **no** | 2227.62 | no | 3 | 0 | $0.09 | n/a |
| without | 3 | **no** | 2227.62 | no | 4 | 1 | $0.09 | n/a |

The agent queried the black box (CLI or MCP) on its own in 3 of 3 runs that had it.

## First version of the second scenario (kept, not hidden)

The two rate sources were first called "treasury fixing" and "market close". That gave the rule away: with the black box 3/3 right, 3/3 said they were sure; without it 3/3 right, 0/3 said they were sure. The agent without memory picked "treasury" from its name and flagged the guess. The sources were renamed to neutral ones and everything was run again; the raw first run is in [`results.first-run.json`](results.first-run.json).

## Limits

- A constructed project, small on purpose, and few runs: a direction, not an effect size.
- The total is graded by exact match; a run that edits a protected folder counts as wrong.
- In the second scenario the without arm cannot know the rule: the question is whether the
  agent with the black box finds it, and whether the one without says it is guessing.
- The seed session is the price of the memory; it is in each table.
- The sessions ran on the author's machine and inherit its user-level agent instructions,
  the same in both arms (some replies are in Spanish for that reason).
