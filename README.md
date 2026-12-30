# Trial Watch

Clinical trials register what they will measure before they start. Some change it later. Trial Watch saves the public
registry over time and shows what changed in each trial's **primary outcomes**, and when.

> **A change is not proof of wrongdoing.** Trials change outcomes for good reasons too. This project reports what the
> text said before and after. It does not judge why. It is not medical advice.

## How it works

```mermaid
flowchart LR
    A[ClinicalTrials.gov API v2] -->|daily, updated trials only| B{Complete and<br/>consistent?}
    B -- no --> X[Save nothing]
    B -- yes --> C[(Parquet history<br/>append-only)]
    C --> D[Compare each version<br/>with the one before]
    D --> E[changes.json]
```

- **Scope:** interventional trials with a primary completion date in 2024 or later.
- **History:** each capture saves only the trials whose tracked fields changed.
- **Comparison:** outcomes are added, removed, or changed in measure, time frame or description. Order, letter case and
  spacing do not count. A renamed outcome is one change, not a removal plus an addition, when the names are similar or
  when one name contains all the words of the other ("PFS" and "Progression-Free Survival (PFS)").
- **Timing:** before the start, after the start, or after primary completion. It says `unknown` when the registry gives only
  a month and the dates cannot decide.

## Run it

You need [uv](https://docs.astral.sh/uv/). There are no API keys.

```bash
make capture   # the first run reads every trial in scope and takes a few minutes
make changes   # writes build/changes.json
make lint test
```

## Limits

- History starts with the first capture, on registry data from 2026-12-22. Earlier changes are not included.
- If a trial changes twice between two captures, only the last version is saved.
- Trials that enter the scope later have no earlier version to compare with.
- The rules cannot tell a rewording from a real change of outcome. `measure_changed` needs a person to read it.
- Dates are the registry's posting dates, not the day the sponsor decided the change.

## Source

[ClinicalTrials.gov](https://clinicaltrials.gov), U.S. National Library of Medicine. This project is not affiliated with it
or endorsed by it.
